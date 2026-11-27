"""Evaluacion integral del prototipo.

    make eval    ->  docs/metricas.md  +  docs/metricas.json

Produce cinco cosas, y cada una responde a una pregunta que el informe se
compromete a contestar:

1. **Capa 5 sobre SpaPhish**, baseline contra BETO en la misma particion de
   prueba. Responde si el transformer justifica su costo frente al modelo clasico
   (Seccion 2.1.5).

2. **Veredicto compuesto sobre el buzon sintetico**, con matriz de confusion a dos
   umbrales operativos. Responde que tan bien funciona el motor completo, que es
   distinto de que tan bien funciona su capa semantica.

3. **Ablacion por capa**: se apaga cada capa, se vuelve a medir y se reporta la
   caida. Es lo que demuestra que las cinco capas aportan y que ninguna esta de
   adorno. Sin ablacion, "motor multicapa" es una afirmacion arquitectonica sin
   respaldo empirico.

4. **Cobertura de capas esperadas**: para cada ataque se verifica que se
   encendieron las capas que su escenario declara. Un ataque homografico detectado
   solo por la capa semantica esta bien clasificado y mal explicado, y para una
   plataforma cuyo diferencial es la explicacion, eso es una falla que la
   exactitud no muestra.

5. **Latencias p50 y p95 por capa**, porque la Seccion 2.1.2 fija que la
   deteccion debe operar antes del clic, y la mediana entre recepcion y clic es
   menor a un minuto.

**Dos umbrales operativos.** Se reportan dos definiciones de acierto en lugar de
una, porque el sistema tiene dos respuestas distintas y mezclarlas oculta
informacion. *Senalizacion* (riesgo >= sospechoso) marca el correo en la bandeja
sin molestar a nadie: conviene que sea sensible. *Alerta* (riesgo >= riesgoso)
dispara una notificacion: conviene que sea especifica. Un cambio de datos
bancarios legitimo debe caer en senalizacion y no en alerta, y con una sola
metrica ese comportamiento -que es el correcto- se contaria como error.
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from antiphishing.config import RiskLevel, get_settings
from antiphishing.db import create_all, session_scope
from antiphishing.engine.contracts import LAYER_NAMES
from antiphishing.engine.multilayer import ALL_LAYERS, MultiLayerEngine
from antiphishing.models_db import Message, Tenant
from antiphishing.pipeline import AnalysisPipeline
from antiphishing.tenancy import TenantScope

logger = logging.getLogger(__name__)

ALERT_LEVELS = {RiskLevel.RISKY, RiskLevel.CRITICAL}
FLAG_LEVELS = {RiskLevel.SUSPICIOUS, RiskLevel.RISKY, RiskLevel.CRITICAL}


@dataclass
class ConfusionCounts:
    """Matriz de confusion a un umbral operativo."""

    true_positives: int = 0
    false_positives: int = 0
    true_negatives: int = 0
    false_negatives: int = 0

    @property
    def precision(self) -> float:
        total = self.true_positives + self.false_positives
        return self.true_positives / total if total else 0.0

    @property
    def recall(self) -> float:
        total = self.true_positives + self.false_negatives
        return self.true_positives / total if total else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    @property
    def fpr(self) -> float:
        total = self.false_positives + self.true_negatives
        return self.false_positives / total if total else 0.0

    @property
    def accuracy(self) -> float:
        total = (
            self.true_positives + self.false_positives + self.true_negatives + self.false_negatives
        )
        correct = self.true_positives + self.true_negatives
        return correct / total if total else 0.0

    def observe(self, predicted_positive: bool, actually_positive: bool) -> None:
        if actually_positive:
            if predicted_positive:
                self.true_positives += 1
            else:
                self.false_negatives += 1
        else:
            if predicted_positive:
                self.false_positives += 1
            else:
                self.true_negatives += 1

    def as_dict(self) -> dict:
        return {
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "exactitud": round(self.accuracy, 4),
            "tasa_falsos_positivos": round(self.fpr, 4),
            "verdaderos_positivos": self.true_positives,
            "falsos_positivos": self.false_positives,
            "verdaderos_negativos": self.true_negatives,
            "falsos_negativos": self.false_negatives,
        }


@dataclass
class TenantEvaluation:
    tenant_id: str
    tenant_name: str
    flagging: ConfusionCounts = field(default_factory=ConfusionCounts)
    alerting: ConfusionCounts = field(default_factory=ConfusionCounts)
    per_scenario: list[dict] = field(default_factory=list)
    layer_latencies: dict[int, list[float]] = field(default_factory=lambda: defaultdict(list))
    layer_coverage: dict = field(default_factory=dict)
    risk_by_class: dict = field(default_factory=dict)


def evaluate_tenant(
    scope: TenantScope,
    engine: MultiLayerEngine | None = None,
) -> TenantEvaluation:
    """Evalua todos los correos visibles de un tenant."""
    pipeline = AnalysisPipeline(scope, engine=engine)
    tenant = scope.tenant
    result = TenantEvaluation(tenant_id=tenant.id, tenant_name=tenant.name)

    rows = scope.all(
        scope.select(Message).where(Message.is_history.is_(False)).order_by(Message.received_at)
    )

    expected_hits = 0
    expected_total = 0
    missing_by_layer: dict[int, int] = defaultdict(int)
    risks: dict[str, list[float]] = {"phishing": [], "legitimo": []}

    for row in rows:
        verdict = pipeline.evaluate_row(row)

        # Los correos sin ground truth son trafico legitimo de la bandeja.
        actually_phishing = row.ground_truth == "phishing"
        label = "phishing" if actually_phishing else "legitimo"
        risks[label].append(verdict.risk)

        result.flagging.observe(verdict.level in FLAG_LEVELS, actually_phishing)
        result.alerting.observe(verdict.level in ALERT_LEVELS, actually_phishing)

        for layer in verdict.layers:
            result.layer_latencies[layer.layer].append(layer.latency_ms)

        if row.scenario:
            expected = set(row.expected_layers or ())
            triggered = set(verdict.triggered_layers)
            missing = sorted(expected - triggered)
            if expected:
                expected_total += 1
                if not missing:
                    expected_hits += 1
                for number in missing:
                    missing_by_layer[number] += 1

            result.per_scenario.append(
                {
                    "escenario": row.scenario,
                    "verdad": row.ground_truth,
                    "riesgo": round(verdict.risk, 2),
                    "nivel": verdict.level,
                    "capas_esperadas": sorted(expected),
                    "capas_activadas": sorted(triggered),
                    "capas_faltantes": missing,
                    "refuerzos": [b.code for b in verdict.boosts],
                    "senalizado": verdict.level in FLAG_LEVELS,
                    "alertado": verdict.level in ALERT_LEVELS,
                    "correcto_senalizacion": (verdict.level in FLAG_LEVELS) == actually_phishing,
                }
            )

    result.layer_coverage = {
        "escenarios_con_capas_declaradas": expected_total,
        "escenarios_con_cobertura_completa": expected_hits,
        "proporcion": round(expected_hits / expected_total, 4) if expected_total else 0.0,
        "faltantes_por_capa": {
            f"capa_{number}": count for number, count in sorted(missing_by_layer.items())
        },
    }

    result.risk_by_class = {
        label: {
            "total": len(values),
            "riesgo_promedio": round(statistics.fmean(values), 2) if values else 0.0,
            "riesgo_mediano": round(statistics.median(values), 2) if values else 0.0,
            "riesgo_maximo": round(max(values), 2) if values else 0.0,
            "riesgo_minimo": round(min(values), 2) if values else 0.0,
        }
        for label, values in risks.items()
    }
    # El margen entre el legitimo mas riesgoso y el ataque menos riesgoso dice
    # cuanto espacio hay para mover el umbral sin romper nada.
    if risks["phishing"] and risks["legitimo"]:
        result.risk_by_class["separacion"] = round(
            min(risks["phishing"]) - max(risks["legitimo"]), 2
        )

    return result


def run_ablation(scope: TenantScope, base_engine: MultiLayerEngine) -> dict:
    """Apaga cada capa por turno y mide cuanto se degrada el sistema.

    Se reutiliza el clasificador semantico ya cargado entre corridas: crear seis
    motores volviendo a cargar BETO en cada uno costaria minutos por nada.
    """
    complete = evaluate_tenant(scope, base_engine)
    baseline_f1 = complete.flagging.f1
    baseline_alert_f1 = complete.alerting.f1

    results: dict = {
        "completo": {
            "capas": list(ALL_LAYERS),
            "senalizacion": complete.flagging.as_dict(),
            "alerta": complete.alerting.as_dict(),
        },
        "sin_capa": {},
    }

    for excluded in ALL_LAYERS:
        remaining = tuple(n for n in ALL_LAYERS if n != excluded)
        engine = base_engine.with_layers(remaining)
        partial = evaluate_tenant(scope, engine)

        results["sin_capa"][f"capa_{excluded}"] = {
            "nombre_capa": LAYER_NAMES[excluded],
            "capas_activas": list(remaining),
            "senalizacion": partial.flagging.as_dict(),
            "alerta": partial.alerting.as_dict(),
            "caida_f1_senalizacion": round(baseline_f1 - partial.flagging.f1, 4),
            "caida_f1_alerta": round(baseline_alert_f1 - partial.alerting.f1, 4),
            "cobertura": partial.layer_coverage["proporcion"],
        }

    # Cada capa sola, para ver cuanto aporta por si misma.
    results["solo_capa"] = {}
    for only in ALL_LAYERS:
        engine = base_engine.with_layers((only,))
        partial = evaluate_tenant(scope, engine)
        results["solo_capa"][f"capa_{only}"] = {
            "nombre_capa": LAYER_NAMES[only],
            "senalizacion": partial.flagging.as_dict(),
        }

    return results


def load_model_metrics() -> dict:
    """Recupera las metricas guardadas por los entrenamientos, si existen."""
    settings = get_settings()
    out: dict = {}

    baseline_metrics = settings.resolve(settings.baseline_model_path).with_suffix(".metrics.json")
    if baseline_metrics.exists():
        out["baseline"] = json.loads(baseline_metrics.read_text())

    beto_metrics = settings.resolve(settings.beto_model_dir) / "metrics.json"
    if beto_metrics.exists():
        out["beto"] = json.loads(beto_metrics.read_text())

    return out


def evaluate_all() -> dict:
    """Corre la evaluacion completa sobre todos los tenants."""
    create_all()
    started = time.perf_counter()

    report: dict = {
        "generado": datetime.now().isoformat(timespec="seconds"),
        "tenants": {},
        "ablacion": {},
        "modelos": load_model_metrics(),
    }

    with session_scope() as session:
        from sqlalchemy import select

        tenant_ids = list(session.execute(select(Tenant.id).order_by(Tenant.id)).scalars().all())
        if not tenant_ids:
            raise RuntimeError("No hay tenants cargados. Correr 'make seed'.")

        engine = MultiLayerEngine()
        report["respaldo_semantico"] = engine.semantic_backend

        for tenant_id in tenant_ids:
            scope = TenantScope(session, tenant_id)
            logger.info("evaluando %s", tenant_id)
            evaluation = evaluate_tenant(scope, engine)

            latencies = {}
            for number, values in sorted(evaluation.layer_latencies.items()):
                if not values:
                    continue
                ordered = sorted(values)
                latencies[f"capa_{number}"] = {
                    "nombre": LAYER_NAMES[number],
                    "p50_ms": round(statistics.median(ordered), 3),
                    "p95_ms": round(ordered[int(len(ordered) * 0.95)], 3)
                    if len(ordered) > 1
                    else round(ordered[0], 3),
                    "max_ms": round(max(ordered), 3),
                    "muestras": len(ordered),
                }
            total_p50 = sum(v["p50_ms"] for v in latencies.values())

            report["tenants"][tenant_id] = {
                "nombre": evaluation.tenant_name,
                "senalizacion": evaluation.flagging.as_dict(),
                "alerta": evaluation.alerting.as_dict(),
                "riesgo_por_clase": evaluation.risk_by_class,
                "cobertura_de_capas": evaluation.layer_coverage,
                "escenarios": evaluation.per_scenario,
                "latencias": latencies,
                "latencia_total_p50_ms": round(total_p50, 3),
            }

            # La ablacion se corre sobre el tenant con mas escenarios, que es
            # donde la senal es suficiente para que las diferencias signifiquen algo.
            if len(evaluation.per_scenario) >= 8:
                logger.info("ablacion sobre %s", tenant_id)
                report["ablacion"][tenant_id] = run_ablation(scope, engine)

    report["segundos"] = round(time.perf_counter() - started, 1)
    return report


# --------------------------------------------------------------------------- #
# Informe en Markdown
# --------------------------------------------------------------------------- #


def _table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |"]
    lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def render_markdown(report: dict) -> str:
    """Redacta el informe de metricas listo para citar en el documento."""
    lines: list[str] = [
        "# Metricas del prototipo",
        "",
        "> Generado por `make eval`. No editar a mano: se reescribe en cada corrida.",
        "",
        f"- Fecha: {report['generado']}",
        f"- Respaldo semantico activo: `{report['respaldo_semantico']}`",
        f"- Duracion de la evaluacion: {report['segundos']} s",
        "",
        "## Umbrales operativos",
        "",
        "Se reportan dos definiciones de acierto, porque el sistema tiene dos",
        "respuestas distintas y promediarlas oculta informacion:",
        "",
        "- **Senalizacion** (riesgo >= sospechoso): marca el correo en la bandeja",
        "  sin notificar. Conviene que sea sensible.",
        "- **Alerta** (riesgo >= riesgoso): dispara notificacion. Conviene que sea",
        "  especifica.",
        "",
        "Un cambio de datos bancarios legitimo *debe* caer en senalizacion y no en",
        "alerta. Con una sola metrica, ese comportamiento correcto se contaria como",
        "error.",
        "",
    ]

    # -- capa 5 ------------------------------------------------------------ #
    models = report.get("modelos") or {}
    if models:
        lines += ["## Capa 5: modelo semantico sobre SpaPhish", ""]
        rows: list[list[str]] = []
        for key, label in (("baseline", "TF-IDF + reg. logistica"), ("beto", "BETO multi-tarea")):
            metrics = models.get(key)
            if not metrics:
                continue
            test = metrics["binario"]["prueba_calibrado"]
            rows.append(
                [
                    label,
                    f"{test['f1']:.4f}",
                    f"{test['precision']:.4f}",
                    f"{test['recall']:.4f}",
                    f"{test['roc_auc']:.4f}",
                    f"{test['tasa_falsos_positivos']:.4f}",
                    f"{metrics.get('segundos_de_entrenamiento', 0) / 60:.1f} min",
                ]
            )
        if rows:
            lines += [
                _table(
                    ["Modelo", "F1", "Precision", "Recall", "ROC-AUC", "FPR", "Entrenamiento"],
                    rows,
                ),
                "",
                "Particion de prueba, umbral calibrado sobre validacion con techo de",
                "falsos positivos del 5 %.",
                "",
            ]

        # Persuasion
        for key, label in (("baseline", "baseline"), ("beto", "BETO")):
            metrics = models.get(key)
            if not metrics or not metrics.get("persuasion", {}).get("prueba"):
                continue
            prueba = metrics["persuasion"]["prueba"]
            lines += [
                f"### Dimensiones de persuasion — {label}",
                "",
                f"F1 macro **{prueba['f1_macro']:.4f}**, micro **{prueba['f1_micro']:.4f}**.",
                "",
                _table(
                    ["Dimension", "F1", "Precision", "Recall", "Prevalencia"],
                    [
                        [
                            dimension,
                            f"{values['f1']:.3f}",
                            f"{values['precision']:.3f}",
                            f"{values['recall']:.3f}",
                            f"{values['prevalencia']:.2f}",
                        ]
                        for dimension, values in prueba["por_dimension"].items()
                    ],
                ),
                "",
            ]

        # Acuerdo entre anotadores del corpus.
        agreement = (models.get("beto") or models.get("baseline") or {}).get("acuerdo_anotadores")
        if agreement:
            lines += [
                "### Acuerdo entre anotadores de SpaPhish",
                "",
                "El informe califica al corpus de alta confiabilidad por su anotacion",
                "triple con adjudicacion. Estas son las cifras observadas, que",
                "contextualizan el F1 alcanzable por dimension: ninguna metrica puede",
                "superar consistentemente el acuerdo humano.",
                "",
                _table(
                    ["Dimension", "Acuerdo unanime", "Kappa de Fleiss", "Prevalencia"],
                    [
                        [
                            dimension,
                            f"{values['acuerdo_unanime']:.3f}",
                            f"{values['kappa_fleiss']:.3f}",
                            f"{values['prevalencia_consenso']:.3f}",
                        ]
                        for dimension, values in agreement.items()
                    ],
                ),
                "",
            ]

    # -- motor completo ---------------------------------------------------- #
    lines += ["## Motor completo sobre el buzon sintetico", ""]
    for tenant_id, data in report["tenants"].items():
        flag, alert = data["senalizacion"], data["alerta"]
        lines += [
            f"### {data['nombre']} (`{tenant_id}`)",
            "",
            _table(
                ["Umbral", "Precision", "Recall", "F1", "FPR", "VP", "FP", "VN", "FN"],
                [
                    [
                        "Senalizacion",
                        f"{flag['precision']:.4f}",
                        f"{flag['recall']:.4f}",
                        f"{flag['f1']:.4f}",
                        f"{flag['tasa_falsos_positivos']:.4f}",
                        str(flag["verdaderos_positivos"]),
                        str(flag["falsos_positivos"]),
                        str(flag["verdaderos_negativos"]),
                        str(flag["falsos_negativos"]),
                    ],
                    [
                        "Alerta",
                        f"{alert['precision']:.4f}",
                        f"{alert['recall']:.4f}",
                        f"{alert['f1']:.4f}",
                        f"{alert['tasa_falsos_positivos']:.4f}",
                        str(alert["verdaderos_positivos"]),
                        str(alert["falsos_positivos"]),
                        str(alert["verdaderos_negativos"]),
                        str(alert["falsos_negativos"]),
                    ],
                ],
            ),
            "",
        ]

        risk = data["riesgo_por_clase"]
        if "separacion" in risk:
            lines += [
                f"Riesgo promedio: phishing **{risk['phishing']['riesgo_promedio']}**, "
                f"legitimo **{risk['legitimo']['riesgo_promedio']}**. "
                f"Separacion entre el ataque menos riesgoso y el legitimo mas "
                f"riesgoso: **{risk['separacion']}** puntos.",
                "",
            ]

        coverage = data["cobertura_de_capas"]
        lines += [
            f"**Cobertura de capas esperadas:** "
            f"{coverage['escenarios_con_cobertura_completa']}/"
            f"{coverage['escenarios_con_capas_declaradas']} escenarios activaron "
            f"todas las capas que su diseno declara "
            f"({coverage['proporcion']:.0%}).",
            "",
        ]
        if coverage["faltantes_por_capa"]:
            lines += [
                f"Capas que faltaron: `{coverage['faltantes_por_capa']}`.",
                "",
            ]

        if data["latencias"]:
            lines += [
                "#### Latencia por capa",
                "",
                _table(
                    ["Capa", "p50 (ms)", "p95 (ms)", "max (ms)"],
                    [
                        [
                            f"{key.replace('capa_', '')} · {values['nombre']}",
                            f"{values['p50_ms']:.2f}",
                            f"{values['p95_ms']:.2f}",
                            f"{values['max_ms']:.2f}",
                        ]
                        for key, values in data["latencias"].items()
                    ],
                ),
                "",
                f"Suma de medianas: **{data['latencia_total_p50_ms']:.1f} ms** por correo.",
                "",
            ]

        if data["escenarios"]:
            lines += [
                "#### Detalle por escenario",
                "",
                _table(
                    ["Escenario", "Verdad", "Riesgo", "Nivel", "Esperadas", "Activadas", "Faltan"],
                    [
                        [
                            item["escenario"],
                            item["verdad"],
                            f"{item['riesgo']:.1f}",
                            item["nivel"],
                            str(item["capas_esperadas"]) or "—",
                            str(item["capas_activadas"]),
                            str(item["capas_faltantes"]) if item["capas_faltantes"] else "—",
                        ]
                        for item in sorted(data["escenarios"], key=lambda i: -i["riesgo"])
                    ],
                ),
                "",
            ]

    # -- ablacion ---------------------------------------------------------- #
    if report["ablacion"]:
        lines += [
            "## Ablacion por capa",
            "",
            "Se apaga una capa por vez y se vuelve a medir. Una capa apagada no",
            "aporta un cero al promedio: declara confianza nula y la fusion la",
            "excluye, de modo que la caida mide el aporte de la capa y no el efecto",
            "de meter un cero en una media ponderada.",
            "",
        ]
        for tenant_id, ablation in report["ablacion"].items():
            complete = ablation["completo"]
            lines += [
                f"### `{tenant_id}`",
                "",
                f"Motor completo: F1 de senalizacion "
                f"**{complete['senalizacion']['f1']:.4f}**, "
                f"F1 de alerta **{complete['alerta']['f1']:.4f}**.",
                "",
                _table(
                    [
                        "Capa apagada",
                        "F1 senalizacion",
                        "Caida",
                        "F1 alerta",
                        "Caida",
                        "Recall senal.",
                        "FPR",
                    ],
                    [
                        [
                            f"{key.replace('capa_', '')} · {values['nombre_capa']}",
                            f"{values['senalizacion']['f1']:.4f}",
                            f"{values['caida_f1_senalizacion']:+.4f}",
                            f"{values['alerta']['f1']:.4f}",
                            f"{values['caida_f1_alerta']:+.4f}",
                            f"{values['senalizacion']['recall']:.4f}",
                            f"{values['senalizacion']['tasa_falsos_positivos']:.4f}",
                        ]
                        for key, values in ablation["sin_capa"].items()
                    ],
                ),
                "",
                "#### Cada capa por si sola",
                "",
                _table(
                    ["Unica capa activa", "F1", "Precision", "Recall"],
                    [
                        [
                            f"{key.replace('capa_', '')} · {values['nombre_capa']}",
                            f"{values['senalizacion']['f1']:.4f}",
                            f"{values['senalizacion']['precision']:.4f}",
                            f"{values['senalizacion']['recall']:.4f}",
                        ]
                        for key, values in ablation["solo_capa"].items()
                    ],
                ),
                "",
            ]

    # -- limitaciones ------------------------------------------------------ #
    lines += [
        "## Limitaciones de esta evaluacion",
        "",
        "0. **Varianza por el tamano de la muestra.** El conjunto de escenarios es",
        "   chico: con 27 correos legitimos, un unico falso positivo desplaza el FPR",
        "   3,7 puntos, y con 16 ataques un solo caso mueve el F1 varios puntos. Por",
        "   eso `make seed` fija la fecha de referencia del buzon: sin fijarla, solo",
        "   cambiar la hora de la corrida mueve el F1 de un tenant entre 0,909 y",
        "   0,968. Las cifras de este informe corresponden a la referencia fija;",
        "   `make seed-ahora` permite medir esa varianza a proposito. Conviene leer",
        "   los conteos absolutos de la matriz de confusion antes que las",
        "   proporciones.",
        "1. El buzon es **sintetico y propio**: sus escenarios los diseno el mismo",
        "   equipo que construyo el motor, asi que las cifras sobre el son una",
        "   prueba de que el sistema hace lo que se propuso, no una estimacion de",
        "   su desempeno frente a ataques reales no vistos.",
        "2. Las cifras de SpaPhish si son sobre una particion de prueba aislada, con",
        "   control de fuga por agrupamiento de casi-duplicados, pero miden **solo la",
        "   capa 5**: no hay corpus publico con el contexto organizacional que",
        "   necesitan las capas 1, 2 y 4.",
        "3. El conjunto de escenarios es chico (decenas), asi que un solo caso mueve",
        "   varios puntos de F1. Conviene leer los conteos absolutos, no solo las",
        "   proporciones.",
        "4. El sesgo de dominio no se puede estimar con un unico corpus: exige el",
        "   conjunto propio generado por el uso de la plataforma, que el informe",
        "   planifica y todavia no existe.",
        "5. **Los falsos positivos de senalizacion son de cola horaria.** Los que",
        "   quedan provienen de correos legitimos ubicados en la cola de la",
        "   distribucion horaria de su remitente: con diez o veinte correos de",
        "   historial, las ventanas a mas de dos desvios estan vacias, asi que la",
        "   capa 1 informa -correctamente- que ese remitente nunca escribio a esa",
        "   hora. Es discutible si contarlo como error: un proveedor con diez correos",
        "   todos entre las 9 y las 18 escribiendo a las 20:30 es efectivamente",
        "   inusual. Se cuentan como falsos positivos porque el correo es legitimo,",
        "   y se deja constancia de que el nivel alcanzado es *sospechoso* -marca",
        "   visual, sin notificar- y no *alerta*.",
        "",
    ]

    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    settings = get_settings()

    report = evaluate_all()

    docs = settings.resolve("docs")
    docs.mkdir(parents=True, exist_ok=True)
    json_path = docs / "metricas.json"
    markdown_path = docs / "metricas.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    markdown_path.write_text(render_markdown(report))

    print("\n" + "═" * 68)
    print(" Evaluacion del prototipo")
    print("═" * 68)
    print(f"  respaldo semantico: {report['respaldo_semantico']}")
    for _tenant_id, data in report["tenants"].items():
        flag, alert = data["senalizacion"], data["alerta"]
        print(f"\n  {data['nombre']}")
        print(
            f"    senalizacion  P={flag['precision']:.3f} R={flag['recall']:.3f} "
            f"F1={flag['f1']:.3f} FPR={flag['tasa_falsos_positivos']:.3f}"
        )
        print(
            f"    alerta        P={alert['precision']:.3f} R={alert['recall']:.3f} "
            f"F1={alert['f1']:.3f} FPR={alert['tasa_falsos_positivos']:.3f}"
        )
        coverage = data["cobertura_de_capas"]
        print(
            f"    cobertura de capas esperadas: "
            f"{coverage['escenarios_con_cobertura_completa']}/"
            f"{coverage['escenarios_con_capas_declaradas']}"
        )
        print(f"    latencia total p50: {data['latencia_total_p50_ms']:.1f} ms")

    print(f"\n  informe: {markdown_path}")
    print(f"  datos:   {json_path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
