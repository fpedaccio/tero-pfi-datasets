"""Tests de la matriz de roles: quien puede hacer que en la API.

Los roles existian como dato desde la entrega anterior; estos tests documentan
que ahora se **aplican**. El test guardian del final recorre todas las rutas de
la aplicacion y falla si aparece un endpoint nuevo sin regla de acceso, igual
que ``test_toda_tabla_multi_tenant_declara_su_columna`` lo hace con el
aislamiento de datos.
"""

from __future__ import annotations

import pytest
from antiphishing.main import app
from antiphishing.models_db import Mailbox, User
from antiphishing.tenancy import TenantScope

from tests.conftest import ANDINA, crear_cuenta_de_prueba, headers_de

TestClient = pytest.importorskip("fastapi.testclient").TestClient


@pytest.fixture
def cliente(con_sesiones, monkeypatch):
    from antiphishing.db import get_db

    def _sesion_de_test():
        yield con_sesiones

    app.dependency_overrides[get_db] = _sesion_de_test
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_un_lector_consulta_pero_no_configura(cliente, con_sesiones):
    """El rol lector es de solo consulta: panel, bandeja y analisis en vivo."""
    lector = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "lector@andina.com.ar")

    assert cliente.get("/api/inbox", headers=lector).status_code == 200
    assert cliente.get("/api/dashboard", headers=lector).status_code == 200
    # El analisis en vivo es efimero y es el caso de uso de la extension: abierto
    # a cualquier rol con sesion.
    analisis = cliente.post(
        "/api/analyze",
        headers=lector,
        json={"sender": "x@ejemplo.com", "subject": "hola", "body": "cuerpo de prueba"},
    )
    assert analisis.status_code == 200

    negadas = [
        ("PUT", "/api/settings/thresholds", {"suspicious": 30, "risky": 60, "critical": 80}),
        ("POST", "/api/mailboxes", {"email": "nueva@andina.com.ar"}),
        ("GET", "/api/users", None),
        ("GET", "/api/tenant", None),
        ("GET", "/api/audit", None),
        ("GET", "/api/counterparties", None),
        ("POST", "/api/counterparties", {"name": "X", "domain": "x.com.ar"}),
        ("GET", "/api/connectors", None),
    ]
    for metodo, ruta, cuerpo in negadas:
        respuesta = cliente.request(metodo, ruta, headers=lector, json=cuerpo)
        assert respuesta.status_code == 403, f"{metodo} {ruta} devolvio {respuesta.status_code}"


def test_un_analista_reporta_y_reanaliza_pero_no_configura(cliente, con_sesiones):
    analista = crear_cuenta_de_prueba(con_sesiones, ANDINA, "analista", "ana@andina.com.ar")

    bandeja = cliente.get("/api/inbox", headers=analista).json()
    mensaje = bandeja["messages"][0]["id"]

    assert cliente.post(f"/api/messages/{mensaje}/rescore", headers=analista).status_code == 200
    feedback = cliente.post(
        f"/api/messages/{mensaje}/feedback",
        headers=analista,
        json={"action": "reportar"},
    )
    assert feedback.status_code == 200

    assert (
        cliente.put(
            "/api/settings/thresholds",
            headers=analista,
            json={"suspicious": 30, "risky": 60, "critical": 80},
        ).status_code
        == 403
    )
    assert (
        cliente.post(
            "/api/users", headers=analista, json={"email": "otra@andina.com.ar"}
        ).status_code
        == 403
    )


def test_un_lector_solo_reporta_correos_de_su_propia_casilla(cliente, con_sesiones):
    """El empleado siempre puede reportar SU correo; el ajeno, jamas."""
    scope = TenantScope(con_sesiones, ANDINA)
    casilla = scope.first(scope.select(Mailbox))

    ajeno = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "otro@andina.com.ar")
    propio = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "lector", "pagos@andina.com.ar", mailbox_id=casilla.id
    )

    mensaje = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"][0]["id"]

    negado = cliente.post(
        f"/api/messages/{mensaje}/feedback", headers=ajeno, json={"action": "reportar"}
    )
    assert negado.status_code == 403

    permitido = cliente.post(
        f"/api/messages/{mensaje}/feedback", headers=propio, json={"action": "reportar"}
    )
    assert permitido.status_code == 200, permitido.text


def test_un_administrador_no_puede_borrar_la_empresa_ni_cuentas(cliente, con_sesiones):
    admin = crear_cuenta_de_prueba(con_sesiones, ANDINA, "administrador", "adm@andina.com.ar")

    assert (
        cliente.request(
            "DELETE",
            "/api/tenant",
            headers=admin,
            json={"confirm_name": "Distribuidora Andina SA"},
        ).status_code
        == 403
    )

    scope = TenantScope(con_sesiones, ANDINA)
    duenio = scope.first(scope.select(User).where(User.role == "propietario"))
    assert cliente.delete(f"/api/users/{duenio.id}", headers=admin).status_code == 403

    # Lo suyo si puede: configurar umbrales.
    assert (
        cliente.put(
            "/api/settings/thresholds",
            headers=admin,
            json={"suspicious": 30, "risky": 60, "critical": 80},
        ).status_code
        == 200
    )


def test_solo_el_propietario_asigna_o_quita_el_rol_propietario(cliente, con_sesiones):
    admin = crear_cuenta_de_prueba(con_sesiones, ANDINA, "administrador", "adm2@andina.com.ar")

    # Un administrador no puede crear propietarios...
    negada = cliente.post(
        "/api/users",
        headers=admin,
        json={"email": "socio@andina.com.ar", "role": "propietario"},
    )
    assert negada.status_code == 403

    # ...ni tocar la cuenta de uno.
    scope = TenantScope(con_sesiones, ANDINA)
    duenio = scope.first(scope.select(User).where(User.role == "propietario"))
    degradar = cliente.put(
        f"/api/users/{duenio.id}",
        headers=admin,
        json={"email": duenio.email, "role": "administrador", "status": "activo"},
    )
    assert degradar.status_code == 403

    # El propietario si.
    creada = cliente.post(
        "/api/users",
        headers=headers_de(ANDINA),
        json={"email": "socio@andina.com.ar", "role": "propietario"},
    )
    assert creada.status_code == 201, creada.text


def test_solo_el_propietario_cambia_el_nivel_de_visibilidad(cliente, con_sesiones):
    """Cuanto contenido ven las demas cuentas lo decide quien responde por la empresa."""
    admin = crear_cuenta_de_prueba(con_sesiones, ANDINA, "administrador", "adm3@andina.com.ar")

    negada = cliente.put("/api/tenant", headers=admin, json={"content_visibility": "minimo"})
    assert negada.status_code == 403

    aceptada = cliente.put(
        "/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "minimo"}
    )
    assert aceptada.status_code == 200, aceptada.text
    assert aceptada.json()["content_visibility"] == "minimo"

    invalida = cliente.put(
        "/api/tenant", headers=headers_de(ANDINA), json={"content_visibility": "todo"}
    )
    assert invalida.status_code == 422


def _todas_las_rutas():
    """Todas las ``APIRoute`` de la aplicacion, entrando a los routers incluidos.

    No alcanza con recorrer ``app.routes``: esta version de FastAPI no aplana los
    routers, los envuelve en un ``_IncludedRouter`` cuyo ``original_router``
    guarda las rutas de verdad. Recorrer solo el primer nivel devuelve cuatro
    rutas -/docs, /openapi.json y las del propio app- y **ningun** endpoint de
    los routers, que es justamente lo que este test tiene que revisar.

    Los ``path`` que se obtienen asi son relativos al router (``/auth/login``),
    porque el prefijo ``/api`` lo agrega el envoltorio. Se normalizan para poder
    compararlos con la lista de rutas publicas.
    """
    from fastapi.routing import APIRoute

    def _recorrer(rutas):
        for ruta in rutas:
            if isinstance(ruta, APIRoute):
                yield ruta
            original = getattr(ruta, "original_router", None)
            if original is not None:
                yield from _recorrer(original.routes)

    return list(_recorrer(app.routes))


def _sin_prefijo(path: str) -> str:
    return path[len("/api") :] if path.startswith("/api") else path


def test_toda_ruta_de_la_api_declara_su_regla_de_acceso():
    """Un endpoint nuevo sin autenticacion rompe este test, no la privacidad.

    Recorre todas las rutas de la aplicacion y exige que cada una dependa de la
    sesion (``get_current_user`` o ``get_auth_session``), salvo las que estan en
    la lista explicita de rutas publicas. Agregar una ruta publica es una
    decision consciente: hay que venir aca y anotarla.
    """
    from antiphishing.api.deps import get_auth_session, get_current_user

    PUBLICAS = {
        ("GET", "/health"),
        ("POST", "/auth/login"),
        ("GET", "/invitaciones/{token}"),
        ("POST", "/invitaciones/{token}/aceptar"),
        # Crea la empresa: no puede exigir una sesion que todavia no existe.
        ("POST", "/tenants"),
        # Conmutador de la demo: gateado por AP_DEMO_MODE adentro del handler.
        ("GET", "/tenants"),
        # Callback de Google: llega desde accounts.google.com, sin Bearer. Su
        # credencial es el `state` de un solo uso (ver routes_connectors.py).
        ("GET", "/connectors/gmail/callback"),
        # Lo mismo para el de Microsoft, que llega desde login.microsoftonline.com.
        ("GET", "/connectors/outlook/callback"),
    }

    def _dependencias(dependant):
        for dependencia in dependant.dependencies:
            if dependencia.call is not None:
                yield dependencia.call
            yield from _dependencias(dependencia)

    revisadas = 0
    sin_regla = []
    for ruta in _todas_las_rutas():
        path = _sin_prefijo(ruta.path)
        for metodo in ruta.methods or ():
            if (metodo, path) in PUBLICAS:
                continue
            revisadas += 1
            llamadas = set(_dependencias(ruta.dependant))
            if get_current_user not in llamadas and get_auth_session not in llamadas:
                sin_regla.append(f"{metodo} {path}")

    # Autoverificacion del propio test: si el recorrido deja de encontrar rutas
    # -porque FastAPI cambia como registra los routers-, este test pasaria en
    # vacio y dejaria de proteger nada. Ese fue un defecto real de su primera
    # version, que solo veia cuatro rutas del app y ningun endpoint.
    assert revisadas > 35, (
        f"el recorrido solo encontro {revisadas} rutas protegidas: el test "
        "no esta viendo los routers y estaria pasando en vacio"
    )

    assert not sin_regla, (
        "Rutas sin regla de acceso declarada (agregar sesion o anotarlas como publicas): "
        + ", ".join(sorted(sin_regla))
    )


def test_un_lector_no_blanquea_un_remitente_para_toda_la_empresa(cliente, con_sesiones):
    """El agujero que esta prueba fija, dicho como ataque.

    Un atacante compromete la casilla de la persona de menor privilegio, se
    manda un correo a si mismo y aprieta "Es legitimo". Antes eso apagaba las
    senales de novedad de su propio dominio **para toda la empresa**, al
    instante, sin aprobacion, para siempre y sin forma de revertirlo.

    Ahora esa confirmacion nace con alcance de casilla: vale adentro de la que
    el atacante ya tenia tomada, que no le da nada que no tuviera, y no sale de
    ahi. El alcance de empresa lo decide quien tiene el rol para decidir por
    terceros.
    """
    from antiphishing.models_db import Feedback

    scope = TenantScope(con_sesiones, ANDINA)
    casilla = scope.first(scope.select(Mailbox))
    lector = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "lector", "pagos@andina.com.ar", mailbox_id=casilla.id
    )

    mensaje = next(
        m
        for m in cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"]
        if m["mailbox"] == casilla.email
    )

    respuesta = cliente.post(
        f"/api/messages/{mensaje['id']}/feedback",
        headers=lector,
        json={"action": "legitimo"},
    )
    assert respuesta.status_code == 200, respuesta.text

    fila = scope.get(Feedback, respuesta.json()["id"])
    assert fila.scope == "usuario", "un lector no puede confirmar para la empresa"
    assert fila.expires_at is not None, "la confianza tiene que vencer"
    assert fila.revoked_at is None


def test_un_administrador_si_confirma_para_toda_la_empresa(cliente, con_sesiones):
    """La contracara: quien decide por terceros tiene el alcance de empresa.

    Si no, la correccion dejaria al producto sin forma de declarar que un
    proveedor es de confianza, que es justamente para lo que existe el boton.
    """
    from antiphishing.models_db import Feedback

    scope = TenantScope(con_sesiones, ANDINA)
    admin = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "administrador", "adm2@andina.com.ar"
    )
    mensaje = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"][0]["id"]

    respuesta = cliente.post(
        f"/api/messages/{mensaje}/feedback", headers=admin, json={"action": "legitimo"}
    )
    assert respuesta.status_code == 200, respuesta.text
    assert scope.get(Feedback, respuesta.json()["id"]).scope == "empresa"


def test_una_confirmacion_se_puede_revocar(cliente, con_sesiones):
    """Antes no habia vuelta atras, que es tan grave como el alta sin control.

    La fila no se borra: queda con su `revoked_at`. Que alguien haya confirmado
    a un impostor es justamente la senal que sirve despues.
    """
    from antiphishing.models_db import Feedback

    scope = TenantScope(con_sesiones, ANDINA)
    admin = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "administrador", "adm3@andina.com.ar"
    )
    mensaje = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"][0]["id"]

    creada = cliente.post(
        f"/api/messages/{mensaje}/feedback", headers=admin, json={"action": "legitimo"}
    ).json()["id"]

    assert cliente.delete(f"/api/feedback/{creada}", headers=admin).status_code == 204

    con_sesiones.expire_all()
    fila = scope.get(Feedback, creada)
    assert fila is not None, "la fila se conserva, no se borra"
    assert fila.revoked_at is not None
    assert fila.is_active is False


def test_un_lector_ajeno_no_revoca_lo_que_no_es_suyo(cliente, con_sesiones):
    """Revocar lo decide quien tiene el rol, o el autor sobre lo suyo."""
    admin = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "administrador", "adm4@andina.com.ar"
    )
    ajeno = crear_cuenta_de_prueba(con_sesiones, ANDINA, "lector", "ajeno2@andina.com.ar")
    mensaje = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"][0]["id"]

    creada = cliente.post(
        f"/api/messages/{mensaje}/feedback", headers=admin, json={"action": "legitimo"}
    ).json()["id"]

    assert cliente.delete(f"/api/feedback/{creada}", headers=ajeno).status_code == 403


def test_la_lista_de_marcados_legitimos_deja_ver_lo_que_esta_activo(cliente, con_sesiones):
    """Sin esta lista la baja existe en la API y no la puede usar nadie.

    Es el punto: marcar un remitente como legitimo apaga senales, asi que la
    empresa tiene que poder ver cuales siguen activas y quien las dejo.
    """
    admin = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "administrador", "adm5@andina.com.ar"
    )
    mensaje = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"][0]
    cliente.post(
        f"/api/messages/{mensaje['id']}/feedback",
        headers=admin,
        json={"action": "legitimo"},
    )

    listado = cliente.get("/api/feedback/legitimos", headers=admin)
    assert listado.status_code == 200
    filas = listado.json()
    assert len(filas) == 1
    assert filas[0]["sender_email"] == mensaje["sender_email"]
    assert filas[0]["scope"] == "empresa"
    assert filas[0]["expires_at"] is not None


def test_lo_dado_de_baja_desaparece_de_la_lista(cliente, con_sesiones):
    """La pregunta que la pantalla contesta es que esta apagando senales AHORA.

    Lo revocado no se borra de la base -el registro de que alguien confirmo a
    un impostor sirve despues- pero no se lista, porque ya no apaga nada.
    """
    admin = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "administrador", "adm6@andina.com.ar"
    )
    mensaje = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"][0]["id"]
    creada = cliente.post(
        f"/api/messages/{mensaje}/feedback", headers=admin, json={"action": "legitimo"}
    ).json()["id"]

    assert len(cliente.get("/api/feedback/legitimos", headers=admin).json()) == 1
    cliente.delete(f"/api/feedback/{creada}", headers=admin)
    assert cliente.get("/api/feedback/legitimos", headers=admin).json() == []


def test_un_lector_solo_ve_sus_propias_marcas(cliente, con_sesiones):
    """La misma regla que ya rige para dar de baja: lo propio.

    No es una regla de visibilidad nueva. Un lector puede dar de baja lo que
    el marco, asi que tiene que poder verlo; lo que marcaron otros no le
    corresponde ni verlo ni tocarlo.
    """
    scope = TenantScope(con_sesiones, ANDINA)
    casilla = scope.first(scope.select(Mailbox))
    admin = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "administrador", "adm7@andina.com.ar"
    )
    lector = crear_cuenta_de_prueba(
        con_sesiones, ANDINA, "lector", "pagos2@andina.com.ar", mailbox_id=casilla.id
    )

    bandeja = cliente.get("/api/inbox", headers=headers_de(ANDINA)).json()["messages"]
    propio = next(m for m in bandeja if m["mailbox"] == casilla.email)

    cliente.post(
        f"/api/messages/{bandeja[0]['id']}/feedback",
        headers=admin,
        json={"action": "legitimo"},
    )
    cliente.post(
        f"/api/messages/{propio['id']}/feedback",
        headers=lector,
        json={"action": "legitimo"},
    )

    mias = cliente.get("/api/feedback/legitimos", headers=lector).json()
    assert all(fila["actor"] == "pagos2@andina.com.ar" for fila in mias)
    assert len(cliente.get("/api/feedback/legitimos", headers=admin).json()) == 2
