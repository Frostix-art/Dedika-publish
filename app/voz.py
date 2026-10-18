"""Voz con ElevenLabs: texto a voz (Gemini habla) y voz a texto (tu le hablas).

Usa la API key de ElevenLabs del propio usuario (guardada cifrada) y solo si la voz esta activada en Configuracion general.
La clave nunca llega al navegador. Tope de caracteres hablados por usuario y por dia para que el gasto no se dispare.
"""
import os
import re
import threading
from datetime import datetime, timezone

import requests
from flask import Blueprint, Response, jsonify, request

from . import ajustes
from .auth import current_user

bp = Blueprint("voz", __name__)

BASE = "https://api.elevenlabs.io"
VOZ = "cgSgspJ2msm6clMCkdW9"      # voz base (sirve en el plan gratis)
MODELO = "eleven_flash_v2_5"      # rapido y barato
TEXTO_MAX = 600                   # caracteres por respuesta hablada
AUDIO_MAX = 12 * 1024 * 1024
TOPE_DIA = int(os.environ.get("VOZ_MAX_CHARS_DIA") or 30000)
FORMATO = "mp3_44100_64"
_uso = {}
_lock = threading.Lock()


def limpiar_para_voz(texto):
    """Quita lo que no se debe leer en voz alta (codigo, enlaces, markdown) y corta en un final de frase."""
    t = str(texto or "")
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", " ", t)
    t = re.sub(r"^[ \t]*[#>*\-]+[ \t]*", "", t, flags=re.M)
    t = re.sub(r"[*_~#>|]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > TEXTO_MAX:
        corte = t[:TEXTO_MAX]
        fin = max(corte.rfind(". "), corte.rfind("? "), corte.rfind("! "), corte.rfind("\n"))
        t = corte[:fin + 1] if fin > TEXTO_MAX // 3 else corte
    return t.strip()


def _reservar(usuario_id, n):
    """Cuenta los caracteres del dia de ese usuario. False si se pasa del tope."""
    hoy = datetime.now(timezone.utc).date().isoformat()
    with _lock:
        dia, usados = _uso.get(usuario_id, (hoy, 0))
        if dia != hoy:
            dia, usados = hoy, 0
        if usados + n > TOPE_DIA:
            return False
        _uso[usuario_id] = (dia, usados + n)
        return True


def _error_el(r):
    detalle = ""
    try:
        d = r.json().get("detail")
        detalle = d.get("message") if isinstance(d, dict) else str(d or "")
    except Exception:  # noqa: BLE001
        detalle = (r.text or "")[:200]
    if r.status_code == 401:
        return "ElevenLabs rechazó la clave o le falta un permiso (%s)." % (detalle or "401")
    if r.status_code == 402:
        return "ElevenLabs: esa voz pide plan de pago o créditos (%s)." % (detalle or "402")
    if r.status_code == 429 or "quota" in (detalle or "").lower():
        return "Se acabó el cupo de ElevenLabs o hay demasiadas peticiones: %s" % (detalle or "intenta más tarde")
    return "ElevenLabs respondió %s: %s" % (r.status_code, detalle or "error")


def _clave_activa():
    """(clave, None) si la voz se puede usar; (None, (mensaje, codigo)) si no."""
    uid = current_user()["id"]
    clave = ajustes.clave_de(uid, ajustes.ELEVENLABS)
    if not clave:
        return None, ("Agrega tu API key de ElevenLabs en Configuración general.", 409)
    if not ajustes.voz_activa(uid):
        return None, ("La voz está desactivada en Configuración general.", 409)
    return clave, None


@bp.get("/api/voz/estado")
def estado():
    """`disponible` = hay clave y la voz esta encendida: es lo que decide si se muestran los botones de voz."""
    e = ajustes.estado_elevenlabs(current_user()["id"])
    return jsonify({"configurada": e["configurada"], "activa": e["activa"], "disponible": e["configurada"] and e["activa"],
                    "texto_max": TEXTO_MAX})


@bp.post("/api/voz/tts")
def tts():
    clave, fallo = _clave_activa()
    if fallo:
        return jsonify({"error": fallo[0]}), fallo[1]
    texto = limpiar_para_voz((request.get_json(silent=True) or {}).get("texto"))
    if not texto:
        return jsonify({"error": "No hay texto para decir."}), 400
    if not _reservar(current_user()["id"], len(texto)):
        return jsonify({"error": "Se llegó al tope de voz de hoy (%d caracteres)." % TOPE_DIA}), 429
    cuerpo = {"text": texto, "model_id": MODELO, "language_code": "es"}
    try:
        r = requests.post("%s/v1/text-to-speech/%s" % (BASE, VOZ), headers={"xi-api-key": clave, "Content-Type": "application/json"},
                          params={"output_format": FORMATO}, json=cuerpo, timeout=60)
    except requests.RequestException:
        return jsonify({"error": "No pude comunicarme con ElevenLabs. Inténtalo de nuevo."}), 502
    if not r.ok:
        return jsonify({"error": _error_el(r)}), 502
    return Response(r.content, mimetype="audio/mpeg", headers={"Cache-Control": "no-store"})


@bp.post("/api/voz/stt")
def stt():
    clave, fallo = _clave_activa()
    if fallo:
        return jsonify({"error": fallo[0]}), fallo[1]
    f = request.files.get("audio")
    if not f:
        return jsonify({"error": "No llegó el audio."}), 400
    datos = f.read(AUDIO_MAX + 1)
    if not datos:
        return jsonify({"error": "El audio llegó vacío."}), 400
    if len(datos) > AUDIO_MAX:
        return jsonify({"error": "El audio es demasiado largo."}), 413
    try:
        r = requests.post(BASE + "/v1/speech-to-text", headers={"xi-api-key": clave},
                          data={"model_id": "scribe_v1", "tag_audio_events": "false", "language_code": "spa"},
                          files={"file": (f.filename or "voz.webm", datos, f.mimetype or "audio/webm")}, timeout=120)
    except requests.RequestException:
        return jsonify({"error": "No pude comunicarme con ElevenLabs. Inténtalo de nuevo."}), 502
    if not r.ok:
        return jsonify({"error": _error_el(r)}), 502
    return jsonify({"texto": str(r.json().get("text") or "").strip()})
