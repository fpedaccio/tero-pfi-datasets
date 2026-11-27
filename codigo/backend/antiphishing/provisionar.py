"""Alta de una empresa real desde la linea de comandos.

Existe para el caso que el alta por pantalla no cubre bien: poner en marcha el
entorno de una empresa **real** antes de que su dueno se siente frente al panel.
Crea el tenant, su perfil, la cuenta propietaria y un link de invitacion para
que esa persona elija su propia contrasena, sin que nadie mas la vea ni quede
escrita en un archivo.

No reemplaza al onboarding: lo precede. Los pasos que configuran el motor
-casillas del equipo, contrapartes, sensibilidad, tratamiento de datos- siguen
siendo la pantalla, porque son decisiones de la empresa y no de quien despliega.

Se corre contra el entorno que corresponda:

    set -a && . ./.env.loybox && set +a && python -m antiphishing.provisionar

o, mas corto, ``make loybox-alta``.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta

from antiphishing.api.schemas import UMBRALES_POR_PERFIL
from antiphishing.config import DEFAULT_DEV_MASTER_KEY, get_settings
from antiphishing.db import create_all, migrate_to_head, session_scope
from antiphishing.models_db import Tenant, TenantProfile, User
from antiphishing.seguridad import generar_token, hashear_contrasena
from antiphishing.tenancy import TenantScope

# Valores por defecto de esta empresa. Se pueden sobrescribir por argumento.
NOMBRE = "Loybox"
DOMINIO = "loybox.com.ar"
RESPONSABLE = "hola@loybox.com.ar"  # correo institucional, no el personal


def provisionar(
    nombre: str,
    dominio: str,
    responsable: str,
    visibilidad: str = "intermedio",
    sensibilidad: str = "equilibrado",
    horario: tuple[int, int] = (9, 19),
) -> dict:
    """Crea la empresa si no existe y devuelve el link de acceso del propietario."""
    settings = get_settings()
    create_all()
    migrate_to_head()

    tenant_id = f"tenant-{dominio.split('.')[0].lower()}"
    umbrales = UMBRALES_POR_PERFIL.get(sensibilidad, UMBRALES_POR_PERFIL["equilibrado"])

    with session_scope() as session:
        tenant = session.get(Tenant, tenant_id)
        creada = tenant is None
        if tenant is None:
            tenant = Tenant(
                id=tenant_id,
                name=nombre,
                domains=[dominio.lower()],
                plan="pyme",
                business_hours_start=horario[0],
                business_hours_end=horario[1],
                threshold_suspicious=umbrales[0],
                threshold_risky=umbrales[1],
                threshold_critical=umbrales[2],
            )
            session.add(tenant)
            session.flush()

        scope = TenantScope(session, tenant_id)

        perfil = scope.first(scope.select(TenantProfile))
        if perfil is None:
            perfil = TenantProfile()
            scope.add(perfil)
        perfil.contact_email = responsable.lower()
        perfil.data_owner_email = responsable.lower()
        perfil.notify_email = responsable.lower()
        perfil.sensitivity = sensibilidad
        perfil.content_visibility = visibilidad
        # El alta por pantalla es la que tiene que confirmar el tratamiento de
        # datos: es una declaracion de la empresa, no del script que despliega.
        # Se deja pendiente a proposito para que el checklist lo pida.

        propietario = scope.first(scope.select(User).where(User.email == responsable.lower()))
        if propietario is None:
            propietario = User(
                email=responsable.lower(),
                full_name=responsable.split("@")[0],
                role="propietario",
                status="invitado",
                invited_by="provisionar",
                # Contrasena imposible de usar: el acceso se activa por el link.
                # Asi la credencial real no pasa por este script ni por un log.
                password_hash=hashear_contrasena(generar_token()[0]),
            )
            scope.add(propietario)
            session.flush()

        token, token_hash = generar_token()
        propietario.invite_token_hash = token_hash
        propietario.invite_expires_at = datetime.now() + timedelta(hours=settings.invite_ttl_hours)

        session.commit()

        return {
            "tenant_id": tenant_id,
            "creada": creada,
            "propietario": propietario.email,
            "visibilidad": perfil.content_visibility,
            "link": f"{settings.frontend_url.rstrip('/')}/invitacion/{token}",
            "vence": propietario.invite_expires_at,
            "base": settings.database_url,
            "clave_de_desarrollo": settings.master_key == DEFAULT_DEV_MASTER_KEY,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Alta de una empresa real")
    parser.add_argument("--nombre", default=NOMBRE)
    parser.add_argument("--dominio", default=DOMINIO)
    parser.add_argument("--responsable", default=RESPONSABLE)
    parser.add_argument("--visibilidad", default="intermedio")
    parser.add_argument("--sensibilidad", default="equilibrado")
    parser.add_argument("--hora-inicio", type=int, default=9)
    parser.add_argument("--hora-fin", type=int, default=19)
    args = parser.parse_args(argv)

    salida = provisionar(
        nombre=args.nombre,
        dominio=args.dominio,
        responsable=args.responsable,
        visibilidad=args.visibilidad,
        sensibilidad=args.sensibilidad,
        horario=(args.hora_inicio, args.hora_fin),
    )

    print()
    print(f"Empresa {'creada' if salida['creada'] else 'ya existente, actualizada'}: {args.nombre}")
    print(f"  identificador   {salida['tenant_id']}")
    print(f"  base            {salida['base']}")
    print(f"  visibilidad     {salida['visibilidad']}")
    print(f"  propietario     {salida['propietario']}")
    print()
    print("Link para activar el acceso y elegir la contrasena (un solo uso):")
    print(f"  {salida['link']}")
    print(f"  vence el {salida['vence']:%d/%m/%Y a las %H:%M}")

    if salida["clave_de_desarrollo"]:
        print()
        print("ATENCION: la clave maestra es la de desarrollo, que es publica.")
        print("Sobre correo real hay que usar una propia (ver .env.loybox).")

    print()
    print("Siguientes pasos:")
    print("  1. Abrir el link y elegir contrasena.")
    print("  2. Completar el alta en el panel: casillas del equipo, contrapartes")
    print("     y la confirmacion de tratamiento de datos (Ley 25.326).")
    print("  3. Conectar Gmail desde Ajustes (requiere credentials_web.json).")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
