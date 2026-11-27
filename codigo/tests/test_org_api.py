"""Tests de la API de organizacion: alta de empresa, casillas, cuentas y contexto.

Cubren el recorrido que hace una PyME que se da de alta hoy, que hasta esta
entrega solo era posible editando ``seed/specs.py`` y volviendo a sembrar. Los
casos elegidos no son "el endpoint responde 200": son las tres cosas que si
fallan dejan la plataforma prometiendo mas de lo que da.

1. Que el aislamiento siga valiendo para las entidades nuevas. Una tabla de
   cuentas de usuario que se pueda leer entre clientes es peor que no tenerla.
2. Que el checklist del alta refleje el estado real de los datos y no una
   bandera. Un alta que dice "listo" sobre algo que no esta hecho es la forma
   mas eficiente de que un cliente crea que esta protegido y no lo este.
3. Que declarar una contraparte efectivamente configure el motor, que es la
   justificacion de que ese paso exista.
"""

from __future__ import annotations

import pytest
from antiphishing.main import app
from antiphishing.models_db import Counterparty, Mailbox, Tenant, User
from antiphishing.tenancy import SqlTenantKnowledge, TenantScope

from tests.conftest import ANDINA, RIVAS, headers_de

TestClient = pytest.importorskip("fastapi.testclient").TestClient


@pytest.fixture
def cliente(con_sesiones, monkeypatch):
    """Cliente HTTP contra la base temporal, con sesiones de propietario vivas."""
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield con_sesiones

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _headers(tenant_id: str) -> dict[str, str]:
    """Sesion del propietario de test del tenant (ver conftest.con_sesiones)."""
    return headers_de(tenant_id)


# --------------------------------------------------------------------------- #
# Alta de empresa
# --------------------------------------------------------------------------- #


def _alta(nombre: str, dominios: list[str], **extras) -> dict:
    """Payload minimo valido del alta: responsable con correo y contrasena."""
    return {
        "name": nombre,
        "domains": dominios,
        "contact_name": "Ana Diaz",
        "contact_email": "ana.diaz@ejemplo.com.ar",
        "password": "una-clave-larga",
        **extras,
    }


def test_alta_de_empresa_crea_perfil_propietario_y_umbrales(cliente, two_tenants):
    respuesta = cliente.post(
        "/api/tenants",
        json={
            "name": "Metalurgica Sur SRL",
            "domains": ["  HTTPS://Metalurgicasur.com.ar/  "],
            "business_hours_start": 9,
            "business_hours_end": 18,
            "contact_name": "Ana Diaz",
            "contact_email": "Ana.Diaz@Metalurgicasur.com.ar",
            "password": "una-clave-larga",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    cuerpo = respuesta.json()
    perfil = cuerpo["perfil"]

    # El dominio se normaliza: lo que la capa 3 usa como referencia no puede
    # depender de si alguien pego la URL con protocolo y barra final.
    assert perfil["domains"] == ["metalurgicasur.com.ar"]
    assert perfil["id"] == "tenant-metalurgica-sur-srl"
    assert perfil["business_hours"] == [9, 18]

    # Los umbrales quedan escritos, no heredados del proceso: si quedaran nulos,
    # mover AP_THRESHOLD_* correria la escala de un cliente que nunca la toco.
    assert perfil["thresholds"]["suspicious"] == 35.0

    scope = TenantScope(two_tenants, perfil["id"])
    propietarios = scope.all(scope.select(User).where(User.role == "propietario"))
    assert [row.email for row in propietarios] == ["ana.diaz@metalurgicasur.com.ar"]

    # El alta deja al propietario logueado: sin eso, los pasos siguientes del
    # onboarding -que exigen sesion- serian inalcanzables.
    assert cuerpo["token"].startswith("tero_")
    quien_soy = cliente.get(
        "/api/auth/session", headers={"Authorization": f"Bearer {cuerpo['token']}"}
    )
    assert quien_soy.status_code == 200
    assert quien_soy.json()["tenant"]["id"] == perfil["id"]


def test_alta_sin_dominio_valido_se_rechaza_con_motivo(cliente):
    respuesta = cliente.post("/api/tenants", json=_alta("Sin Dominio SA", ["no-es-un-dominio"]))
    assert respuesta.status_code == 422
    assert "dominio propio" in respuesta.json()["detail"]


def test_nombres_repetidos_no_colisionan_de_identificador(cliente, two_tenants):
    primero = cliente.post(
        "/api/tenants", json=_alta("Repetida SA", ["repetida-uno.com.ar"])
    ).json()["perfil"]
    segundo = cliente.post(
        "/api/tenants", json=_alta("Repetida SA", ["repetida-dos.com.ar"])
    ).json()["perfil"]
    assert primero["id"] != segundo["id"]
    assert two_tenants.get(Tenant, segundo["id"]) is not None


def test_horario_invertido_se_rechaza(cliente):
    respuesta = cliente.post(
        "/api/tenants",
        json=_alta(
            "Horario Roto SA",
            ["horario.com.ar"],
            business_hours_start=20,
            business_hours_end=8,
        ),
    )
    assert respuesta.status_code == 422


# --------------------------------------------------------------------------- #
# Casillas
# --------------------------------------------------------------------------- #


def test_alta_y_baja_de_casilla(cliente, two_tenants):
    alta = cliente.post(
        "/api/mailboxes",
        headers=_headers(ANDINA),
        json={
            "email": "  Compras@Andina.com.ar ",
            "display_name": "Compras",
            "role": "compras",
            "is_high_value": True,
        },
    )
    assert alta.status_code == 201, alta.text
    creada = alta.json()
    assert creada["email"] == "compras@andina.com.ar"
    assert creada["is_high_value"] is True
    assert creada["domain_outside_tenant"] is False

    duplicada = cliente.post(
        "/api/mailboxes",
        headers=_headers(ANDINA),
        json={"email": "compras@andina.com.ar"},
    )
    assert duplicada.status_code == 409

    baja = cliente.delete(f"/api/mailboxes/{creada['id']}", headers=_headers(ANDINA))
    assert baja.status_code == 200

    scope = TenantScope(two_tenants, ANDINA)
    assert (
        scope.first(scope.select(Mailbox).where(Mailbox.email == "compras@andina.com.ar")) is None
    )


def test_casilla_de_dominio_ajeno_se_acepta_pero_se_avisa(cliente):
    """No se rechaza -una PyME puede vigilar una casilla de otro dominio- pero
    casi siempre es un error de tipeo, y un dominio propio mal cargado degrada
    justo la capa que compara contra los dominios propios."""
    respuesta = cliente.post(
        "/api/mailboxes",
        headers=_headers(ANDINA),
        json={"email": "ventas@gmail.com"},
    )
    assert respuesta.status_code == 201
    assert respuesta.json()["domain_outside_tenant"] is True


def test_una_casilla_no_se_puede_tocar_desde_otro_cliente(cliente, two_tenants):
    """El caso que importa: conocer el id de una fila ajena no alcanza."""
    scope = TenantScope(two_tenants, RIVAS)
    ajena = scope.all(scope.select(Mailbox))[0]

    assert cliente.delete(f"/api/mailboxes/{ajena.id}", headers=_headers(ANDINA)).status_code == 404
    assert (
        cliente.put(
            f"/api/mailboxes/{ajena.id}",
            headers=_headers(ANDINA),
            json={"email": "secuestrada@andina.com.ar"},
        ).status_code
        == 404
    )
    # Y sigue existiendo, intacta, para su dueno.
    assert two_tenants.get(Mailbox, ajena.id) is not None


def test_importacion_masiva_acepta_lo_bueno_y_reporta_lo_roto(cliente):
    texto = "\n".join(
        [
            "# casillas de la empresa",
            "Carla Bianchi <pagos@andina.com.ar>, administracion",
            "compras@andina.com.ar",
            "esto no es un correo",
            "",
            "Martin Bilbao <direccion@andina.com.ar>; direccion",
        ]
    )
    respuesta = cliente.post(
        "/api/mailboxes/import", headers=_headers(ANDINA), json={"text": texto}
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()

    # Una linea rota no puede hacer fracasar las buenas.
    assert cuerpo["rejected"] == ["esto no es un correo"]
    assert cuerpo["created"] == 2  # compras y direccion; pagos ya existia
    assert cuerpo["updated"] == 1

    por_correo = {c["email"]: c for c in cuerpo["mailboxes"]}
    assert por_correo["pagos@andina.com.ar"]["role"] == "administracion"
    assert por_correo["direccion@andina.com.ar"]["display_name"] == "Martin Bilbao"


def test_las_metricas_por_casilla_salen_del_trafico_real(cliente):
    casillas = cliente.get("/api/mailboxes", headers=_headers(ANDINA)).json()
    pagos = next(c for c in casillas if c["email"] == "pagos@andina.com.ar")
    assert pagos["messages"] == 1


# --------------------------------------------------------------------------- #
# Cuentas del panel
# --------------------------------------------------------------------------- #


def test_no_se_puede_dejar_la_empresa_sin_propietario(cliente):
    # El unico propietario es el que crea la fixture de sesiones.
    unico = cliente.get("/api/users", headers=_headers(ANDINA)).json()[0]
    assert unico["role"] == "propietario"

    degradar = cliente.put(
        f"/api/users/{unico['id']}",
        headers=_headers(ANDINA),
        json={"email": unico["email"], "role": "lector", "status": "activo"},
    )
    assert degradar.status_code == 409

    eliminar = cliente.delete(f"/api/users/{unico['id']}", headers=_headers(ANDINA))
    assert eliminar.status_code == 409

    # Con un segundo propietario, la operacion pasa a ser legitima.
    cliente.post(
        "/api/users",
        headers=_headers(ANDINA),
        json={"email": "socio@andina.com.ar", "role": "propietario"},
    )
    assert cliente.delete(f"/api/users/{unico['id']}", headers=_headers(ANDINA)).status_code == 200


def test_rol_invalido_se_rechaza(cliente):
    respuesta = cliente.post(
        "/api/users",
        headers=_headers(ANDINA),
        json={"email": "alguien@andina.com.ar", "role": "superadmin"},
    )
    assert respuesta.status_code == 422


def test_las_cuentas_estan_aisladas_entre_clientes(cliente):
    cliente.post(
        "/api/users",
        headers=_headers(ANDINA),
        json={"email": "solo-andina@andina.com.ar", "role": "administrador"},
    )
    correos_de_rivas = {
        u["email"] for u in cliente.get("/api/users", headers=_headers(RIVAS)).json()
    }
    assert "solo-andina@andina.com.ar" not in correos_de_rivas


# --------------------------------------------------------------------------- #
# Contexto: contrapartes
# --------------------------------------------------------------------------- #


def test_declarar_una_contraparte_configura_el_motor(cliente, two_tenants):
    """La justificacion de que el paso exista: lo declarado entra al conocimiento
    del tenant y le da a la capa 3 una referencia desde el primer correo."""
    scope = TenantScope(two_tenants, ANDINA)
    antes = SqlTenantKnowledge(scope)
    assert "quimicadelsur.com.ar" not in antes.counterpart_domains()

    respuesta = cliente.post(
        "/api/counterparties",
        headers=_headers(ANDINA),
        json={
            "name": "Quimica del Sur SA",
            "domain": "quimicadelsur.com.ar",
            "email": "marisa.lopez@quimicadelsur.com.ar",
            "contact_name": "Marisa Lopez",
            "kind": "proveedor",
            "handles_payments": True,
        },
    )
    assert respuesta.status_code == 201, respuesta.text

    despues = SqlTenantKnowledge(scope)
    assert "quimicadelsur.com.ar" in despues.counterpart_domains()
    assert "quimicadelsur.com.ar" in despues.known_sender_domains()
    # El contacto declarado queda como nombre visible legitimo de esa direccion.
    assert "marisa lopez" in despues.known_display_names()


def test_lo_declarado_por_un_cliente_no_alcanza_al_otro(cliente, two_tenants):
    cliente.post(
        "/api/counterparties",
        headers=_headers(ANDINA),
        json={"name": "Quimica del Sur", "domain": "quimicadelsur.com.ar"},
    )
    rivas = SqlTenantKnowledge(TenantScope(two_tenants, RIVAS))
    assert "quimicadelsur.com.ar" not in rivas.counterpart_domains()


def test_un_dominio_propio_no_puede_declararse_como_contraparte(cliente):
    respuesta = cliente.post(
        "/api/counterparties",
        headers=_headers(ANDINA),
        json={"name": "Yo mismo", "domain": "andina.com.ar"},
    )
    assert respuesta.status_code == 422
    assert "dominio propio" in respuesta.json()["detail"]


def test_una_contraparte_sin_dominio_ni_correo_no_sirve_al_motor(cliente):
    respuesta = cliente.post(
        "/api/counterparties", headers=_headers(ANDINA), json={"name": "Proveedor fantasma"}
    )
    assert respuesta.status_code == 422


def test_las_sugerencias_salen_del_historial_y_excluyen_lo_ya_declarado(cliente, two_tenants):
    from datetime import datetime

    from antiphishing.models_db import SenderProfileRow

    scope = TenantScope(two_tenants, ANDINA)
    for correo, cantidad in (
        ("marisa@quimicadelsur.com.ar", 40),
        ("cobros@arriba.com.ar", 12),
        ("info@andina.com.ar", 99),  # dominio propio: no es contraparte
    ):
        scope.add(
            SenderProfileRow(
                sender_email=correo,
                message_count=cantidad,
                first_seen=datetime(2026, 5, 1, 9, 0),
                last_seen=datetime(2026, 8, 1, 9, 0),
            )
        )
    two_tenants.commit()

    sugerencias = cliente.get("/api/counterparties/suggestions", headers=_headers(ANDINA)).json()
    dominios = [s["domain"] for s in sugerencias]

    assert dominios == ["quimicadelsur.com.ar", "arriba.com.ar"]  # ordenadas por volumen
    assert "andina.com.ar" not in dominios

    # Una vez declarada, deja de sugerirse.
    cliente.post(
        "/api/counterparties",
        headers=_headers(ANDINA),
        json={"name": "Quimica del Sur", "domain": "quimicadelsur.com.ar"},
    )
    restantes = cliente.get("/api/counterparties/suggestions", headers=_headers(ANDINA)).json()
    assert [s["domain"] for s in restantes] == ["arriba.com.ar"]


# --------------------------------------------------------------------------- #
# Alta guiada
# --------------------------------------------------------------------------- #


def test_el_checklist_del_alta_se_deriva_de_los_datos(cliente, two_tenants):
    """Un checklist que puede decir "listo" sobre algo que no esta hecho no sirve."""
    estado = cliente.get("/api/onboarding", headers=_headers(ANDINA)).json()
    por_clave = {c["key"]: c for c in estado["checklist"]}

    assert por_clave["casillas"]["done"] is True  # la fixture carga una
    assert por_clave["contexto"]["done"] is False
    assert por_clave["privacidad"]["done"] is False

    cliente.post(
        "/api/counterparties",
        headers=_headers(ANDINA),
        json={"name": "Quimica del Sur", "domain": "quimicadelsur.com.ar"},
    )
    actualizado = cliente.get("/api/onboarding", headers=_headers(ANDINA)).json()
    assert {c["key"]: c["done"] for c in actualizado["checklist"]}["contexto"] is True

    # Y vuelve atras si el dato desaparece: el estado es la base, no una bandera.
    scope = TenantScope(two_tenants, ANDINA)
    for fila in scope.all(scope.select(Counterparty)):
        two_tenants.delete(fila)
    two_tenants.commit()

    revertido = cliente.get("/api/onboarding", headers=_headers(ANDINA)).json()
    assert {c["key"]: c["done"] for c in revertido["checklist"]}["contexto"] is False


def test_el_avance_del_alta_se_guarda_en_el_servidor(cliente):
    cliente.put("/api/onboarding", headers=_headers(ANDINA), json={"step": 3})
    assert cliente.get("/api/onboarding", headers=_headers(ANDINA)).json()["step"] == 3

    completado = cliente.put(
        "/api/onboarding", headers=_headers(ANDINA), json={"complete": True}
    ).json()
    assert completado["completed"] is True
    assert completado["completed_at"] is not None


# --------------------------------------------------------------------------- #
# Perfil de la empresa
# --------------------------------------------------------------------------- #


def test_cambiar_el_perfil_de_sensibilidad_reescribe_los_umbrales(cliente, two_tenants):
    respuesta = cliente.put(
        "/api/tenant", headers=_headers(ANDINA), json={"sensitivity": "estricto"}
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["sensitivity"] == "estricto"
    assert cuerpo["thresholds"] == {
        **cuerpo["thresholds"],
        "suspicious": 25.0,
        "risky": 48.0,
        "critical": 70.0,
    }

    tenant = two_tenants.get(Tenant, ANDINA)
    assert tenant.threshold_suspicious == 25.0


def test_la_actualizacion_parcial_no_pisa_lo_que_no_vino(cliente):
    cliente.put("/api/tenant", headers=_headers(ANDINA), json={"contact_name": "Martin Bilbao"})
    cliente.put("/api/tenant", headers=_headers(ANDINA), json={"weekly_digest": False})

    perfil = cliente.get("/api/tenant", headers=_headers(ANDINA)).json()
    assert perfil["contact_name"] == "Martin Bilbao"
    assert perfil["weekly_digest"] is False
    assert perfil["name"] == "Distribuidora Andina SA"  # intacto


def test_no_se_puede_dejar_la_empresa_sin_dominios(cliente):
    respuesta = cliente.put("/api/tenant", headers=_headers(ANDINA), json={"domains": []})
    assert respuesta.status_code == 422


def test_los_umbrales_desordenados_se_rechazan(cliente):
    """La interfaz ya lo validaba; la API es la que tiene que garantizarlo."""
    respuesta = cliente.put(
        "/api/settings/thresholds",
        headers=_headers(ANDINA),
        json={"suspicious": 90, "risky": 50, "critical": 10},
    )
    assert respuesta.status_code == 422


def test_borrar_la_empresa_exige_el_nombre_exacto_y_no_deja_huerfanos(cliente, two_tenants):
    from antiphishing.models_db import TENANT_SCOPED_TABLES

    scope = TenantScope(two_tenants, ANDINA)

    equivocado = cliente.request(
        "DELETE", "/api/tenant", headers=_headers(ANDINA), json={"confirm_name": "Andina"}
    )
    assert equivocado.status_code == 400

    correcto = cliente.request(
        "DELETE",
        "/api/tenant",
        headers=_headers(ANDINA),
        json={"confirm_name": "Distribuidora Andina SA"},
    )
    assert correcto.status_code == 200

    assert two_tenants.get(Tenant, ANDINA) is None
    # Ninguna tabla con tenant_id puede conservar filas del cliente borrado: la
    # cascada de la base solo alcanza a las que declaran clave foranea.
    for modelo in TENANT_SCOPED_TABLES:
        assert scope.all(scope.select(modelo)) == []

    # Y el otro cliente sigue entero.
    rivas = TenantScope(two_tenants, RIVAS)
    assert len(rivas.all(rivas.select(Mailbox))) == 1
