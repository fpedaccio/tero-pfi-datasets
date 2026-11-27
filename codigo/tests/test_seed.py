"""Tests del buzon sintetico.

Verifican las propiedades de las que dependen tanto la demo como la evaluacion:
que el buzon sea reproducible, que los identificadores de los escenarios sean
validos de verdad, y que los perfiles no se construyan con los mismos correos
que despues se evaluan.
"""

from __future__ import annotations

import re
from datetime import datetime

from antiphishing.preprocess.pii import PIIAnonymizer, is_valid_cbu, is_valid_cuit
from antiphishing.seed.attacks import (
    ANDINA_SCENARIOS,
    LEGITIMATE,
    PHISHING,
    RIVAS_SCENARIOS,
)
from antiphishing.seed.generator import SyntheticMailboxGenerator
from antiphishing.seed.specs import ANDINA, RIVAS

REFERENCE = datetime(2026, 8, 17, 10, 0, 0)

CBU_RUN_RE = re.compile(r"\b\d{22}\b")
CUIT_SHAPE_RE = re.compile(r"\b\d{2}-\d{8}-\d\b")


# --------------------------------------------------------------------------- #
# Reproducibilidad
# --------------------------------------------------------------------------- #


def test_el_buzon_es_deterministico():
    """Misma semilla, mismo buzon: es lo que hace comparables dos corridas del eval."""
    first = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()
    second = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()

    assert len(first) == len(second)
    assert [e.message_id for e in first] == [e.message_id for e in second]
    assert [e.sent_at for e in first] == [e.sent_at for e in second]


def test_semillas_distintas_dan_buzones_distintos():
    first = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()
    second = SyntheticMailboxGenerator(ANDINA, REFERENCE, 7).history()
    assert [e.sent_at for e in first] != [e.sent_at for e in second]


def test_los_tenants_son_independientes_entre_si():
    """La semilla se combina con el id del tenant: uno no altera al otro."""
    andina = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()
    rivas = SyntheticMailboxGenerator(RIVAS, REFERENCE, 42).history()

    assert {e.tenant_id for e in andina} == {ANDINA.id}
    assert {e.tenant_id for e in rivas} == {RIVAS.id}
    # Ningun message_id compartido.
    assert not ({e.message_id for e in andina} & {e.message_id for e in rivas})


# --------------------------------------------------------------------------- #
# Validez de los identificadores de los escenarios
# --------------------------------------------------------------------------- #


def test_todo_cbu_de_los_escenarios_es_valido():
    """Regresion: hubo CBU escritos a mano con digito verificador incorrecto.

    Un CBU invalido no lo detecta el anonimizador, asi que el escenario pasaba
    a medir algo distinto de lo que declaraba medir sin que nada fallara.
    """
    for scenario in ANDINA_SCENARIOS + RIVAS_SCENARIOS:
        for run in CBU_RUN_RE.findall(scenario.body):
            assert is_valid_cbu(run), (
                f"{scenario.key}: el CBU {run} tiene digito verificador invalido"
            )


def test_todo_cuit_de_los_escenarios_es_valido():
    for scenario in ANDINA_SCENARIOS + RIVAS_SCENARIOS:
        for shape in CUIT_SHAPE_RE.findall(scenario.body):
            digits = shape.replace("-", "")
            assert is_valid_cuit(digits), (
                f"{scenario.key}: el CUIT {shape} tiene digito verificador invalido"
            )


def test_los_escenarios_con_datos_bancarios_los_exponen_al_detector():
    """Si el escenario habla de un CBU, el anonimizador tiene que verlo.

    Es la senal con la que la capa semantica reconoce un pedido de cambio de
    datos bancarios: si no se detecta, el escenario no prueba nada.
    """
    anonymizer = PIIAnonymizer()
    con_cbu = [s for s in ANDINA_SCENARIOS if CBU_RUN_RE.search(s.body)]
    assert con_cbu, "se esperaba al menos un escenario con CBU"

    for scenario in con_cbu:
        result = anonymizer.anonymize(scenario.body)
        assert result.counts.get("CBU", 0) >= 1, f"{scenario.key}: CBU no detectado"


# --------------------------------------------------------------------------- #
# Estructura del conjunto de escenarios
# --------------------------------------------------------------------------- #


def test_hay_ataques_y_controles_negativos():
    """Sin controles negativos no se puede medir el falso positivo."""
    labels = [s.label for s in ANDINA_SCENARIOS]
    assert labels.count(PHISHING) >= 14
    assert labels.count(LEGITIMATE) >= 4


def test_los_ataques_declaran_las_capas_que_deben_activarse():
    for scenario in ANDINA_SCENARIOS + RIVAS_SCENARIOS:
        if scenario.label == PHISHING:
            assert scenario.expected_layers, (
                f"{scenario.key}: un ataque sin expected_layers no se puede auditar"
            )
            assert all(1 <= n <= 5 for n in scenario.expected_layers)
        else:
            assert scenario.expected_layers == ()


def test_las_claves_de_escenario_son_unicas():
    keys = [s.key for s in ANDINA_SCENARIOS + RIVAS_SCENARIOS]
    assert len(keys) == len(set(keys))


def test_los_escenarios_apuntan_a_casillas_existentes():
    for spec, scenarios in ((ANDINA, ANDINA_SCENARIOS), (RIVAS, RIVAS_SCENARIOS)):
        casillas = {p.email for p in spec.people}
        for scenario in scenarios:
            assert scenario.mailbox in casillas, (
                f"{scenario.key}: apunta a {scenario.mailbox}, que no es del tenant"
            )


def test_hay_ataques_que_aprueban_spf_dkim_y_dmarc():
    """Evidencia del limite de la autenticacion estandar frente al BEC.

    Es el argumento de la Seccion 2.1.3 hecho dato: si todos los ataques
    fallaran la autenticacion, DMARC solo alcanzaria y la plataforma no tendria
    razon de existir.
    """
    autenticados = [s for s in ANDINA_SCENARIOS if s.label == PHISHING and s.auth.all_pass]
    assert len(autenticados) >= 3, (
        "se necesitan ataques que pasen SPF/DKIM/DMARC para justificar el motor"
    )


# --------------------------------------------------------------------------- #
# Separacion entre historial y bandeja
# --------------------------------------------------------------------------- #


def test_el_historial_no_se_solapa_con_la_bandeja():
    """Ningun correo del historial es posterior al mas viejo de la bandeja.

    Es la propiedad que importa, y se afirma directamente en lugar de comprobar
    una ventana de horas: la bandeja se ubica en dias habiles, asi que su
    extension en horas depende de en que dia de la semana se corra el seed.

    Si hubiera solapamiento, un correo podria contribuir al perfil contra el cual
    se lo evalua y las metricas del informe saldrian optimistas.
    """
    generator = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42)

    historial = generator.history()
    bandeja = generator.recent_inbox(22)

    assert max(e.sent_at for e in historial) < min(e.sent_at for e in bandeja)


def test_la_bandeja_cae_en_dias_habiles():
    """Los correos legitimos visibles no deben caer en fin de semana ni feriado.

    Existen para verificar que el motor los deja pasar: si cayeran un domingo, la
    capa 4 se activaria y el control negativo dejaria de medir lo que pretende.
    """
    from antiphishing.calendar_ar import is_business_day

    for email in SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).recent_inbox(22):
        assert is_business_day(email.sent_at.date()), f"{email.sent_at} no es dia habil"


def test_la_bandeja_respeta_el_habito_horario_de_cada_remitente():
    """Cada correo cae en la hora habitual de SU remitente, no en una franja fija.

    No se exige que este dentro del horario laboral declarado por el tenant, y esa
    distincion es el punto del test. El organismo fiscal notifica a las 6:30, antes
    de que abra la empresa: forzarlo al horario de oficina hacia que la capa 1
    detectara -con razon- que ese remitente nunca escribe a esa hora, y el correo
    legitimo quedaba marcado. El defecto estaba en los datos, no en la capa.

    Lo que si se exige es coherencia con el habito propio del remitente, que es
    contra lo que la capa 1 compara.
    """
    generator = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42)

    habito: dict[str, tuple[float, float]] = {
        p.email: (p.hour_mu, p.hour_sigma) for p in ANDINA.people
    }
    for counterpart in generator.counterparts:
        habito[counterpart.email] = (counterpart.hour_mu, counterpart.hour_sigma)

    for email in generator.recent_inbox(22):
        mu, sigma = habito[email.sender.email]
        hora = email.sent_at.hour + email.sent_at.minute / 60.0
        # El muestreo es bimodal (manana y tarde), asi que la hora valida esta
        # alrededor de mu o de mu+5, con margen de tres desvios.
        margen = 3 * max(sigma, 0.6)
        cerca_manana = abs(hora - mu) <= margen
        cerca_tarde = abs(hora - (mu + 5.0)) <= margen
        # El muestreo recorta a [6, 22), asi que un mu extremo puede quedar pegado
        # al borde sin estar "cerca" en sentido estricto.
        en_borde = hora <= 6.05 or hora >= 21.9
        assert cerca_manana or cerca_tarde or en_borde, (
            f"{email.sender.email} envio a las {hora:.1f} pero su habito es "
            f"{mu:.1f} (o {mu + 5:.1f} a la tarde) con sigma {sigma:.1f}"
        )


def test_la_bandeja_nunca_cae_de_noche():
    """Ningun correo legitimo de la bandeja llega en horario nocturno."""
    for spec in (ANDINA, RIVAS):
        for email in SyntheticMailboxGenerator(spec, REFERENCE, 42).recent_inbox(22):
            assert 6 <= email.sent_at.hour < 22, f"{email.sent_at} es horario nocturno"


def test_los_escenarios_caen_donde_su_diseno_lo_pide():
    """Los ataques que prueban la capa 4 caen fuera de hora; el resto, dentro."""
    from antiphishing.calendar_ar import is_business_day

    opens, closes = ANDINA.business_hours
    por_clave = {s.key: s for s in ANDINA_SCENARIOS}

    for clave in ("cuenta_comprometida", "proveedor_fuera_de_horario"):
        email = por_clave[clave].to_email(ANDINA, REFERENCE)
        assert is_business_day(email.received_at.date())
        assert not (opens <= email.received_at.hour < closes), (
            f"{clave} deberia caer fuera del horario laboral para probar la capa 4"
        )

    # Los controles negativos caen en dia habil y, salvo excepcion documentada,
    # en horario laboral.
    #
    # 'legitimo_arca_real' es la excepcion a proposito: el organismo notifica a
    # las 6:30, antes de que abra la empresa. Sirve para verificar que el
    # histograma aprendido pesa mas que el horario declarado -el tenant recibe
    # correo a esa hora todos los dias- y que por lo tanto la capa 4 no lo marca.
    # Si esta excepcion se quitara, se perderia el unico caso que prueba esa
    # precedencia.
    fuera_de_hora_a_proposito = {"legitimo_arca_real"}

    for scenario in ANDINA_SCENARIOS:
        if scenario.label != LEGITIMATE:
            continue
        email = scenario.to_email(ANDINA, REFERENCE)
        assert is_business_day(email.received_at.date()), f"{scenario.key} cae en dia no laborable"
        if scenario.key in fuera_de_hora_a_proposito:
            continue
        assert opens <= email.received_at.hour < closes, (
            f"{scenario.key} cae fuera del horario laboral"
        )


def test_la_bandeja_reciente_es_toda_legitima():
    """Los correos de la bandeja no llevan ground truth de ataque.

    Los unicos con etiqueta son los escenarios; el resto es trafico normal.
    """
    generator = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42)
    assert all(e.ground_truth is None for e in generator.recent_inbox(22))


def test_el_hilo_ancla_del_ataque_en_hilo_existe_en_el_historial():
    """El ataque 'cambio_cbu_en_hilo' responde a un correo que realmente existio."""
    from antiphishing.seed.generator import ANCHOR_MESSAGE_ID, ANCHOR_THREAD_ID

    historial = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()
    ancla = next((e for e in historial if e.message_id == ANCHOR_MESSAGE_ID), None)

    assert ancla is not None, "falta el correo ancla del hilo de facturacion"
    assert ancla.thread_id == ANCHOR_THREAD_ID

    ataque = next(s for s in ANDINA_SCENARIOS if s.key == "cambio_cbu_en_hilo")
    assert ataque.in_reply_to == ANCHOR_MESSAGE_ID
    assert ataque.thread_id == ANCHOR_THREAD_ID


def test_el_historial_le_da_perfil_al_proveedor_principal():
    """Las capas 1, 2 y 4 necesitan volumen por remitente, no solo correos."""
    historial = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()
    del_proveedor = [e for e in historial if e.sender.email == "rodolfo.ferreyra@arriba.com.ar"]
    assert len(del_proveedor) >= 20, "el proveedor principal necesita historial suficiente"


def test_hay_trafico_saliente_para_que_el_grafo_tenga_reciprocidad():
    """Sin salientes, ninguna relacion seria reciproca y la capa 2 perderia una senal."""
    historial = SyntheticMailboxGenerator(ANDINA, REFERENCE, 42).history()
    salientes = [e for e in historial if e.sender.domain == "andina.com.ar"]
    assert len(salientes) > 200
