"""Inicio de sesión y cuentas del equipo para Dedika Studio Publisher.

Modelo: cuentas del equipo (todos ven las mismas páginas), SIN registro público.
La primera cuenta se crea una sola vez con /api/auth/setup (será administrador)
y luego el administrador crea las demás desde la pantalla "Equipo".

Seguridad: contraseñas con hash (scrypt de werkzeug), cookie de sesión HttpOnly
+ SameSite=Lax (+ Secure en producción), bloqueo temporal tras varios intentos
fallidos, y las sesiones se invalidan al cambiar/restablecer la contraseña o
al desactivar la cuenta. Todo lo que cuelga de /api/ y /media/ exige sesión.
"""
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import g, jsonify, request, session
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

MIN_PASSWORD_LEN = 10
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60
SESSION_DAYS = 30
USERNAME_RE = re.compile(r"^[a-z0-9._@+-]{3,64}$")
ROLES = ("admin", "member")
# Únicas rutas de /api/ que se pueden usar sin sesión.
PUBLIC_PATHS = {"/api/auth/me", "/api/auth/login", "/api/auth/setup", "/api/auth/logout",
                "/api/drive/oauth/callback"}  # retorno de Google: lo protege el `state` firmado (ver drive_paginas.py)

_fails = {}  # clave "ip|usuario" -> [intentos, último_intento, bloqueado_hasta]
_fails_lock = threading.Lock()
_DUMMY_HASH = generate_password_hash("sin-usuario-para-igualar-tiempos")
_get_db = None
IS_PROD = bool(os.environ.get("RAILWAY_ENVIRONMENT") or os.environ.get("COOKIE_SECURE") == "1")


def _load_secret_key(base_dir):
    key = os.environ.get("SECRET_KEY")
    if key:
        return key
    if os.environ.get("RAILWAY_ENVIRONMENT"):
        raise RuntimeError("Falta la variable SECRET_KEY en Railway (cadena larga y aleatoria).")
    path = Path(base_dir) / ".secret_key"  # solo desarrollo local
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    path.write_text(key, encoding="utf-8")
    return key


def _now():
    return datetime.now(timezone.utc).isoformat()


def _public_user(row):
    return {"id": row["id"], "username": row["username"], "display_name": row["display_name"],
            "role": row["role"]}


def _user_count(conn):
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def _validate_new_password(password, username=""):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LEN:
        return f"La contraseña debe tener al menos {MIN_PASSWORD_LEN} caracteres."
    if len(password) > 200:
        return "La contraseña es demasiado larga."
    if username and password.lower() == username.lower():
        return "La contraseña no puede ser igual al usuario."
    return None


def _lock_remaining(key):
    with _fails_lock:
        rec = _fails.get(key)
        if rec and rec[2] > time.time():
            return int(rec[2] - time.time())
    return 0


def _register_fail(key):
    now = time.time()
    with _fails_lock:
        count, last, _until = _fails.get(key, [0, 0, 0])
        if now - last > LOCK_SECONDS:
            count = 0
        count += 1
        _fails[key] = [count, now, now + LOCK_SECONDS if count >= MAX_FAILS else 0]


def _clear_fails(key):
    with _fails_lock:
        _fails.pop(key, None)


def init(app, get_db, base_dir):
    """Registra la sesión, la tabla de usuarios, el guardia global y las rutas /api/auth/*."""
    global _get_db
    _get_db = get_db
    app.secret_key = _load_secret_key(base_dir)
    app.config.update(
        SESSION_COOKIE_NAME="dedika_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=IS_PROD,
        PERMANENT_SESSION_LIFETIME=timedelta(days=SESSION_DAYS),
    )
    if IS_PROD or os.environ.get("TRUST_PROXY") == "1":
        # Detrás del proxy de Railway: IP real del cliente y https correcto.
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            display_name TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            active INTEGER NOT NULL DEFAULT 1,
            session_version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            last_login_at TEXT
        )
    """)
    conn.commit()
    conn.close()

    @app.before_request
    def _guard():
        path = request.path
        if request.method == "OPTIONS" or path in PUBLIC_PATHS:
            return None
        if not (path.startswith("/api/") or path.startswith("/media/")):
            return None  # la app web (login incluido) debe poder cargar
        user = current_user()
        if not user:
            return jsonify({"error": "Inicia sesión para continuar.", "auth": False}), 401
        g.user = user
        return None

    @app.after_request
    def _no_cache_auth(resp):
        if request.path.startswith("/api/auth/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    _register_routes(app)


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    conn = _get_db()
    try:
        row = conn.execute(
            "SELECT id, username, display_name, role, active, session_version FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
    finally:
        conn.close()
    if not row or not row["active"] or row["session_version"] != session.get("sv"):
        session.clear()
        return None
    return row


def _admin_only():
    user = getattr(g, "user", None) or current_user()
    if not user or user["role"] != "admin":
        return None, (jsonify({"error": "Solo un administrador puede hacer esto."}), 403)
    return user, None


def _start_session(row):
    session.clear()
    session.permanent = True
    session["uid"] = row["id"]
    session["sv"] = row["session_version"]


def _register_routes(app):
    import hmac
    import db as dbmod

    @app.get("/api/auth/me")
    def auth_me():
        conn = _get_db()
        needs_setup = _user_count(conn) == 0
        conn.close()
        user = current_user()
        return jsonify({"authenticated": bool(user), "needs_setup": needs_setup,
                        "user": _public_user(user) if user else None})

    @app.post("/api/auth/setup")
    def auth_setup():
        """Crea la PRIMERA cuenta (administrador). Solo funciona si no hay usuarios."""
        body = request.get_json(silent=True) or {}
        setup_code = os.environ.get("SETUP_CODE", "")
        if IS_PROD and not setup_code:
            return jsonify({"error": "Falta configurar SETUP_CODE en Railway para crear la primera cuenta."}), 403
        if setup_code and not hmac.compare_digest(str(body.get("setup_code", "")), setup_code):
            return jsonify({"error": "Código de configuración incorrecto."}), 403
        username = str(body.get("username", "")).strip().lower()
        display_name = str(body.get("display_name", "")).strip() or username
        if not USERNAME_RE.match(username):
            return jsonify({"error": "Usuario inválido: 3 a 64 caracteres (letras, números, . _ @ + -)."}), 400
        bad = _validate_new_password(body.get("password"), username)
        if bad:
            return jsonify({"error": bad}), 400
        conn = _get_db()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if _user_count(conn) > 0:
                conn.rollback()
                return jsonify({"error": "Ya existe una cuenta. Pide al administrador que te cree una."}), 409
            conn.execute(
                "INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
                (username, display_name[:80], generate_password_hash(body["password"]), "admin", _now()),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        finally:
            conn.close()
        _start_session(row)
        return jsonify({"ok": True, "user": _public_user(row)})

    @app.post("/api/auth/login")
    def auth_login():
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip().lower()
        password = str(body.get("password", ""))
        key = f"{request.remote_addr}|{username}"
        wait = _lock_remaining(key)
        if wait:
            return jsonify({"error": f"Demasiados intentos. Prueba de nuevo en {wait // 60 + 1} min."}), 429
        conn = _get_db()
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        ok = check_password_hash(row["password_hash"] if row else _DUMMY_HASH, password)
        if not (row and ok and row["active"]):
            conn.close()
            _register_fail(key)
            return jsonify({"error": "Usuario o contraseña incorrectos."}), 401
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (_now(), row["id"]))
        conn.commit()
        conn.close()
        _clear_fails(key)
        _start_session(row)
        return jsonify({"ok": True, "user": _public_user(row)})

    @app.post("/api/auth/logout")
    def auth_logout():
        session.clear()
        return jsonify({"ok": True})

    @app.post("/api/auth/password")
    def auth_change_password():
        user = current_user()
        if not user:
            return jsonify({"error": "Inicia sesión para continuar."}), 401
        body = request.get_json(silent=True) or {}
        conn = _get_db()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not check_password_hash(row["password_hash"], str(body.get("current_password", ""))):
            conn.close()
            return jsonify({"error": "La contraseña actual no coincide."}), 400
        bad = _validate_new_password(body.get("new_password"), row["username"])
        if bad:
            conn.close()
            return jsonify({"error": bad}), 400
        conn.execute(
            "UPDATE users SET password_hash = ?, session_version = session_version + 1 WHERE id = ?",
            (generate_password_hash(body["new_password"]), row["id"]),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        conn.close()
        _start_session(row)  # esta sesión sigue; las demás se cierran
        return jsonify({"ok": True})

    @app.get("/api/auth/users")
    def auth_users():
        _user, err = _admin_only()
        if err:
            return err
        conn = _get_db()
        rows = conn.execute(
            "SELECT id, username, display_name, role, active, created_at, last_login_at FROM users ORDER BY id"
        ).fetchall()
        conn.close()
        return jsonify({"users": [dict(r) | {"active": bool(r["active"])} for r in rows]})

    @app.post("/api/auth/users")
    def auth_create_user():
        _user, err = _admin_only()
        if err:
            return err
        body = request.get_json(silent=True) or {}
        username = str(body.get("username", "")).strip().lower()
        display_name = str(body.get("display_name", "")).strip() or username
        role = body.get("role", "member")
        if not USERNAME_RE.match(username):
            return jsonify({"error": "Usuario inválido: 3 a 64 caracteres (letras, números, . _ @ + -)."}), 400
        if role not in ROLES:
            return jsonify({"error": "Rol inválido."}), 400
        bad = _validate_new_password(body.get("password"), username)
        if bad:
            return jsonify({"error": bad}), 400
        conn = _get_db()
        try:
            conn.execute(
                "INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
                (username, display_name[:80], generate_password_hash(body["password"]), role, _now()),
            )
            conn.commit()
        except dbmod.IntegrityError:
            return jsonify({"error": "Ese usuario ya existe."}), 409
        finally:
            conn.close()
        return jsonify({"ok": True})

    @app.patch("/api/auth/users/<int:user_id>")
    def auth_update_user(user_id):
        me, err = _admin_only()
        if err:
            return err
        body = request.get_json(silent=True) or {}
        conn = _get_db()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            conn.close()
            return jsonify({"error": "Usuario no encontrado."}), 404
        new_role = body.get("role", row["role"])
        new_active = bool(body["active"]) if "active" in body else bool(row["active"])
        if new_role not in ROLES:
            conn.close()
            return jsonify({"error": "Rol inválido."}), 400
        if user_id == me["id"] and not new_active:
            conn.close()
            return jsonify({"error": "No puedes desactivar tu propia cuenta."}), 400
        loses_admin = row["role"] == "admin" and row["active"] and (new_role != "admin" or not new_active)
        if loses_admin:
            others = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1 AND id != ?", (user_id,)
            ).fetchone()[0]
            if others == 0:
                conn.close()
                return jsonify({"error": "Debe quedar al menos un administrador activo."}), 409
        sets = ["role = ?", "active = ?"]
        vals = [new_role, 1 if new_active else 0]
        bump = row["active"] and not new_active
        if "display_name" in body and str(body["display_name"]).strip():
            sets.append("display_name = ?")
            vals.append(str(body["display_name"]).strip()[:80])
        if body.get("password"):
            bad = _validate_new_password(body["password"], row["username"])
            if bad:
                conn.close()
                return jsonify({"error": bad}), 400
            sets.append("password_hash = ?")
            vals.append(generate_password_hash(body["password"]))
            bump = True
        if bump:
            sets.append("session_version = session_version + 1")
        conn.execute(f"UPDATE users SET {', '.join(sets)} WHERE id = ?", (*vals, user_id))
        conn.commit()
        if bump and user_id == me["id"]:
            _start_session(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())
        conn.close()
        return jsonify({"ok": True})
