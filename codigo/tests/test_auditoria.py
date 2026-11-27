"""Regresiones de los defectos que encontro la auditoria adversarial.

Cada test corresponde a un defecto confirmado y reproducido. Estan juntos en un
archivo aparte a proposito: sirven de registro de que esos casos concretos se
verificaron, y son lo primero que hay que mirar si alguna vez vuelven.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from antiphishing.preprocess.pii import (
    PIIAnonymizer,
    cbu_check_digits,
    cuit_check_digit,
)


def _cbu(bank_branch: str = "0170099", account: str = "4500067890123") -> str:
    dv1, dv2 = cbu_check_digits(bank_branch, account)
    return f"{bank_branch}{dv1}{account}{dv2}"


def _cuit(first_ten: str = "3071234567") -> str:
    return f"{first_ten[:2]}-{first_ten[2:]}-{cuit_check_digit(first_ten)}"


# --------------------------------------------------------------------------- #
# 1. El CBU escrito en bloques salia en claro hacia la inferencia remota
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "formato",
    [
        "corrido",
        "bloques_de_cuatro",
        "ocho_mas_catorce",
        "con_guiones",
        "con_puntos",
    ],
)
def test_el_cbu_se_detecta_en_cualquier_formato(formato):
    """El patron rigido solo aceptaba 8+14: la forma de los bancos no matcheaba.

    Los bancos, los resumenes de homebanking y los correos reales escriben el CBU
    en bloques de cuatro. Con el patron viejo no se detectaba, salia en claro hacia
    el modelo remoto, y la pantalla de privacidad informaba que el mensaje no
    contenia informacion personal.
    """
    cbu = _cbu()
    escrito = {
        "corrido": cbu,
        "bloques_de_cuatro": " ".join(cbu[i : i + 4] for i in range(0, 22, 4)),
        "ocho_mas_catorce": f"{cbu[:8]} {cbu[8:]}",
        "con_guiones": "-".join(cbu[i : i + 4] for i in range(0, 22, 4)),
        "con_puntos": ".".join(cbu[i : i + 4] for i in range(0, 22, 4)),
    }[formato]

    resultado = PIIAnonymizer().anonymize(f"Transferir al CBU {escrito} antes del viernes")

    assert resultado.counts.get("CBU") == 1, f"CBU no detectado escrito como {formato}"
    # Ningun tramo de digitos del CBU debe sobrevivir en el texto de salida.
    for bloque in (cbu[:8], cbu[8:16], cbu[16:]):
        assert bloque not in resultado.text.replace(" ", "").replace("-", "").replace(".", "")


def test_el_cbu_de_un_banco_con_codigo_cero_no_se_confunde_con_telefono():
    """Con bancos cuyo codigo empieza en 0 el patron de telefono se comia el CBU.

    Dejaba los ultimos digitos en claro y el panel reportaba un telefono
    inexistente sobre un mensaje que contenia un CBU.
    """
    cbu = _cbu("0110599", "1234567890123")  # Banco Nacion
    escrito = " ".join(cbu[i : i + 4] for i in range(0, 22, 4))

    resultado = PIIAnonymizer().anonymize(f"CBU {escrito}")

    assert resultado.counts.get("CBU") == 1
    assert "TELEFONO" not in resultado.counts


def test_el_cbu_no_se_come_el_numero_que_le_sigue():
    """El tramo enmascarado se acota al identificador, no a la corrida entera."""
    cbu = _cbu()
    resultado = PIIAnonymizer().anonymize(f"CBU {cbu} por un monto de 15.000 unidades")

    assert resultado.counts.get("CBU") == 1
    assert "15.000" in resultado.text


@pytest.mark.parametrize("separador", ["-", ".", "", " "])
def test_el_cuit_se_detecta_con_cualquier_separador(separador):
    cuit = _cuit().replace("-", separador)
    resultado = PIIAnonymizer().anonymize(f"CUIT {cuit}")
    assert resultado.counts.get("CUIT") == 1


def test_no_se_marcan_numeros_que_no_validan_checksum():
    """El checksum es lo que mantiene bajo el falso positivo del nuevo enfoque."""
    plano = PIIAnonymizer()

    # Once digitos que no son un CUIT valido.
    remito = plano.anonymize("Numero de remito 12345678901 del deposito")
    assert "CUIT" not in remito.counts

    # Veintidos digitos que no son un CBU valido.
    factura = plano.anonymize("Expediente 1111111111111111111111 del ano pasado")
    assert "CBU" not in factura.counts


# --------------------------------------------------------------------------- #
# 2. ingest() perfilaba el correo antes de puntuarlo
# --------------------------------------------------------------------------- #


def test_ingest_puntua_antes_de_perfilar(two_tenants):
    """Un correo no puede contribuir al contexto contra el cual se lo juzga.

    La version anterior perfilaba primero, asi que la arista del grafo ya existia
    cuando la capa 2 la consultaba: nunca emitia primer contacto, y el refuerzo
    correspondiente jamas se disparaba. El defecto solo afectaba al camino de
    produccion -el conector Gmail-, porque el buzon sembrado puntua y perfila por
    separado. Era un bug que la demo no podia revelar.
    """
    from antiphishing.ingest.base import Address, AuthResults, NormalizedEmail
    from antiphishing.models_db import Message, SenderProfileRow
    from antiphishing.pipeline import AnalysisPipeline
    from antiphishing.tenancy import TenantScope

    from tests.conftest import ANDINA

    scope = TenantScope(two_tenants, ANDINA)

    # El tenant necesita historial para que la capa 2 tenga opinion: sin grafo se
    # abstiene, y con razon. Se le dan perfiles suficientes para superar el minimo
    # de confianza.
    for indice in range(6):
        scope.add(
            SenderProfileRow(
                sender_email=f"contacto{indice}@arriba.com.ar",
                message_count=40,
                first_seen=datetime(2026, 5, 1, 9, 0),
                last_seen=datetime(2026, 8, 15, 9, 0),
                hour_histogram=[0] * 9 + [40] + [0] * 14,
                is_counterpart=True,
            )
        )
    two_tenants.commit()

    pipeline = AnalysisPipeline(scope)

    momento = datetime(2026, 8, 19, 4, 12)
    correo = NormalizedEmail(
        message_id="<auditoria-ingest@test>",
        tenant_id=ANDINA,
        mailbox="pagos@andina.com.ar",
        sender=Address(email="desconocido@proveedor-nuevo.com", display_name="Proveedor Nuevo"),
        subject="Cambio de cuenta",
        body_text=f"Transferir al CBU {_cbu()} hoy mismo, es urgente.",
        sent_at=momento,
        received_at=momento,
        recipients=(Address(email="pagos@andina.com.ar"),),
        auth=AuthResults("pass", "pass", "pass"),
    )

    pipeline.ingest([correo], is_history=False, score=True)

    fila = scope.first(scope.select(Message).where(Message.message_id == correo.message_id))
    assert fila is not None and fila.verdict is not None

    # La capa 2 tiene que haber visto un primer contacto.
    assert 2 in (fila.verdict.triggered_layers or []), (
        "la capa 2 no se activo: el correo ya estaba en su propio grafo"
    )
    codigos = {
        senal["code"] for capa in (fila.verdict.layers or []) for senal in capa.get("signals", ())
    }
    assert any(c.startswith("GRAPH_FIRST_CONTACT") for c in codigos), (
        f"falta la senal de primer contacto; se emitieron {sorted(codigos)}"
    )


def test_ingest_si_incorpora_el_correo_para_los_siguientes(two_tenants):
    """Puntuar primero no debe impedir que el correo alimente el contexto."""
    from antiphishing.ingest.base import Address, NormalizedEmail
    from antiphishing.pipeline import AnalysisPipeline
    from antiphishing.tenancy import SqlTenantKnowledge, TenantScope

    from tests.conftest import ANDINA

    scope = TenantScope(two_tenants, ANDINA)
    pipeline = AnalysisPipeline(scope)

    momento = datetime(2026, 8, 19, 10, 0)
    correo = NormalizedEmail(
        message_id="<auditoria-perfil@test>",
        tenant_id=ANDINA,
        mailbox="pagos@andina.com.ar",
        sender=Address(email="contacto@nuevo.com", display_name="Contacto"),
        subject="Presentacion",
        body_text="Buen dia, nos presentamos como proveedores de la zona.",
        sent_at=momento,
        received_at=momento,
        recipients=(Address(email="pagos@andina.com.ar"),),
    )
    pipeline.ingest([correo], is_history=False, score=True)

    # Despues de ingerir, el remitente ya es parte del contexto del tenant.
    conocimiento = SqlTenantKnowledge(scope)
    assert conocimiento.sender_profile("contacto@nuevo.com") is not None
    assert conocimiento.relationship("contacto@nuevo.com", "pagos@andina.com.ar") is not None


# --------------------------------------------------------------------------- #
# 3. La clave de la API y el cuerpo del correo en mensajes de error
# --------------------------------------------------------------------------- #


def test_el_error_del_conector_no_arrastra_el_cuerpo_del_correo():
    """``last_error`` se sirve por la API, asi que no puede contener PII.

    Un fallo de SQLAlchemy sobre el INSERT incluye en su texto la sentencia y sus
    parametros, es decir el asunto y el cuerpo sin anonimizar.
    """
    from antiphishing.ingest.gmail import _safe_error

    simulado = Exception(
        "(sqlite3.IntegrityError) UNIQUE constraint failed "
        "[SQL: INSERT INTO messages (subject, body_text) VALUES (?, ?)] "
        "[parameters: ('Cambio de CBU', 'Transferir al CBU 0170099245000678901237')]"
    )
    seguro = _safe_error(simulado)

    assert "CBU 0170099" not in seguro
    assert "INSERT INTO" not in seguro
    assert "Exception" in seguro


def test_los_errores_propios_si_conservan_su_mensaje():
    """No hay que perder los mensajes utiles: solo los que arrastran datos."""
    from antiphishing.ingest.gmail import GmailNotConfigured, _safe_error

    seguro = _safe_error(GmailNotConfigured("Ejecutar: make gmail-auth"))
    assert "make gmail-auth" in seguro


def test_la_clave_de_gemini_no_viaja_en_la_query_string():
    """Con la clave como parametro, cualquier error de red la imprime en el log."""
    import inspect

    from antiphishing.ml import contrast

    fuente = inspect.getsource(contrast.GeminiContrast.classify)
    assert "x-goog-api-key" in fuente, "la clave deberia ir en un encabezado"
    assert 'params={"key"' not in fuente, "la clave no debe ir en la query string"


# --------------------------------------------------------------------------- #
# 4. Configuracion insegura silenciosa
# --------------------------------------------------------------------------- #


def test_se_advierte_la_clave_maestra_de_desarrollo():
    """Con la clave por defecto todas las claves derivadas son calculables."""
    from antiphishing.config import DEFAULT_DEV_MASTER_KEY, Settings, warn_if_insecure

    avisos = warn_if_insecure(Settings(master_key=DEFAULT_DEV_MASTER_KEY))
    assert any("AP_MASTER_KEY" in a for a in avisos)

    propios = warn_if_insecure(Settings(master_key="una-clave-propia-larga-y-aleatoria"))
    assert not any("AP_MASTER_KEY" in a for a in propios)


def test_se_advierte_la_escritura_de_etiquetas_en_la_casilla_real():
    from antiphishing.config import Settings, warn_if_insecure

    avisos = warn_if_insecure(Settings(master_key="clave-propia", gmail_enable_labels=True))
    assert any("ESCRIBIR" in a for a in avisos)


# --------------------------------------------------------------------------- #
# 5. El archivo WAL con cuerpos de correo fuera de .gitignore
# --------------------------------------------------------------------------- #


def test_los_archivos_wal_de_sqlite_estan_ignorados():
    """La base corre en WAL: los cuerpos viven ahi hasta el checkpoint.

    Sin estas reglas, un `git add -A` publicaria correo real en el repositorio
    de la tesis.

    El test pregunta por el **efecto** y no por el texto de la regla. Antes
    comparaba contra las cadenas literales `data/*.db-wal` y companie, y
    rompio cuando los patrones pasaron a ser recursivos (`data/**/*.db-wal`):
    el cambio hacia que se ignorara **mas** -tambien una copia de seguridad en
    un subdirectorio, que `data/*.db` dejaba pasar- y aun asi el test lo leyo
    como una regresion. Preguntandole a git directamente, cualquier forma de
    escribir la regla que cubra estos archivos pasa, y ninguna que los deje
    afuera.
    """
    import subprocess

    from antiphishing.config import REPO_ROOT

    candidatos = [
        "data/antiphishing.db",
        "data/antiphishing.db-wal",
        "data/antiphishing.db-shm",
        # El caso que motivo los patrones recursivos: una copia en un
        # subdirectorio tambien tiene cuerpos de correo adentro.
        "data/_backup/antiphishing.db",
        "data/_backup/antiphishing.db-wal",
    ]

    resultado = subprocess.run(
        ["git", "check-ignore", "--no-index", "--", *candidatos],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    ignorados = set(resultado.stdout.split())
    faltantes = [ruta for ruta in candidatos if ruta not in ignorados]
    assert not faltantes, f"git no ignora: {faltantes}"


# --------------------------------------------------------------------------- #
# 6. Contenido del correo fuera de sus canales: auditoria y capa semantica
# --------------------------------------------------------------------------- #


def test_la_auditoria_del_feedback_no_arrastra_el_asunto_del_mensaje(two_tenants):
    """El registro de auditoria guarda referencias, no contenido.

    El detalle del feedback persistia el asunto del mensaje, y la tabla entera se
    sirve por GET /api/audit: cualquier lector del registro de cambios terminaba
    leyendo contenido de correo ajeno.
    """
    from antiphishing.api.routes_inbox import submit_feedback
    from antiphishing.api.schemas import FeedbackIn
    from antiphishing.models_db import AuditLog, Message, User
    from antiphishing.tenancy import TenantScope

    from tests.conftest import ANDINA

    scope = TenantScope(two_tenants, ANDINA)
    fila = scope.first(scope.select(Message))
    assert fila is not None

    analista = User(
        tenant_id=ANDINA, email="analista@andina.com.ar", role="analista", status="activo"
    )
    submit_feedback(
        message_id=fila.id,
        payload=FeedbackIn(action="reportar", comment=""),
        scope=scope,
        usuario=analista,
    )

    registro = scope.first(scope.select(AuditLog).where(AuditLog.action == "feedback:reportar"))
    assert registro is not None
    assert "asunto" not in (registro.detail or {})
    assert fila.subject not in str(registro.detail)


def test_la_capa_semantica_nunca_recibe_texto_crudo(two_tenants):
    """El motor no tiene respaldo al cuerpo original si falta el anonimizado.

    El fallback ``anonymized_text or email.text_for_model`` hacia que un llamador
    que olvidara anonimizar mandara el cuerpo crudo -con CBU incluido- a la capa
    semantica sin que nada fallara. Ahora el motor se abstiene, y el pipeline
    anonimiza en el momento las filas guardadas sin texto anonimizado.
    """
    from antiphishing.engine.multilayer import MultiLayerEngine
    from antiphishing.models_db import Message
    from antiphishing.pipeline import AnalysisPipeline
    from antiphishing.tenancy import SqlTenantKnowledge, TenantScope

    from tests.conftest import ANDINA

    cbu = _cbu()

    class ClasificadorEspia:
        """Registra cada texto que llega a la capa 5."""

        backend_name = "espia"

        def __init__(self) -> None:
            self.textos: list[str] = []

        def predict(self, text: str):
            self.textos.append(text)
            from antiphishing.ml.infer import SemanticPrediction

            return SemanticPrediction(
                phishing_prob=0.5, margin=0.0, reliability=0.5, backend="espia"
            )

    scope = TenantScope(two_tenants, ANDINA)

    # 1) Llamada directa al motor sin texto anonimizado: la capa 5 se abstiene
    #    y el clasificador jamas ve el cuerpo.
    espia = ClasificadorEspia()
    engine = MultiLayerEngine(classifier=espia)
    fila = scope.first(scope.select(Message))
    assert fila is not None
    fila.body_text = f"Transferir al CBU {cbu} hoy mismo."
    fila.anonymized_text = ""
    two_tenants.commit()

    from antiphishing.persistence import message_row_to_normalized

    veredicto = engine.evaluate(message_row_to_normalized(fila), SqlTenantKnowledge(scope))
    assert espia.textos == [], "la capa 5 vio texto sin pasar por la anonimizacion"
    capa5 = next(c for c in veredicto.layers if c.layer == 5)
    assert capa5.confidence == 0.0

    # 2) El pipeline, ante una fila sin anonimizado, anonimiza en el momento:
    #    la capa 5 opina, pero sobre texto sin el CBU.
    espia2 = ClasificadorEspia()
    pipeline = AnalysisPipeline(scope, engine=MultiLayerEngine(classifier=espia2))
    pipeline.evaluate_row(fila)
    assert espia2.textos, "el pipeline debia anonimizar y evaluar la fila"
    assert all(cbu not in texto for texto in espia2.textos)
    assert any("[CBU_1]" in texto for texto in espia2.textos)


def test_la_respuesta_propia_no_se_evalua_como_amenaza_entrante(two_tenants):
    """Responder un phishing no puede generar una alerta sobre la respuesta.

    Se detecto sobre correo real: al responder desde la casilla conectada un
    mensaje de phishing, la respuesta -que cita el texto del ataque- entraba a la
    bandeja como critico 91. La capa 2 no reconocia a la casilla propia
    escribiendose a si misma y emitia GRAPH_INTERNAL_WITHOUT_HISTORY, y la capa 5
    leia el texto citado.

    El correo saliente se distingue por la etiqueta ``SENT`` de Google, que es
    autoritativa: un correo externo que **dice** venir de una direccion interna
    -el vector del BEC- no la tiene y sigue puntuandose.
    """
    from antiphishing.ingest.base import Address, NormalizedEmail
    from antiphishing.models_db import Message
    from antiphishing.pipeline import AnalysisPipeline
    from antiphishing.tenancy import TenantScope

    from tests.conftest import ANDINA

    scope = TenantScope(two_tenants, ANDINA)
    pipeline = AnalysisPipeline(scope)
    momento = datetime(2026, 8, 20, 21, 5)

    def _correo(message_id: str, saliente: bool) -> NormalizedEmail:
        return NormalizedEmail(
            message_id=message_id,
            tenant_id=ANDINA,
            mailbox="pagos@andina.com.ar",
            sender=Address(email="pagos@andina.com.ar", display_name="Pagos Andina"),
            subject="Re: CAMBIO CONTRASENA",
            body_text=(
                "Metete a este link para cambiar la contrasena urgente: "
                "http://andina-seguridad.com/validar"
            ),
            sent_at=momento,
            received_at=momento,
            recipients=(Address(email="pagos@andina.com.ar"),),
            is_outbound=saliente,
        )

    # El saliente entra como historial y no se puntua.
    pipeline.ingest([_correo("<propia@test>", saliente=True)], is_history=True, score=False)
    propia = scope.first(scope.select(Message).where(Message.message_id == "<propia@test>"))
    assert propia is not None
    assert propia.is_history is True, "el correo propio no deberia estar en la bandeja"
    assert propia.verdict is None, "el correo propio no deberia tener veredicto"

    # El mismo texto, pero entrante -alguien que dice ser interno-, si se puntua:
    # es el vector del BEC y no puede quedar sin evaluar.
    pipeline.ingest([_correo("<suplantada@test>", saliente=False)], is_history=False, score=True)
    suplantada = scope.first(scope.select(Message).where(Message.message_id == "<suplantada@test>"))
    assert suplantada is not None and suplantada.verdict is not None
    assert suplantada.verdict.risk > 0


def test_el_correo_automatico_no_genera_alertas(two_tenants):
    """Los rebotes son infraestructura, no correo: no son legitimos ni phishing.

    Se detecto sobre correo real: de 1.739 mensajes de un buzon, 1.148 eran
    rebotes y avisos de entrega, y el motor marco los 1.148 como alerta. La capa 2
    los ve como primer contacto sin historial, la 4 los ve llegar a cualquier hora
    y la 5 encuentra en ellos el vocabulario del fraude. El panel quedaba 95% rojo.

    Se identifican por marcadores de protocolo -no por el nombre del remitente-,
    y en particular por el retorno nulo de RFC 5321.
    """
    from antiphishing.ingest.base import Address, NormalizedEmail

    from tests.conftest import ANDINA

    momento = datetime(2026, 8, 20, 3, 14)

    def _correo(cabeceras: dict) -> NormalizedEmail:
        return NormalizedEmail(
            message_id=f"<auto-{len(cabeceras)}-{sorted(cabeceras)}@test>",
            tenant_id=ANDINA,
            mailbox="pagos@andina.com.ar",
            sender=Address(email="mailer-daemon@proveedor.com", display_name="Mail Delivery"),
            subject="Devolucion: no se pudo entregar el mensaje",
            body_text="Tu mensaje no pudo entregarse. Accion requerida: revisa la direccion.",
            sent_at=momento,
            received_at=momento,
            recipients=(Address(email="pagos@andina.com.ar"),),
            headers=cabeceras,
        )

    # Los tres marcadores de RFC que declaran correo de sistema.
    assert _correo({"Return-Path": "<>"}).is_automated
    assert _correo({"Auto-Submitted": "auto-replied"}).is_automated
    assert _correo(
        {"Content-Type": 'multipart/report; report-type=delivery-status; boundary="x"'}
    ).is_automated

    # Y lo que NO se considera automatico, a proposito: un boletin comercial
    # legitimo, y una notificacion que dice venir de no-reply -que es justo lo
    # que un atacante falsifica-. Excluirlos apagaria deteccion que hace falta.
    assert not _correo({"Precedence": "bulk"}).is_automated
    assert not _correo({"Return-Path": "<no-reply@banco.com>"}).is_automated
    assert not _correo({"Auto-Submitted": "no"}).is_automated


def test_un_proveedor_gratuito_no_es_dominio_conocido_del_tenant(two_tenants):
    """gmail.com no identifica a una organizacion: cada direccion es un tercero.

    Se detecto sobre un BEC real dirigido a esta empresa. Tres remitentes de
    Gmail frecuentes hacian que ``gmail.com`` entrara como dominio conocido del
    tenant, y eso apagaba dos capas de cinco sobre **cualquier** correo enviado
    desde Gmail -que es de donde viene la mayoria del BEC-: la capa 3 cortaba por
    lo sano ("el dominio conocido no puede parecerse a si mismo") y la capa 2
    degradaba su senal de primer contacto de 0.58 a 0.28.
    """
    from antiphishing.models_db import SenderProfileRow
    from antiphishing.tenancy import SqlTenantKnowledge, TenantScope

    from tests.conftest import ANDINA

    scope = TenantScope(two_tenants, ANDINA)
    for correo in ("una.persona@gmail.com", "otra.persona@gmail.com", "socio@arriba.com.ar"):
        scope.add(
            SenderProfileRow(
                sender_email=correo,
                message_count=40,
                first_seen=datetime(2026, 5, 1, 9, 0),
                last_seen=datetime(2026, 8, 15, 9, 0),
                is_counterpart=True,
            )
        )
    two_tenants.commit()

    dominios = SqlTenantKnowledge(scope).counterpart_domains()
    assert "gmail.com" not in dominios, "un proveedor gratuito no puede ser contraparte"
    # El dominio de una organizacion real si se aprende, que es el punto de la funcion.
    assert "arriba.com.ar" in dominios


def test_el_lexico_reconoce_el_pedido_sensible_conversacional():
    """El BEC no escribe como el phishing formal del corpus.

    Los patrones salieron de SpaPhish, que es phishing transaccional ("valide SU
    cuenta"). Un BEC real dirigido a esta empresa decia "necesito que completes
    el formulario... vas a necesitar los datos de la cuenta y la tarjeta", y no
    disparaba ninguna intencion sensible: sin eso la fusion no aplicaba sus
    refuerzos y el correo quedaba en limpio 15.
    """
    from antiphishing.ml.lexicon import INTENT_BANKING, INTENT_CREDENTIALS, analyze_text

    texto = (
        "Necesito que completes el formulario para validar la cuenta de facturacion nueva. "
        "Vas a necesitar los datos de la cuenta y la tarjeta asociada."
    )
    intenciones = {m.intent for m in analyze_text(texto).intents}
    assert INTENT_CREDENTIALS in intenciones or INTENT_BANKING in intenciones, (
        f"el pedido sensible no se reconocio; se detectaron {sorted(intenciones)}"
    )
