"""Orquestacion del recorrido completo del dato.

Es el flujo que describe la Seccion 3.1 del informe, de punta a punta:

    conector -> preprocesamiento y anonimizacion -> motor multicapa
             -> fusion y explicacion -> persistencia del veredicto

Todo lo que evalua un correo pasa por aca: la bandeja, el analisis en vivo de un
texto pegado en la interfaz, el conector Gmail y la evaluacion del experimento.
Que sea un solo camino no es prolijidad: es lo que garantiza que las metricas del
informe midan el mismo codigo que corre en la demo.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Iterable, Sequence
from datetime import datetime

from antiphishing.config import RiskLevel, Settings, get_settings
from antiphishing.engine.contracts import EngineVerdict
from antiphishing.engine.multilayer import ENGINE_VERSION, MultiLayerEngine
from antiphishing.ingest.base import Address, NormalizedEmail
from antiphishing.models_db import Mailbox, Message, Verdict
from antiphishing.notificaciones import notificar_alerta
from antiphishing.persistence import (
    make_vault,
    message_row_to_normalized,
    store_email,
)
from antiphishing.preprocess.pii import PIIAnonymizer, TenantVault
from antiphishing.profiling import ProfileBuilder
from antiphishing.tenancy import SqlTenantKnowledge, TenantScope

logger = logging.getLogger(__name__)

# Serializa las pasadas de puntuacion dentro del proceso. Ver score_pending.
_SCORING_LOCK = threading.Lock()


def build_anonymizer(scope: TenantScope) -> PIIAnonymizer:
    """Arma el anonimizador con los nombres y direcciones conocidos del tenant.

    Conocer los nombres propios del tenant mejora la deteccion: una lista de
    entidades reales es mas precisa que cualquier heuristica sobre mayusculas, y
    evita anonimizar de mas, que es lo que degradaria a la capa semantica.
    """
    mailboxes = scope.all(scope.select(Mailbox))
    from antiphishing.models_db import SenderProfileRow

    profiles = scope.all(scope.select(SenderProfileRow))
    names: list[str] = [m.display_name for m in mailboxes if m.display_name]
    for profile in profiles:
        names.extend(profile.display_names or ())

    return PIIAnonymizer(
        known_names=names,
        known_emails=[m.email for m in mailboxes],
    )


def tenant_thresholds(scope: TenantScope, settings: Settings) -> tuple[float, float, float]:
    """Umbrales del tenant, con los de configuracion como respaldo."""
    tenant = scope.tenant
    return (
        tenant.threshold_suspicious
        if tenant.threshold_suspicious is not None
        else settings.threshold_suspicious,
        tenant.threshold_risky if tenant.threshold_risky is not None else settings.threshold_risky,
        tenant.threshold_critical
        if tenant.threshold_critical is not None
        else settings.threshold_critical,
    )


class AnalysisPipeline:
    """Evalua correos de un tenant y persiste sus veredictos."""

    def __init__(
        self,
        scope: TenantScope,
        engine: MultiLayerEngine | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._scope = scope
        self._settings = settings or get_settings()
        self._engine = engine or MultiLayerEngine(self._settings)
        self._knowledge = SqlTenantKnowledge(scope)
        self._anonymizer = build_anonymizer(scope)
        self._vault: TenantVault = make_vault(scope.tenant_id)
        self._thresholds = tenant_thresholds(scope, self._settings)

    @property
    def engine(self) -> MultiLayerEngine:
        return self._engine

    @property
    def anonymizer(self) -> PIIAnonymizer:
        return self._anonymizer

    def refresh_knowledge(self) -> None:
        """Descarta el cache del conocimiento del tenant.

        Necesario despues de ingerir correos nuevos: los perfiles y el grafo
        cambiaron y el cache quedo viejo.
        """
        self._knowledge = SqlTenantKnowledge(self._scope)

    # -- evaluacion ------------------------------------------------------- #

    def evaluate_email(self, email: NormalizedEmail) -> EngineVerdict:
        """Evalua un correo del dominio sin persistir nada.

        Lo usa el analisis en vivo de la interfaz: se pega un texto, se ve el
        veredicto, no queda nada guardado.
        """
        anonymization = self._anonymizer.anonymize(email.text_for_model)
        return self._engine.evaluate(
            email,
            self._knowledge,
            anonymized_text=anonymization.text,
            pii_counts=anonymization.counts,
            thresholds=self._thresholds,
        )

    def evaluate_row(self, row: Message) -> EngineVerdict:
        """Evalua un correo ya guardado, reusando su texto anonimizado."""
        self._scope.assert_owned(row)
        email = message_row_to_normalized(row)
        anonymized_text = row.anonymized_text
        pii_counts = row.pii_counts or {}
        if not anonymized_text:
            # Una fila sin texto anonimizado no habilita el crudo: se anonimiza
            # en el momento, igual que en el analisis en vivo.
            anonymization = self._anonymizer.anonymize(email.text_for_model)
            anonymized_text = anonymization.text
            pii_counts = dict(anonymization.counts)
        return self._engine.evaluate(
            email,
            self._knowledge,
            anonymized_text=anonymized_text,
            pii_counts=pii_counts,
            thresholds=self._thresholds,
        )

    def score_row(self, row: Message, overwrite: bool = False) -> Verdict:
        """Evalua un correo guardado y persiste su veredicto."""
        if row.verdict is not None and not overwrite:
            return row.verdict

        verdict = self.evaluate_row(row)
        stored = row.verdict
        if stored is None:
            stored = Verdict(tenant_id=self._scope.tenant_id, message_pk=row.id)
            self._scope.add(stored)
            row.verdict = stored

        stored.risk = verdict.risk
        stored.level = verdict.level
        stored.explanation = verdict.explanation
        stored.recommended_actions = list(verdict.recommended_actions)
        stored.layers = [ls.as_dict() for ls in verdict.layers]
        stored.boosts = [
            {
                "code": b.code,
                "amount": round(b.amount, 4),
                "evidence": b.evidence,
                "layers": list(b.layers),
            }
            for b in verdict.boosts
        ]
        stored.triggered_layers = list(verdict.triggered_layers)
        stored.total_latency_ms = verdict.total_latency_ms
        stored.engine_version = ENGINE_VERSION
        stored.semantic_backend = self._engine.semantic_backend
        stored.created_at = datetime.now()

        # RF-10: la alerta le llega a quien recibe y, si es critica, a quien decide.
        if stored.level != RiskLevel.CLEAN and not row.is_history:
            if stored.id is None:
                self._scope.flush()
            notificar_alerta(self._scope, row, stored)
        return stored

    def score_pending(self, overwrite: bool = False, limit: int | None = None) -> int:
        """Puntua los correos visibles del tenant que no tengan veredicto.

        **Confirma de a un mensaje, no al final.** SQLite admite un solo escritor,
        y puntuar 43 correos con las cinco capas lleva decenas de segundos: si toda
        la pasada ocurriera en una sola transaccion, cualquier otra peticion que
        escribiera moriria con "database is locked" y devolveria 500. Es un
        escenario cotidiano de exposicion -abrir la bandeja y el panel casi a la
        vez, o recargar la pagina-, y se reprodujo con cuatro peticiones
        concurrentes: tres de cuatro fallaban.

        Confirmar por mensaje libera el candado entre uno y otro. El costo es mas
        transacciones; el beneficio es que la demo no se cae.
        """
        stmt = (
            self._scope.select(Message)
            .where(Message.is_history.is_(False))
            .order_by(Message.received_at.desc())
        )
        rows = self._scope.all(stmt)

        scored = 0
        # El candado evita que dos peticiones concurrentes hagan el mismo trabajo.
        # No es necesario para la correccion -``score_row`` respeta el veredicto ya
        # existente- pero ahorra recalcular la bandeja entera dos veces.
        with _SCORING_LOCK:
            for row in rows:
                if row.verdict is not None and not overwrite:
                    continue
                self.score_row(row, overwrite=overwrite)
                self._scope.session.commit()
                scored += 1
                if limit is not None and scored >= limit:
                    break
        return scored

    # -- ingesta ---------------------------------------------------------- #

    def ingest(
        self,
        emails: Iterable[NormalizedEmail],
        is_history: bool = False,
        score: bool = True,
    ) -> tuple[int, int]:
        """Persiste, puntua y perfila correos nuevos, **en ese orden**.

        Devuelve (guardados, puntuados). El historial se perfila pero no se
        puntua: no tiene sentido alertar sobre correos de hace tres meses, y su
        unica funcion es alimentar el contexto.

        **El orden entre puntuar y perfilar es crítico y estuvo mal.** La version
        anterior perfilaba todos los correos y despues los puntuaba, con lo cual
        cada mensaje se evaluaba contra un perfil que ya lo incluia. Las
        consecuencias, medidas:

        - La capa 2 nunca emitia ``GRAPH_FIRST_CONTACT_*``, porque la arista ya
          existia: el correo del atacante la habia creado. Y sin esa senal, el
          refuerzo ``FIRST_CONTACT_SENSITIVE_REQUEST`` jamas se disparaba.
        - El nombre visible del atacante quedaba registrado como una direccion
          legitima de ese nombre, asi que ``DISPLAY_NAME_SPOOF`` se apagaba.
        - La hora del propio correo entraba en el histograma del remitente y
          diluia su anomalia.

        En un caso concreto -un BEC de las 4 AM pidiendo cambio de CBU desde un
        remitente con seis correos previos- el riesgo pasaba de 86 (critico) a
        quedar por debajo del umbral. Y el defecto **solo afectaba al camino de
        produccion**: el seed puntua y perfila por separado, asi que las metricas
        del informe no lo mostraban. Era un bug que la demo sembrada no podia
        revelar.

        Ahora se puntua primero, con el conocimiento previo a estos correos, y se
        perfila despues. Es el mismo principio que separa el historial de la
        bandeja evaluada en el buzon sintetico: un correo no puede contribuir al
        contexto contra el cual se lo juzga.
        """
        builder = ProfileBuilder(self._scope)
        stored_rows: list[tuple[Message, NormalizedEmail]] = []
        new_count = 0

        for email in emails:
            existing = self._scope.first(
                self._scope.select(Message).where(Message.message_id == email.message_id)
            )
            row = store_email(
                self._scope, email, self._anonymizer, self._vault, is_history=is_history
            )
            if existing is None:
                new_count += 1
            stored_rows.append((row, email))

        self._scope.flush()

        # 1) Puntuar con el conocimiento ANTERIOR a estos correos.
        scored = 0
        if score and not is_history:
            for row, _ in stored_rows:
                if row.verdict is None:
                    self.score_row(row)
                    scored += 1
            self._scope.session.commit()

        # 2) Recien ahora incorporarlos al perfil y al grafo, para que cuenten
        #    como contexto de los correos que lleguen despues.
        for _, email in stored_rows:
            builder.observe(email)
        builder.flush(self._scope.tenant.domains or ())
        self.refresh_knowledge()

        return new_count, scored


def normalized_from_raw_text(
    tenant_id: str,
    mailbox: str,
    sender: str,
    subject: str,
    body: str,
    received_at: datetime | None = None,
    headers: Sequence[tuple[str, str]] | None = None,
) -> NormalizedEmail:
    """Arma un correo del dominio desde campos sueltos.

    Lo usa el analisis en vivo: la pantalla donde se pega un correo y se ve el
    veredicto al instante, que es el momento mas demostrativo de la exposicion.
    """
    stamp = received_at or datetime.now()
    digest = hashlib.sha256(
        f"{tenant_id}|{sender}|{subject}|{body}|{stamp.isoformat()}".encode()
    ).hexdigest()[:16]

    return NormalizedEmail(
        message_id=f"<live-{digest}@antiphishing.demo>",
        tenant_id=tenant_id,
        mailbox=mailbox,
        sender=Address.parse(sender),
        subject=subject,
        body_text=body,
        sent_at=stamp,
        received_at=stamp,
        source="paste",
        recipients=(Address(email=mailbox),),
        headers=dict(headers or ()),
    )
