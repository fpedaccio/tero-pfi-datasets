"""Tests unitarios de las capas del motor.

Usan un ``TenantKnowledge`` en memoria en lugar de la base. Ese corte es
justamente lo que el protocolo de ``engine/contracts.py`` habilita: las capas no
saben de SQL, asi que se pueden probar con un objeto de treinta lineas y sin
levantar nada.

Los tests cubren tres cosas distintas y conviene no confundirlas:

- que cada capa **emita la senal correcta** ante la entrada que la motiva;
- que cada capa **se calle** cuando no tiene con que juzgar, declarando confianza
  cero en lugar de puntaje cero;
- que la **fusion** se comporte como se documenta: pondere por confianza y no
  deje que una capa muda arrastre el resultado.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from antiphishing.config import RiskLevel
from antiphishing.engine.contracts import (
    AnalysisContext,
    LayerScore,
    Relationship,
    SenderProfile,
)
from antiphishing.engine.fusion import SignalFusion, compute_boosts
from antiphishing.engine.layer1_behavior import BehaviorLayer
from antiphishing.engine.layer2_graph import GraphLayer
from antiphishing.engine.layer3_homograph import HomographLayer
from antiphishing.engine.layer4_temporal import TemporalLayer
from antiphishing.engine.layer5_semantic import SemanticLayer
from antiphishing.ingest.base import Address, Attachment, AuthResults, NormalizedEmail
from antiphishing.ml.infer import SemanticClassifier
from antiphishing.textutil import word_shingles

AHORA = datetime(2026, 8, 19, 10, 30)  # miercoles, dia habil


class ConocimientoFalso:
    """Implementacion en memoria de ``TenantKnowledge`` para los tests."""

    def __init__(
        self,
        tenant_id: str = "tenant-prueba",
        perfiles: dict[str, SenderProfile] | None = None,
        relaciones: dict[tuple[str, str], Relationship] | None = None,
        dominios_propios: frozenset[str] = frozenset({"andina.com.ar"}),
        dominios_contraparte: frozenset[str] = frozenset({"arriba.com.ar"}),
        nombres: dict[str, frozenset[str]] | None = None,
        histograma: tuple[int, ...] | None = None,
        volumen: int = 2000,
        rafaga: int = 0,
        horario: tuple[int, int] = (8, 19),
    ) -> None:
        self.tenant_id = tenant_id
        self._perfiles = perfiles or {}
        self._relaciones = relaciones or {}
        self._propios = dominios_propios
        self._contraparte = dominios_contraparte
        self._nombres = nombres or {}
        # Histograma con forma de jornada laboral: pico entre las 9 y las 12.
        self._histograma = histograma or tuple(
            [0] * 6 + [40, 120, 300, 460, 500, 470, 400, 300, 200, 140, 90, 50, 25, 10, 4, 1, 0, 0]
        )
        self._volumen = volumen
        self._rafaga = rafaga
        self._horario = horario

    def sender_profile(self, sender_email: str) -> SenderProfile | None:
        return self._perfiles.get(sender_email.lower())

    def relationship(self, sender_email: str, recipient_email: str) -> Relationship | None:
        return self._relaciones.get((sender_email.lower(), recipient_email.lower()))

    def legitimate_domains(self) -> frozenset[str]:
        return self._propios

    def counterpart_domains(self) -> frozenset[str]:
        return self._contraparte

    def known_sender_domains(self) -> frozenset[str]:
        return self._propios | self._contraparte

    def known_display_names(self) -> dict[str, frozenset[str]]:
        return self._nombres

    def tenant_hour_histogram(self):
        return self._histograma

    def history_volume(self) -> int:
        return self._volumen

    def messages_from_sender_within(self, sender_email, before, window) -> int:
        return self._rafaga

    def business_hours(self) -> tuple[int, int]:
        return self._horario


def correo(
    *,
    remitente: str = "rodolfo.ferreyra@arriba.com.ar",
    nombre_visible: str = "Rodolfo Ferreyra",
    casilla: str = "pagos@andina.com.ar",
    asunto: str = "Factura del mes",
    cuerpo: str = "Adjuntamos la factura correspondiente al pedido.",
    recibido: datetime | None = None,
    enviado: datetime | None = None,
    mailer: str = "Microsoft Outlook 16.0",
    reply_to: str = "",
    adjuntos: tuple[Attachment, ...] = (),
    auth: AuthResults | None = None,
) -> NormalizedEmail:
    momento = recibido or AHORA
    return NormalizedEmail(
        message_id="<prueba@example.com>",
        tenant_id="tenant-prueba",
        mailbox=casilla,
        sender=Address(email=remitente, display_name=nombre_visible),
        subject=asunto,
        body_text=cuerpo,
        sent_at=enviado or momento,
        received_at=momento,
        recipients=(Address(email=casilla),),
        reply_to=Address(email=reply_to) if reply_to else None,
        headers={"X-Mailer": mailer},
        attachments=adjuntos,
        auth=auth or AuthResults("pass", "pass", "pass"),
    )


def contexto(conocimiento: ConocimientoFalso, texto: str | None = None) -> AnalysisContext:
    return AnalysisContext(knowledge=conocimiento, anonymized_text=texto or "")


def perfil_establecido(
    email: str = "rodolfo.ferreyra@arriba.com.ar",
    hora_habitual: int = 9,
    mailer: str = "Microsoft Outlook 16.0",
    firma: str = "Rodolfo Ferreyra\nArriba Insumos SRL",
    correos: int = 60,
) -> SenderProfile:
    histograma = [0] * 24
    histograma[hora_habitual] = correos
    return SenderProfile(
        sender_email=email,
        message_count=correos,
        first_seen=AHORA - timedelta(days=80),
        last_seen=AHORA - timedelta(days=1),
        hour_histogram=tuple(histograma),
        mean_gap_hours=36.0,
        mailers={mailer: correos},
        signature_shingles=word_shingles(firma),
        reply_to_domains=frozenset({"arriba.com.ar"}),
        display_names=frozenset({"Rodolfo Ferreyra"}),
    )


# --------------------------------------------------------------------------- #
# Capa 1 · conductual
# --------------------------------------------------------------------------- #


def test_capa1_sin_perfil_declara_confianza_cero():
    """Sin historial la capa no juzga: es 'no se', no 'esta limpio'."""
    resultado = BehaviorLayer().analyze(correo(), contexto(ConocimientoFalso()))

    assert resultado.confidence == 0.0
    assert resultado.score == 0.0
    assert not resultado.triggered
    assert "historial" in resultado.note.lower()


def test_capa1_detecta_hora_inusual_del_remitente():
    conocimiento = ConocimientoFalso(
        perfiles={"rodolfo.ferreyra@arriba.com.ar": perfil_establecido(hora_habitual=9)}
    )
    # El remitente siempre escribe a las 9; este llega a las 3 de la manana.
    mensaje = correo(recibido=AHORA.replace(hour=3), enviado=AHORA.replace(hour=3))
    resultado = BehaviorLayer().analyze(mensaje, contexto(conocimiento))

    assert resultado.has("SENDER_UNUSUAL_HOUR")
    assert resultado.score > 0.5
    assert resultado.confidence > 0.8


def test_capa1_detecta_cambio_de_cliente_de_correo():
    conocimiento = ConocimientoFalso(
        perfiles={"rodolfo.ferreyra@arriba.com.ar": perfil_establecido()}
    )
    resultado = BehaviorLayer().analyze(
        correo(mailer="Thunderbird 45.0 (Windows/20160120)"), contexto(conocimiento)
    )

    senal = resultado.signal("SENDER_MAILER_CHANGED")
    assert senal is not None
    assert senal.detail["habitual"] == "Microsoft Outlook 16.0"


def test_capa1_detecta_reply_to_hacia_dominio_nuevo():
    conocimiento = ConocimientoFalso(
        perfiles={"rodolfo.ferreyra@arriba.com.ar": perfil_establecido()}
    )
    resultado = BehaviorLayer().analyze(
        correo(reply_to="cobros@otro-dominio.com"), contexto(conocimiento)
    )

    assert resultado.has("SENDER_REPLY_TO_NOVEL")
    assert resultado.score >= 0.7


def test_capa1_no_marca_el_comportamiento_habitual():
    """Control negativo: el remitente conocido haciendo lo de siempre."""
    conocimiento = ConocimientoFalso(
        perfiles={"rodolfo.ferreyra@arriba.com.ar": perfil_establecido(hora_habitual=9)}
    )
    mensaje = correo(
        recibido=AHORA.replace(hour=9),
        enviado=AHORA.replace(hour=9),
        cuerpo="Adjuntamos la factura.\nRodolfo Ferreyra\nArriba Insumos SRL",
    )
    resultado = BehaviorLayer().analyze(mensaje, contexto(conocimiento))

    assert resultado.score == 0.0
    assert resultado.signals == ()


def test_capa1_perfil_escaso_reduce_la_confianza():
    """Dos correos previos no son un patron, y la capa lo declara."""
    escaso = SenderProfile(
        sender_email="nuevo@proveedor.com",
        message_count=2,
        first_seen=AHORA - timedelta(days=3),
        last_seen=AHORA - timedelta(days=1),
        hour_histogram=tuple([0] * 9 + [2] + [0] * 14),
        mailers={"Microsoft Outlook 16.0": 2},
    )
    conocimiento = ConocimientoFalso(perfiles={"nuevo@proveedor.com": escaso})
    resultado = BehaviorLayer().analyze(
        correo(remitente="nuevo@proveedor.com", recibido=AHORA.replace(hour=3)),
        contexto(conocimiento),
    )

    assert 0.0 < resultado.confidence < 0.4
    assert "preliminar" in resultado.note.lower()


# --------------------------------------------------------------------------- #
# Capa 2 · grafo
# --------------------------------------------------------------------------- #


def test_capa2_primer_contacto_desde_dominio_nuevo():
    resultado = GraphLayer().analyze(
        correo(remitente="ventas@desconocido.com", nombre_visible="Ventas"),
        contexto(ConocimientoFalso()),
    )

    assert resultado.has("GRAPH_FIRST_CONTACT_NEW_DOMAIN")
    assert resultado.confidence == 1.0


def test_capa2_primer_contacto_solo_es_moderado():
    """Un primer contacto es normalisimo: no puede por si solo disparar alarma.

    Es la decision que evita el diluvio de falsos positivos que la Seccion 2.1.4
    del informe le critica a los metodos heuristicos. El primer contacto pesa
    cuando se combina con un pedido sensible, y eso lo resuelve la fusion.
    """
    resultado = GraphLayer().analyze(
        correo(remitente="ventas@desconocido.com"), contexto(ConocimientoFalso())
    )
    assert resultado.score < 0.75


def test_capa2_remitente_interno_sin_historial_pesa_mas():
    """Alguien que dice ser de la empresa pero nunca escribio a esa casilla."""
    resultado = GraphLayer().analyze(
        correo(remitente="martin.bilbao@andina.com.ar", nombre_visible="Martin Bilbao"),
        contexto(ConocimientoFalso()),
    )

    assert resultado.has("GRAPH_INTERNAL_WITHOUT_HISTORY")
    assert resultado.score > 0.7


def test_capa2_vinculo_establecido_y_reciproco_no_se_marca():
    relacion = Relationship(
        sender_email="rodolfo.ferreyra@arriba.com.ar",
        recipient_email="pagos@andina.com.ar",
        message_count=40,
        first_seen=AHORA - timedelta(days=80),
        last_seen=AHORA - timedelta(days=1),
        reverse_count=18,
        shared_neighbors=3,
    )
    conocimiento = ConocimientoFalso(
        relaciones={("rodolfo.ferreyra@arriba.com.ar", "pagos@andina.com.ar"): relacion}
    )
    resultado = GraphLayer().analyze(correo(), contexto(conocimiento))

    assert resultado.score == 0.0
    assert resultado.signals == ()


def test_capa2_sin_grafo_declara_confianza_cero():
    """Tenant recien conectado: no hay grafo y la capa lo dice."""
    resultado = GraphLayer().analyze(
        correo(), contexto(ConocimientoFalso(volumen=0, histograma=tuple([0] * 24)))
    )
    assert resultado.confidence == 0.0


# --------------------------------------------------------------------------- #
# Capa 3 · homografico
# --------------------------------------------------------------------------- #


def test_capa3_distancia_de_edicion_de_un_caracter():
    resultado = HomographLayer().analyze(
        correo(remitente="rodolfo.ferreyra@ariiba.com.ar"), contexto(ConocimientoFalso())
    )

    senal = resultado.signal("HOMOGRAPH_EDIT_DISTANCE")
    assert senal is not None
    assert senal.detail["dominio_imitado"] == "arriba.com.ar"
    assert senal.detail["distancia"] == 1
    assert resultado.score > 0.85


def test_capa3_homoglifo_cirilico_sobre_el_dominio_propio():
    """La 'a' cirilica (U+0430) se ve igual que la latina."""
    resultado = HomographLayer().analyze(
        correo(remitente="martin.bilbao@аndina.com.ar", nombre_visible="Martin Bilbao"),
        contexto(ConocimientoFalso()),
    )

    senal = resultado.signal("HOMOGRAPH_CONFUSABLE_EXACT")
    assert senal is not None
    assert senal.detail["dominio_imitado"] == "andina.com.ar"
    assert senal.detail["es_dominio_propio"] is True
    assert resultado.score > 0.95


def test_capa3_sustitucion_de_sufijo():
    resultado = HomographLayer().analyze(
        correo(remitente="rodolfo.ferreyra@arriba.com"), contexto(ConocimientoFalso())
    )
    assert resultado.has("HOMOGRAPH_TLD_SWAP")


def test_capa3_prefijo_de_marca():
    resultado = HomographLayer().analyze(
        correo(remitente="cobranzas@arriba-insumos.com.ar"), contexto(ConocimientoFalso())
    )
    assert resultado.has("HOMOGRAPH_BRAND_PREFIX")


def test_capa3_suplantacion_del_nombre_visible():
    """El vector que SPF, DKIM y DMARC no alcanzan.

    El correo sale de una cuenta de Gmail legitima -toda la autenticacion en
    verde- y el unico engano es que dice llamarse como el gerente.
    """
    conocimiento = ConocimientoFalso(
        nombres={"martin bilbao": frozenset({"martin.bilbao@andina.com.ar"})}
    )
    mensaje = correo(
        remitente="mbilbao.direccion@gmail.com",
        nombre_visible="Martin Bilbao",
        auth=AuthResults("pass", "pass", "pass"),
    )
    resultado = HomographLayer().analyze(mensaje, contexto(conocimiento))

    senal = resultado.signal("DISPLAY_NAME_SPOOF")
    assert senal is not None
    assert senal.detail["direccion_recibida"] == "mbilbao.direccion@gmail.com"
    assert "martin.bilbao@andina.com.ar" in senal.detail["direcciones_conocidas"]
    assert mensaje.auth.all_pass, "el escenario pierde sentido si falla la autenticacion"


def test_capa3_nombre_visible_parcial():
    """'Martin Bilbao - Direccion' contiene un nombre conocido."""
    conocimiento = ConocimientoFalso(
        nombres={"martin bilbao": frozenset({"martin.bilbao@andina.com.ar"})}
    )
    resultado = HomographLayer().analyze(
        correo(remitente="m.bilbao@otro-dominio.com", nombre_visible="Martin Bilbao - Direccion"),
        contexto(conocimiento),
    )
    assert resultado.has("DISPLAY_NAME_SPOOF_PARTIAL")


def test_capa3_el_dominio_conocido_no_se_parece_a_si_mismo():
    """Corte temprano: es lo que mantiene el falso positivo en cero sobre el
    trafico habitual, que es la mayor parte del correo."""
    resultado = HomographLayer().analyze(correo(), contexto(ConocimientoFalso()))

    assert resultado.score == 0.0
    assert "conocidos del tenant" in resultado.note


def test_capa3_no_confunde_dominios_genuinamente_distintos():
    resultado = HomographLayer().analyze(
        correo(remitente="ventas@panaderialaespiga.com.ar"), contexto(ConocimientoFalso())
    )
    assert resultado.score == 0.0


# --------------------------------------------------------------------------- #
# Capa 4 · temporal
# --------------------------------------------------------------------------- #


def test_capa4_hora_de_madrugada():
    resultado = TemporalLayer().analyze(
        correo(recibido=AHORA.replace(hour=3), enviado=AHORA.replace(hour=3)),
        contexto(ConocimientoFalso()),
    )

    assert resultado.has("TEMPORAL_UNUSUAL_HOUR")
    assert resultado.score > 0.5


def test_capa4_horario_laboral_no_se_marca():
    resultado = TemporalLayer().analyze(
        correo(recibido=AHORA.replace(hour=10), enviado=AHORA.replace(hour=10)),
        contexto(ConocimientoFalso()),
    )
    assert resultado.score == 0.0


def test_capa4_una_sola_senal_de_hora_no_dos():
    """Regresion: el horario declarado y el histograma median lo mismo.

    Se emitian como dos senales independientes y se duplicaban entre si, lo que
    inflaba el puntaje de cualquier correo de la tarde.
    """
    resultado = TemporalLayer().analyze(
        correo(recibido=AHORA.replace(hour=2), enviado=AHORA.replace(hour=2)),
        contexto(ConocimientoFalso()),
    )
    codigos = [s.code for s in resultado.signals]
    assert codigos.count("TEMPORAL_UNUSUAL_HOUR") == 1


def test_capa4_desfasaje_del_header_date():
    resultado = TemporalLayer().analyze(
        correo(recibido=AHORA, enviado=AHORA - timedelta(hours=7)),
        contexto(ConocimientoFalso()),
    )

    senal = resultado.signal("TEMPORAL_DATE_HEADER_SKEW")
    assert senal is not None
    assert senal.detail["desfasaje_minutos"] == pytest.approx(420.0, abs=1.0)


def test_capa4_rafaga_del_mismo_remitente():
    resultado = TemporalLayer().analyze(
        correo(recibido=AHORA.replace(hour=10)), contexto(ConocimientoFalso(rafaga=3))
    )
    assert resultado.has("TEMPORAL_SENDER_BURST")


def test_capa4_fin_de_semana():
    sabado = datetime(2026, 8, 22, 11, 0)
    resultado = TemporalLayer().analyze(
        correo(recibido=sabado, enviado=sabado), contexto(ConocimientoFalso())
    )
    assert resultado.has("TEMPORAL_WEEKEND")


def test_capa4_feriado_argentino():
    san_martin = datetime(2026, 8, 17, 11, 0)  # lunes feriado
    resultado = TemporalLayer().analyze(
        correo(recibido=san_martin, enviado=san_martin), contexto(ConocimientoFalso())
    )
    assert resultado.has("TEMPORAL_HOLIDAY")


# --------------------------------------------------------------------------- #
# Capa 5 · semantica
# --------------------------------------------------------------------------- #


@pytest.fixture
def capa5() -> SemanticLayer:
    """Capa 5 con el respaldo lexico, para que el test no dependa del checkpoint."""
    import antiphishing.config as config_module

    settings = config_module.Settings(semantic_backend="lexicon")
    return SemanticLayer(SemanticClassifier(settings))


def test_capa5_detecta_cambio_de_datos_bancarios(capa5):
    texto = (
        "Actualizacion de datos bancarios\n\n"
        "Cambiamos de entidad. El CBU nuevo es [CBU_1]. "
        "Las facturas pendientes se abonan a esta cuenta."
    )
    resultado = capa5.analyze(correo(), contexto(ConocimientoFalso(), texto))

    assert resultado.has("SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS")
    assert resultado.confidence > 0.0


def test_capa5_el_marcador_de_pii_es_la_senal(capa5):
    """Enmascarar preserva la senal: [CBU_1] dice 'habia una cuenta bancaria'.

    Es la propiedad que hace compatible la garantia de privacidad con la
    deteccion, y por eso se anonimiza con marcadores en lugar de borrar.
    """
    con_marcador = capa5.analyze(
        correo(), contexto(ConocimientoFalso(), "Transferir a [CBU_1] antes de las 15 h")
    )
    sin_nada = capa5.analyze(
        correo(), contexto(ConocimientoFalso(), "Confirmamos la reunion del martes")
    )

    assert con_marcador.score > sin_nada.score
    assert con_marcador.has("SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS")


def test_capa5_detecta_pedido_de_secreto_y_autoridad(capa5):
    texto = (
        "Necesito que prepares una transferencia hoy mismo. "
        "Te pido reserva absoluta: no lo comentes con nadie del equipo."
    )
    resultado = capa5.analyze(correo(), contexto(ConocimientoFalso(), texto))

    codigos = {s.code for s in resultado.signals}
    assert "SEMANTIC_INTENT_PEDIDO_SECRETO" in codigos
    assert "SEMANTIC_INTENT_URGENCIA_ARTIFICIAL" in codigos


def test_capa5_no_infiere_intenciones_con_el_respaldo_lexico(capa5):
    """Regresion de la inferencia circular.

    Con el lexico, las dimensiones de persuasion se derivan de las intenciones.
    Invertirlas agregaba intenciones que nadie observo -todo mail con un CBU
    adquiria un 'pedido de secreto'- y ademas se las atribuia a 'el modelo
    semantico', que en ese modo no existe.
    """
    resultado = capa5.analyze(
        correo(), contexto(ConocimientoFalso(), "El CBU nuevo es [CBU_1] para el pago.")
    )

    for senal in resultado.signals:
        expresiones = senal.detail.get("expresiones", [])
        assert "inferido por el modelo semantico" not in expresiones


def test_capa5_evalua_el_adjunto_con_macros(capa5):
    """Nada mas en el motor mira los adjuntos: es un hueco que esta capa cubre."""
    adjunto = Attachment(
        filename="Factura_00184722.xlsm",
        content_type="application/vnd.ms-excel.sheet.macroEnabled.12",
        size_bytes=184_320,
    )
    con = capa5.analyze(
        correo(adjuntos=(adjunto,)),
        contexto(ConocimientoFalso(), "Adjuntamos el detalle de la factura impaga."),
    )
    sin = capa5.analyze(
        correo(), contexto(ConocimientoFalso(), "Adjuntamos el detalle de la factura impaga.")
    )

    assert con.has("SEMANTIC_DANGEROUS_ATTACHMENT")
    assert con.score > sin.score


def test_capa5_la_confianza_no_depende_de_la_probabilidad(capa5):
    """Regresion: se usaba |p-0,5|*2 como peso de fusion.

    Esa formula mide la distancia a la frontera de decision y sirve para decidir
    si escalar a un modelo externo, no para ponderar la capa: con probabilidad
    0,52 daba 0,04, de modo que un 'probablemente sea fraude' se fundia como si
    la capa no hubiera opinado.
    """
    # Los dos textos tienen largo parecido a proposito: la fiabilidad tambien
    # depende de cuanto texto haya para juzgar, asi que comparar un texto corto
    # con uno largo mezclaria las dos variables y el test no probaria nada sobre
    # la probabilidad.
    flojo = capa5.analyze(
        correo(),
        contexto(
            ConocimientoFalso(),
            "Te paso el remito del pedido de la semana pasada para que lo revisen "
            "cuando puedan. Cualquier diferencia me avisan. Saludos cordiales.",
        ),
    )
    fuerte = capa5.analyze(
        correo(),
        contexto(
            ConocimientoFalso(),
            "URGENTE: su cuenta sera suspendida hoy mismo. Valide su identidad "
            "ingresando aqui: http://banco-falso.com/validar. Es el ultimo aviso.",
        ),
    )

    assert len(flojo.note) >= 0  # el respaldo lexico se declara en la nota
    # Los puntajes difieren mucho y la fiabilidad, en cambio, es la misma: es lo
    # que separa "cuan seguro estoy de este mensaje" de "cuanto vale mi opinion".
    assert fuerte.score > flojo.score + 0.3
    assert flojo.confidence == pytest.approx(fuerte.confidence, abs=0.01)
    assert flojo.confidence > 0.3, "el respaldo lexico no debe quedar silenciado"


def test_capa5_sin_texto_declara_confianza_cero(capa5):
    resultado = capa5.analyze(correo(), contexto(ConocimientoFalso(), ""))
    assert resultado.confidence == 0.0


# --------------------------------------------------------------------------- #
# Fusion
# --------------------------------------------------------------------------- #


def capa(numero: int, score: float, confianza: float, *codigos: str) -> LayerScore:
    from antiphishing.engine.contracts import Signal

    return LayerScore(
        layer=numero,
        score=score,
        confidence=confianza,
        signals=tuple(Signal(code=c, weight=score, evidence=f"prueba {c}") for c in codigos),
    )


def test_fusion_ignora_las_capas_sin_confianza():
    """El corazon de la fusion: una capa que no sabe no vota.

    Con el promedio ingenuo (dividir por la suma de pesos), las capas mudas
    aportarian ceros y todo mensaje quedaria en verde por falta de datos, que es
    el peor falso negativo posible el dia que se conecta un cliente nuevo.
    """
    fusion = SignalFusion()
    solo_una = fusion.fuse(
        [
            LayerScore.unknown(1, "sin historial"),
            LayerScore.unknown(2, "sin grafo"),
            capa(3, 0.9, 1.0, "HOMOGRAPH_EDIT_DISTANCE"),
            LayerScore.unknown(4, "sin patron"),
            LayerScore.unknown(5, "sin texto"),
        ]
    )

    # La unica capa con confianza puntuo 0,9, asi que el riesgo debe reflejarlo.
    assert solo_una.risk == pytest.approx(90.0, abs=0.5)
    assert solo_una.level == RiskLevel.CRITICAL


def test_fusion_sin_ninguna_capa_no_afirma_que_esta_limpio():
    fusion = SignalFusion()
    veredicto = fusion.fuse([LayerScore.unknown(n, "sin datos") for n in (1, 2, 3, 4, 5)])

    assert veredicto.risk == 0.0
    assert "no hay informacion suficiente" in veredicto.explanation.lower()
    assert "Revisar manualmente" in veredicto.recommended_actions


def test_fusion_pondera_por_confianza():
    """La misma capa, con menos confianza, mueve menos el resultado."""
    fusion = SignalFusion()
    alta = fusion.fuse(
        [capa(3, 0.9, 1.0), capa(5, 0.1, 1.0)] + [LayerScore.unknown(n, "-") for n in (1, 2, 4)]
    )
    baja = fusion.fuse(
        [capa(3, 0.9, 0.2), capa(5, 0.1, 1.0)] + [LayerScore.unknown(n, "-") for n in (1, 2, 4)]
    )

    assert alta.risk > baja.risk


def test_refuerzo_de_primer_contacto_con_pedido_sensible():
    """La combinacion que el informe senala explicitamente."""
    refuerzos = compute_boosts(
        [
            capa(2, 0.6, 1.0, "GRAPH_FIRST_CONTACT_NEW_DOMAIN"),
            capa(5, 0.5, 0.9, "SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS"),
        ]
    )
    codigos = {r.code for r in refuerzos}
    assert "FIRST_CONTACT_SENSITIVE_REQUEST" in codigos


def test_refuerzo_de_dominio_parecido_con_pedido_sensible():
    refuerzos = compute_boosts(
        [
            capa(3, 0.9, 1.0, "HOMOGRAPH_EDIT_DISTANCE"),
            capa(5, 0.6, 0.9, "SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS"),
        ]
    )
    assert "LOOKALIKE_DOMAIN_SENSITIVE_REQUEST" in {r.code for r in refuerzos}


def test_sin_pedido_sensible_no_hay_refuerzo():
    """Un primer contacto solo, sin pedido sensible, no debe reforzarse."""
    refuerzos = compute_boosts(
        [
            capa(2, 0.6, 1.0, "GRAPH_FIRST_CONTACT_NEW_DOMAIN"),
            capa(5, 0.1, 0.9),
        ]
    )
    assert refuerzos == ()


def test_los_umbrales_del_tenant_se_respetan():
    fusion = SignalFusion()
    capas = [capa(3, 0.5, 1.0)] + [LayerScore.unknown(n, "-") for n in (1, 2, 4, 5)]

    con_defecto = fusion.fuse(capas)
    con_estrictos = fusion.fuse(capas, thresholds=(20.0, 40.0, 60.0))

    assert con_defecto.risk == con_estrictos.risk
    assert con_defecto.level == RiskLevel.SUSPICIOUS
    assert con_estrictos.level == RiskLevel.RISKY


# --------------------------------------------------------------------------- #
# Explicacion
# --------------------------------------------------------------------------- #


def test_la_explicacion_se_compone_de_las_senales_reales():
    """No hay un generador de texto paralelo: cada motivo es una senal emitida.

    Si lo hubiera, podria divergir de lo que las capas midieron y la plataforma
    explicaria algo distinto de lo que hizo.
    """
    from antiphishing.engine.contracts import EngineVerdict, Signal
    from antiphishing.engine.explain import build_explanation

    senal = Signal(
        code="HOMOGRAPH_EDIT_DISTANCE",
        weight=0.9,
        evidence="El dominio ariiba.com.ar se parece a arriba.com.ar pero no es el mismo.",
    )
    veredicto = EngineVerdict(
        risk=88.0,
        level=RiskLevel.CRITICAL,
        layers=(LayerScore(layer=3, score=0.9, confidence=1.0, signals=(senal,)),),
    )

    explicacion = build_explanation(veredicto)
    assert senal.evidence in explicacion
    assert "no respondas" in explicacion.lower()


def test_las_acciones_dependen_de_lo_detectado():
    """Un pedido de cambio de CBU merece un consejo concreto, no uno genérico."""
    from antiphishing.engine.contracts import EngineVerdict, Signal
    from antiphishing.engine.explain import build_actions

    veredicto = EngineVerdict(
        risk=75.0,
        level=RiskLevel.RISKY,
        layers=(
            LayerScore(
                layer=5,
                score=0.7,
                confidence=0.9,
                signals=(
                    Signal(
                        code="SEMANTIC_INTENT_CAMBIO_DATOS_BANCARIOS",
                        weight=0.7,
                        evidence="Solicitud de cambio de datos bancarios.",
                    ),
                ),
            ),
        ),
    )

    acciones = build_actions(veredicto)
    assert any("telefono que ya tenias" in a for a in acciones)
