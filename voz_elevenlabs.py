"""Voz de Gema con ElevenLabs: texto a voz (Gema habla) y voz a texto (tu le hablas).

Configuracion (variables de entorno, NUNCA en el codigo):
  ELEVENLABS_API_KEY     clave de ElevenLabs (obligatoria)
  ELEVENLABS_VOICE_ID    voz de Gema (por defecto "Jessica", voz base que SI funciona en el plan gratis).
                         Las voces de la biblioteca, como Daniela (es latino, ajOR9IDAaubDK5qtLUqQ),
                         piden plan de pago o $5 de creditos.
  VOZ_MODELO             modelo de voz (por defecto eleven_flash_v2_5: rapido y la mitad de caro que multilingual_v2)
  VOZ_IDIOMA             idioma al transcribir (por defecto spa)
  VOZ_MAX_CHARS_DIA      tope de caracteres hablados por dia (por defecto 30000), para que el gasto no se dispare
"""
import os
import re
import threading

import requests
from flask import Blueprint, Response, jsonify, request

import reloj

bp = Blueprint("voz", __name__)

BASE = "https://api.elevenlabs.io"
VOZ_DEFECTO = "cgSgspJ2msm6clMCkdW9"  # Jessica - Playful, Bright, Warm (voz base, sirve en el plan gratis)
TEXTO_MAX = 600          # caracteres por respuesta hablada
AUDIO_MAX = 12 * 1024 * 1024
FORMATO = "mp3_44100_64"
_uso = {"dia": None, "chars": 0}
_lock = threading.Lock()


def _key():
    return (os.environ.get("ELEVENLABS_API_KEY") or "").strip()


def _voz():
    return (os.environ.get("ELEVENLABS_VOICE_ID") or VOZ_DEFECTO).strip()


def _modelo():
    return (os.environ.get("VOZ_MODELO") or "eleven_flash_v2_5").strip()


def _tope_dia():
    try:
        return int(os.environ.get("VOZ_MAX_CHARS_DIA") or 30000)
    except ValueError:
        return 30000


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


def _reservar(n):
    """Cuenta los caracteres del dia. Devuelve False si se pasa del tope."""
    with _lock:
        hoy = reloj.hoy().isoformat()
        if _uso["dia"] != hoy:
            _uso["dia"], _uso["chars"] = hoy, 0
        if _uso["chars"] + n > _tope_dia():
            return False
        _uso["chars"] += n
        return True


def _error_el(r):
    """Mensaje claro para el usuario a partir de un error de ElevenLabs."""
    detalle = ""
    try:
        d = r.json().get("detail")
        detalle = d.get("message") if isinstance(d, dict) else str(d or "")
    except Exception:  # noqa: BLE001
        detalle = (r.text or "")[:200]
    if r.status_code == 401:
        return "ElevenLabs rechazó la clave o le falta un permiso (%s)." % (detalle or "401")
    if r.status_code == 402:
        return ("ElevenLabs: esa voz es de la biblioteca y pide plan de pago o creditos. Usa una voz base o agrega creditos (%s)."
                % (detalle or "402"))
    if r.status_code == 429 or "quota" in (detalle or "").lower():
        return "Se acabó el cupo de ElevenLabs o hay demasiadas peticiones: %s" % (detalle or "intenta más tarde")
    return "ElevenLabs respondió %s: %s" % (r.status_code, detalle or "error")


@bp.get("/api/voz/estado")
def voz_estado():
    return jsonify({"ok": True, "configurada": bool(_key()), "voz": _voz(), "modelo": _modelo(),
                    "texto_max": TEXTO_MAX})


@bp.post("/api/voz/tts")
def voz_tts():
    if not _key():
        return jsonify({"ok": False, "message": "Falta ELEVENLABS_API_KEY en el servidor."}), 503
    texto = limpiar_para_voz((request.get_json(force=True, silent=True) or {}).get("text"))
    if not texto:
        return jsonify({"ok": False, "message": "No hay texto para decir."}), 400
    if not _reservar(len(texto)):
        return jsonify({"ok": False, "message": "Se llegó al tope de voz de hoy (%d caracteres)." % _tope_dia()}), 429
    cuerpo = {"text": texto, "model_id": _modelo()}
    if "flash" in cuerpo["model_id"] or "turbo" in cuerpo["model_id"]:
        cuerpo["language_code"] = "es"
    try:
        r = requests.post("%s/v1/text-to-speech/%s" % (BASE, _voz()),
                          headers={"xi-api-key": _key(), "Content-Type": "application/json"},
                          params={"output_format": FORMATO}, json=cuerpo, timeout=60)
    except requests.RequestException as exc:
        return jsonify({"ok": False, "message": "No pude contactar a ElevenLabs: %s" % exc}), 502
    if not r.ok:
        return jsonify({"ok": False, "message": _error_el(r)}), 502
    return Response(r.content, mimetype="audio/mpeg", headers={"Cache-Control": "no-store"})


@bp.post("/api/voz/stt")
def voz_stt():
    if not _key():
        return jsonify({"ok": False, "message": "Falta ELEVENLABS_API_KEY en el servidor."}), 503
    f = request.files.get("audio")
    if not f:
        return jsonify({"ok": False, "message": "No llegó el audio."}), 400
    datos = f.read(AUDIO_MAX + 1)
    if not datos:
        return jsonify({"ok": False, "message": "El audio llegó vacío."}), 400
    if len(datos) > AUDIO_MAX:
        return jsonify({"ok": False, "message": "El audio es demasiado largo."}), 413
    try:
        r = requests.post(BASE + "/v1/speech-to-text", headers={"xi-api-key": _key()},
                          data={"model_id": "scribe_v1", "tag_audio_events": "false",
                                "language_code": (os.environ.get("VOZ_IDIOMA") or "spa").strip()},
                          files={"file": (f.filename or "voz.webm", datos, f.mimetype or "audio/webm")}, timeout=120)
    except requests.RequestException as exc:
        return jsonify({"ok": False, "message": "No pude contactar a ElevenLabs: %s" % exc}), 502
    if not r.ok:
        return jsonify({"ok": False, "message": _error_el(r)}), 502
    return jsonify({"ok": True, "text": str(r.json().get("text") or "").strip()})


def init(app):
    app.register_blueprint(bp)
