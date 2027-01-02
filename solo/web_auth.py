"""Единая веб-авторизация владельца Solo Realms AI (перенос из site/).

PBKDF2-SHA256 (210 000 раундов) + HttpOnly SameSite=Lax сессионная cookie в
отдельной SQLite-базе профиля (`web-auth.sqlite3`, права 0600).
По умолчанию работает в режиме одного владельца: первый вход открывает
`/auth/setup`, после создания владельца самостоятельная регистрация закрыта
(если явно не задано `allow_register=True` / `SOLO_ALLOW_REGISTER=1`).
"""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

COOKIE = "solo_session"
PBKDF2_ROUNDS = 210_000
SESSION_TTL = 60 * 60 * 24 * 30

PUBLIC_EXACT = frozenset({
    "/welcome",
    "/static/v2/app.css",
    "/static/v2/saas.css",
    "/static/v2/chronicle-share.css",
    "/api/health",
    "/api/auth/status",
    "/auth/login",
    "/auth/setup",
    "/auth/logout",
    "/static/auth.css",
    "/static/design-tokens.css",
    "/static/themes.css",
})

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    email     TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    pw_hash   TEXT NOT NULL,
    created   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token     TEXT PRIMARY KEY,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created   INTEGER NOT NULL,
    expires   INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
"""


def _now() -> int:
    return int(time.time())


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, rounds, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(rounds),
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except Exception:
        return False


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = (request.headers.get("host") or "").strip().lower()
    return urlsplit(origin).netloc.strip().lower() == host


class AuthStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=15)
        try:
            conn.executescript(SCHEMA)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
            if "expires" not in cols:
                conn.execute(f"ALTER TABLE sessions ADD COLUMN expires INTEGER NOT NULL DEFAULT {_now() + SESSION_TTL}")
            conn.commit()
        finally:
            conn.close()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def user_count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT count(*) FROM users").fetchone()[0])

    def create_user(self, email: str, name: str, pw_hash: str) -> dict:
        clean_email = email.strip().lower()
        clean_name = name.strip()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO users(email, name, pw_hash, created) VALUES(?,?,?,?)",
                (clean_email, clean_name, pw_hash, _now()),
            )
            conn.commit()
            uid = int(cur.lastrowid)
            row = conn.execute("SELECT id, email, name, created FROM users WHERE id=?", (uid,)).fetchone()
            return dict(row)

    def user_by_email(self, email: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
            return dict(row) if row else None

    def open_session(self, user_id: int, ttl: int = SESSION_TTL) -> str:
        token = secrets.token_urlsafe(32)
        ts = _now()
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires <= ?", (ts,))
            conn.execute(
                "INSERT INTO sessions(token, user_id, created, expires) VALUES(?,?,?,?)",
                (token, user_id, ts, ts + ttl),
            )
            conn.commit()
        return token

    def user_by_token(self, token: str | None) -> dict | None:
        if not token:
            return None
        ts = _now()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT u.id, u.email, u.name, u.created, s.expires "
                "FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
                (token,),
            ).fetchone()
            if not row:
                return None
            if int(row["expires"]) <= ts:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
            return {"id": row["id"], "email": row["email"], "name": row["name"], "created": row["created"]}

    def close_session(self, token: str | None) -> None:
        if not token:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()


def _e(value) -> str:
    return html.escape(str(value or ""), quote=True)


def _render_auth_html(*, mode: str, error: str = "", values: dict | None = None, can_register: bool = False, need_invite: bool = False) -> str:
    v = values or {}
    if mode == "setup":
        title = "Создание входа владельца"
        subtitle = "Задайте почту и пароль для доступа к вашему столу и кампаниям."
        action = "/auth/setup"
        submit = "Сохранить и войти"
        invite_html = f"""
          <label class="auth-field">
            <span>Инвайт-код</span>
            <input type="text" name="invite" value="{_e(v.get('invite', ''))}" required autocomplete="off" spellcheck="false" placeholder="SR-XXXXXXXX">
            <small>Запросите код приглашения у администратора стола.</small>
          </label>""" if need_invite else ""
        extra_name = f"""
          <label class="auth-field">
            <span>Имя игрока</span>
            <input type="text" name="name" value="{_e(v.get('name', ''))}" required autocomplete="name" spellcheck="false">
            <small>Используется для обращения в профиле.</small>
          </label>{invite_html}"""
        switch = '<p class="auth-switch">Уже есть аккаунт — <a href="/auth/login">войти</a>.</p>' if can_register else ""
        pw_auto = "new-password"
        pw_hint = "<small>Не короче 8 символов.</small>"
    else:
        title = "Вход за стол"
        subtitle = "Один игрок, один Мастер. Кампании и ключи хранятся на вашем сервере."
        action = "/auth/login"
        submit = "Войти"
        extra_name = ""
        switch = '<p class="auth-switch">Нет аккаунта — <a href="/auth/setup">создать</a>.</p>' if can_register else ""
        pw_auto = "current-password"
        pw_hint = ""

    err_block = f'<p class="auth-error" role="alert">{_e(error)}</p>' if error else ""
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#14110D">
  <title>{_e(title)} · Solo Realms AI</title>
  <link rel="stylesheet" href="/static/auth.css">
</head>
<body>
  <main class="auth-wrap">
    <section class="auth-card">
      <p class="auth-kicker">Solo Realms AI</p>
      <h1>{_e(title)}</h1>
      <p class="auth-muted">{_e(subtitle)}</p>
      {err_block}
      <form method="post" action="{action}" class="auth-stack">
        <label class="auth-field">
          <span>Почта</span>
          <input type="email" name="email" value="{_e(v.get('email', ''))}" required autocomplete="email" spellcheck="false">
        </label>{extra_name}
        <label class="auth-field">
          <span>Пароль</span>
          <input type="password" name="password" required autocomplete="{pw_auto}">
          {pw_hint}
        </label>
        <button class="auth-btn" type="submit">{_e(submit)}</button>
      </form>
      {switch}
    </section>
  </main>
</body>
</html>"""


def _is_secure(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https"


def _is_public_path(path: str) -> bool:
    if path in PUBLIC_EXACT:
        return True
    if path in ("/manifest.webmanifest", "/sw.js") or path.startswith("/static/pwa/"):
        return True
    if path.startswith("/share/"):
        return True
    if path.startswith(("/fonts/", "/static/fonts/", "/static/visual/fonts/")) and path.endswith((".ttf", ".woff", ".woff2")):
        return True
    return False


def register_web_auth(app, store, *, enabled: bool = False, allow_register: bool = False) -> AuthStore:
    auth_store = AuthStore(store.path.parent / "web-auth.sqlite3")
    app.state.auth_store = auth_store
    app.state.web_auth_enabled = bool(enabled)

    def current_user(request: Request) -> dict | None:
        return auth_store.user_by_token(request.cookies.get(COOKIE))

    def _dyn_settings() -> dict:
        try:
            from .saas import get_saas_settings
            return get_saas_settings(store)
        except Exception:
            return {"allow_register": False, "invite_only": False}

    def invite_required() -> bool:
        if auth_store.user_count() == 0 or bool(allow_register):
            return False
        s = _dyn_settings()
        return (not s.get("allow_register")) and bool(s.get("invite_only"))

    def registration_open() -> bool:
        if auth_store.user_count() == 0 or bool(allow_register):
            return True
        s = _dyn_settings()
        return bool(s.get("allow_register")) or bool(s.get("invite_only"))

    if enabled:
        @app.middleware("http")
        async def web_auth_guard(request: Request, call_next):
            path = request.url.path
            if _is_public_path(path):
                return await call_next(request)
            user = current_user(request)
            if user is not None:
                request.state.user = user
                return await call_next(request)
            if path.startswith("/api/"):
                return JSONResponse(
                    {"detail": {"code": "auth_required", "message": "Требуется вход в Solo Realms AI."}},
                    status_code=401,
                )
            target = "/auth/setup" if auth_store.user_count() == 0 else ("/welcome" if path == "/" else "/auth/login")
            return RedirectResponse(target, status_code=303)

    @app.get("/api/auth/status")
    def auth_status(request: Request):
        user = current_user(request)
        return {
            "enabled": bool(enabled),
            "setup_required": auth_store.user_count() == 0,
            "authenticated": user is not None,
            "user": user,
        }

    @app.get("/api/auth/me")
    def auth_me(request: Request):
        user = current_user(request)
        if user is None:
            return JSONResponse(
                {"detail": {"code": "auth_required", "message": "Сессия не открыта."}},
                status_code=401,
            )
        return {"user": user}

    @app.get("/auth/setup", response_class=HTMLResponse)
    def setup_page(request: Request):
        if current_user(request) is not None:
            return RedirectResponse("/", status_code=303)
        if not registration_open():
            return RedirectResponse("/auth/login", status_code=303)
        has_users = auth_store.user_count() > 0
        prefill = {"invite": request.query_params.get("invite", "")}
        return HTMLResponse(_render_auth_html(mode="setup", values=prefill, can_register=has_users, need_invite=invite_required()))

    @app.post("/auth/setup")
    def setup_submit(
        request: Request,
        email: str = Form(""),
        name: str = Form(""),
        password: str = Form(""),
        invite: str = Form(""),
    ):
        values = {"email": email, "name": name, "invite": invite}
        if not same_origin(request):
            return HTMLResponse(_render_auth_html(mode="setup", error="Запрос с чужого адреса отклонён.", values=values), status_code=403)
        if not registration_open():
            return HTMLResponse(_render_auth_html(mode="login", error="Владелец уже создан. Войдите по паролю.", values={"email": email}), status_code=403)
        clean_email = email.strip().lower()
        clean_name = name.strip()
        has_users = auth_store.user_count() > 0
        if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
            return HTMLResponse(_render_auth_html(mode="setup", error="Укажите корректный адрес почты.", values=values, can_register=has_users), status_code=400)
        if len(clean_name) < 2:
            return HTMLResponse(_render_auth_html(mode="setup", error="Имя должно быть не короче двух символов.", values=values, can_register=has_users), status_code=400)
        need_inv = invite_required()
        if len(password) < 8:
            return HTMLResponse(_render_auth_html(mode="setup", error="Пароль должен быть не короче восьми символов.", values=values, can_register=has_users, need_invite=need_inv), status_code=400)
        if need_inv:
            from .saas import consume_invite
            if not consume_invite(store, invite):
                return HTMLResponse(_render_auth_html(mode="setup", error="Неверный или уже использованный инвайт-код.", values=values, can_register=has_users, need_invite=True), status_code=403)
        if auth_store.user_by_email(clean_email) is not None:
            return HTMLResponse(_render_auth_html(mode="setup", error="Эта почта уже зарегистрирована — войдите.", values=values, can_register=has_users), status_code=409)
        user = auth_store.create_user(clean_email, clean_name, hash_password(password))
        token = auth_store.open_session(user["id"])
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=SESSION_TTL, secure=_is_secure(request))
        return resp

    @app.get("/auth/login", response_class=HTMLResponse)
    def login_page(request: Request):
        if current_user(request) is not None:
            return RedirectResponse("/", status_code=303)
        if auth_store.user_count() == 0:
            return RedirectResponse("/auth/setup", status_code=303)
        return HTMLResponse(_render_auth_html(mode="login", can_register=bool(allow_register)))

    @app.post("/auth/login")
    def login_submit(
        request: Request,
        email: str = Form(""),
        password: str = Form(""),
    ):
        values = {"email": email}
        if not same_origin(request):
            return HTMLResponse(_render_auth_html(mode="login", error="Запрос с чужого адреса отклонён.", values=values), status_code=403)
        user = auth_store.user_by_email(email)
        if user is None or not verify_password(password, user["pw_hash"]):
            return HTMLResponse(
                _render_auth_html(
                    mode="login",
                    error="Почта или пароль не подошли.",
                    values=values,
                    can_register=bool(allow_register),
                ),
                status_code=401,
            )
        token = auth_store.open_session(user["id"])
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=SESSION_TTL, secure=_is_secure(request))
        return resp

    @app.post("/auth/logout")
    def logout_submit(request: Request):
        if not same_origin(request):
            return JSONResponse({"detail": {"code": "foreign_origin", "message": "Запрос с чужого адреса отклонён."}}, status_code=403)
        auth_store.close_session(request.cookies.get(COOKIE))
        resp = RedirectResponse("/auth/login", status_code=303)
        resp.delete_cookie(COOKIE)
        return resp

    return auth_store
