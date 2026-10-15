"""Reloj interno unico del sistema.

Todo lo que necesita saber "que hora es" o interpretar una hora escrita por una persona o por Gema
usa este modulo, para que nunca haya dos horas distintas. El servidor (Railway) corre en UTC; la gente
vive en Chihuahua, asi que aqui se fija la zona de la app.

Zona: variable APP_TZ (por defecto America/Ciudad_Juarez).
  - Ciudad Juarez  -> America/Ciudad_Juarez (sigue el horario de verano de EE. UU.)
  - Cd. Chihuahua  -> America/Chihuahua     (UTC-6 todo el ano)

Convencion: una hora SIN zona (por ejemplo "2026-10-15T17:00") es hora de la app, nunca UTC.
"""
import os
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except Exception:  # noqa: BLE001
    ZoneInfo = None

NOMBRE = (os.environ.get("APP_TZ") or "America/Ciudad_Juarez").strip()
_DIAS = ["lunes", "martes", "mi\u00e9rcoles", "jueves", "viernes", "s\u00e1bado", "domingo"]
_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


def _zona():
    if ZoneInfo is None:
        return None
    try:
        return ZoneInfo(NOMBRE)
    except Exception:  # noqa: BLE001  (sin tzdata)
        return None


TZ = _zona()


def ahora():
    """Ahora, CON zona (hora de la app)."""
    if TZ is not None:
        return datetime.now(TZ)
    return datetime.now(timezone.utc).astimezone()


def ahora_local():
    """Ahora como fecha SIN zona, en hora de la app. Reemplaza a datetime.now()."""
    return ahora().replace(tzinfo=None)


def hoy():
    return ahora_local().date()


def parsear(valor):
    """ISO -> datetime CON zona. Sin zona = hora de la app. Acepta 'Z'. Lanza ValueError si esta mal."""
    d = valor if isinstance(valor, datetime) else datetime.fromisoformat(str(valor).strip().replace("Z", "+00:00"))
    if d.tzinfo is None:
        return d.replace(tzinfo=TZ) if TZ is not None else d.astimezone()
    return d


def a_local(valor):
    """datetime o ISO -> datetime SIN zona en hora de la app (si ya venia sin zona, se deja igual)."""
    d = parsear(valor)
    return (d.astimezone(TZ) if TZ is not None else d.astimezone()).replace(tzinfo=None)


def a_utc_iso(valor):
    return parsear(valor).astimezone(timezone.utc).isoformat()


def a_timestamp(valor):
    """Segundos epoch correctos para Facebook (scheduled_publish_time)."""
    return int(parsear(valor).timestamp())


def _nombre_lugar():
    n = NOMBRE.lower()
    if "juarez" in n:
        return "Ciudad Ju\u00e1rez"
    if "chihuahua" in n:
        return "Chihuahua"
    return NOMBRE


def texto():
    """Frase para que Gema sepa la hora real y como interpretar las horas."""
    a = ahora()
    off = a.utcoffset() or timedelta(0)
    horas = off.total_seconds() / 3600
    utc = "UTC%+d" % horas if horas == int(horas) else "UTC%+.1f" % horas
    return ("%s %d de %s de %d, %s (hora de %s, %s)" % (
        _DIAS[a.weekday()], a.day, _MESES[a.month - 1], a.year, a.strftime("%H:%M"), _nombre_lugar(), utc))


REGLA_GEMA = ("TODA hora que diga el usuario o que tu escribas es hora de %s; no la conviertas a UTC ni a otra zona. "
              "Una hora es 'pasada' solo si es anterior a la hora actual de arriba." % _nombre_lugar())
