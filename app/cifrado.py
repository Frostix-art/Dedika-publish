"""Cifrado de claves guardadas (por ejemplo, la API key de Gemini de cada usuario).

Se usa Fernet. La llave sale de CLAVE_CIFRADO (una llave Fernet) o, si no esta, se deriva de SECRET_KEY.
Las claves se guardan cifradas en Postgres y nunca se devuelven al navegador.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


def _fernet(cfg):
    llave = (cfg.get("CLAVE_CIFRADO") or "").strip()
    if not llave:
        base = hashlib.sha256(b"dedika-claves:" + cfg["SECRET_KEY"].encode()).digest()
        llave = base64.urlsafe_b64encode(base).decode()
    return Fernet(llave.encode())


def cifrar(cfg, texto):
    return _fernet(cfg).encrypt(texto.encode()).decode()


def descifrar(cfg, token):
    """Devuelve el texto, o None si no se puede descifrar (llave cambiada)."""
    try:
        return _fernet(cfg).decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None
