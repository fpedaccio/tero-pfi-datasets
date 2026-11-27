"""Primitivas de autenticacion: hash de contrasenas y tokens de sesion.

Logica pura, sin FastAPI ni base de datos, para que la usen por igual la API,
el seed y la linea de comandos.

**Contrasenas: argon2id.** Es la primera opcion de OWASP: memory-hard (resiste
GPU), y sin el limite de 72 bytes que bcrypt trunca en silencio. Los parametros
por defecto de ``argon2-cffi`` siguen las recomendaciones vigentes del RFC 9106.

**Tokens de sesion: opacos, con solo su hash en la base.** El token que viaja
como ``Authorization: Bearer`` es aleatorio (``secrets``) y la base guarda
unicamente su SHA-256: robarse la base no alcanza para robarse una sesion. Se
prefiere esto a JWT porque la aplicacion corre en un solo proceso contra SQLite
-la ventaja stateless de JWT no existe aca- y porque la revocacion inmediata
(logout, suspension de cuenta, baja de la empresa) es una consulta y no una
lista de tokens vetados.
"""

from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

# Prefijo del token. Hace que un token pegado por error en un log o un chat sea
# reconocible (y por lo tanto revocable) a simple vista.
PREFIJO_DE_TOKEN = "tero_"

LONGITUD_MINIMA_DE_CONTRASENA = 10

_hasher = PasswordHasher()


def hashear_contrasena(plana: str) -> str:
    """Hash argon2id de una contrasena, listo para persistir."""
    return _hasher.hash(plana)


def verificar_contrasena(hash_almacenado: str | None, plana: str) -> bool:
    """True si la contrasena coincide con el hash. Nunca lanza.

    Con ``None`` (cuenta que nunca activo su acceso) verifica igual contra un
    hash de descarte, para que el tiempo de respuesta no distinga una cuenta
    inexistente de una contrasena incorrecta.
    """
    objetivo = hash_almacenado or _HASH_DE_DESCARTE
    try:
        return _hasher.verify(objetivo, plana)
    except (VerifyMismatchError, InvalidHashError):
        return False


def necesita_rehash(hash_almacenado: str) -> bool:
    """True si el hash quedo con parametros viejos y conviene regenerarlo."""
    return _hasher.check_needs_rehash(hash_almacenado)


def generar_token() -> tuple[str, str]:
    """Devuelve ``(token, hash)``: el token se muestra una vez, el hash se guarda."""
    token = PREFIJO_DE_TOKEN + secrets.token_urlsafe(32)
    return token, hash_de_token(token)


def hash_de_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# Hash de una contrasena aleatoria descartada al importar: verificar contra el
# cuesta lo mismo que una verificacion real. Ver verificar_contrasena().
_HASH_DE_DESCARTE = _hasher.hash(secrets.token_urlsafe(16))
