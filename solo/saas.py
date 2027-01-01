"""Multi-user SaaS core: ownership/IDOR isolation, quotas, BYOK encryption, invites, admin & chronicle sharing.

Designed to be strictly additive and backwards-compatible:
  - When SOLO_WEB_AUTH=0 (e.g. SOLO_TEST=1 unit tests), guards pass through transparently.
  - When SOLO_WEB_AUTH=1 (production), every campaign, asset owner, PDF, SSE stream, and
    chronicle export is strictly scoped to user_id (or is_admin=1).
  - Never modifies vendor/nat20/ or destructive schema columns.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from contextvars import ContextVar
import httpx
from cryptography.fernet import Fernet, InvalidToken

BYOK_OVERRIDE: ContextVar[tuple[str, str] | None] = ContextVar('solo_byok_override', default=None)


class QuotaExceededError(RuntimeError):
    """Raised when a user hits their daily/trial turn or image generation quota."""


class ForbiddenError(PermissionError):
    """Raised when a user attempts to access another user's campaign/asset/admin route."""


_DEFAULT_SETTINGS = {
    'allow_register': '0',
    'invite_only': '1',
    'default_daily_turns': '60',
    'default_daily_images': '3',
}


def _today() -> str:
    return time.strftime('%Y-%m-%d', time.gmtime())


def _fernet_for(store) -> Fernet:
    """Load or create a persistent Fernet key outside git under runtime/.../cloud-secrets/."""
    env_key = os.environ.get('SOLO_BYOK_SECRET', '').strip()
    if env_key:
        digest = hashlib.sha256(env_key.encode('utf-8')).digest()
        return Fernet(base64.urlsafe_b64encode(digest))
    sec_dir = store.path.parent / 'cloud-secrets'
    sec_dir.mkdir(parents=True, exist_ok=True)
    key_path = sec_dir / 'saas_byok.key'
    if key_path.is_file():
        key = key_path.read_bytes().strip()
        if len(key) >= 32:
            return Fernet(key)
    key = Fernet.generate_key()
    key_path.write_bytes(key)
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return Fernet(key)


def ensure_saas_schema(store) -> None:
    """Idempotent additive migration for multi-user SaaS tables & campaigns.user_id."""
    with store.connection(True) as db:
        cols = {r['name'] for r in db.execute('PRAGMA table_info(campaigns)').fetchall()}
        if 'user_id' not in cols:
            db.execute('ALTER TABLE campaigns ADD COLUMN user_id INTEGER')
        db.execute('CREATE INDEX IF NOT EXISTS idx_campaigns_user_id ON campaigns(user_id)')
        # Assign legacy single-owner campaigns to user_id=1 so the owner loses nothing
        db.execute('UPDATE campaigns SET user_id=1 WHERE user_id IS NULL')

        db.executescript("""
            CREATE TABLE IF NOT EXISTS asset_owners(
                owner_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_asset_owners_user ON asset_owners(user_id);

            CREATE TABLE IF NOT EXISTS user_quotas(
                user_id INTEGER PRIMARY KEY,
                turn_limit INTEGER NOT NULL DEFAULT 60,
                image_limit INTEGER NOT NULL DEFAULT 3,
                bonus_turns INTEGER NOT NULL DEFAULT 0,
                bonus_images INTEGER NOT NULL DEFAULT 0,
                is_admin INTEGER NOT NULL DEFAULT 0,
                is_blocked INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_usage(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                kind TEXT NOT NULL,
                amount INTEGER NOT NULL DEFAULT 1,
                cost_rub REAL NOT NULL DEFAULT 0,
                using_byok INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_user_usage_lookup ON user_usage(user_id, day, kind);

            CREATE TABLE IF NOT EXISTS user_byok(
                user_id INTEGER PRIMARY KEY,
                base_url TEXT NOT NULL,
                api_key_enc TEXT NOT NULL,
                key_hint TEXT NOT NULL,
                verified_at REAL,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS saas_settings(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS saas_invites(
                code TEXT PRIMARY KEY,
                max_uses INTEGER NOT NULL DEFAULT 1,
                used INTEGER NOT NULL DEFAULT 0,
                note TEXT NOT NULL DEFAULT '',
                created_by INTEGER,
                created REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS shared_chronicles(
                token TEXT PRIMARY KEY,
                campaign_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                html_snapshot TEXT NOT NULL,
                created REAL NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_shared_campaign ON shared_chronicles(campaign_id);
        """)

        for k, v in _DEFAULT_SETTINGS.items():
            db.execute('INSERT OR IGNORE INTO saas_settings(key,value) VALUES(?,?)', (k, v))

        # Ensure initial owner (user_id=1) is admin with unlimited quotas
        db.execute(
            """INSERT OR IGNORE INTO user_quotas(user_id,turn_limit,image_limit,bonus_turns,bonus_images,is_admin,is_blocked,updated_at)
               VALUES(1,-1,-1,0,0,1,0,?)""",
            (time.time(),),
        )


def ensure_user_quota_row(store, user_id: int) -> dict[str, Any]:
    uid = int(user_id)
    with store.connection(True) as db:
        row = db.execute('SELECT * FROM user_quotas WHERE user_id=?', (uid,)).fetchone()
        if not row:
            settings = _read_settings_db(db)
            is_admin = 1 if uid == 1 else 0
            tlim = -1 if is_admin else int(settings.get('default_daily_turns') or 60)
            ilim = -1 if is_admin else int(settings.get('default_daily_images') or 3)
            db.execute(
                """INSERT INTO user_quotas(user_id,turn_limit,image_limit,bonus_turns,bonus_images,is_admin,is_blocked,updated_at)
                   VALUES(?,?,?,0,0,?,0,?)""",
                (uid, tlim, ilim, is_admin, time.time()),
            )
            row = db.execute('SELECT * FROM user_quotas WHERE user_id=?', (uid,)).fetchone()
        return dict(row)


def is_admin_user(store, user: dict | None) -> bool:
    if not user or not user.get('id'):
        return False
    row = ensure_user_quota_row(store, int(user['id']))
    return bool(row.get('is_admin'))


def bind_campaign_owner(store, campaign_id: str, user_id: int | None) -> None:
    if user_id is None:
        return
    with store.connection(True) as db:
        db.execute('UPDATE campaigns SET user_id=? WHERE id=?', (int(user_id), campaign_id))


def bind_asset_owner(store, owner_id: str, user_id: int | None) -> None:
    if user_id is None or not owner_id:
        return
    with store.connection(True) as db:
        db.execute(
            'INSERT OR IGNORE INTO asset_owners(owner_id,user_id,created) VALUES(?,?,?)',
            (str(owner_id), int(user_id), time.time()),
        )


def list_campaigns_for_user(store, user: dict | None) -> list[dict[str, Any]]:
    if user is None:
        return store.list_campaigns()
    uid = int(user['id'])
    admin = is_admin_user(store, user)
    with store.connection(False) as db:
        if admin:
            rows = db.execute(
                "SELECT id,name,version,created,user_id,case when json_extract(state,'$.nat20') is null then 'solo' else 'nat20' end as backend "
                "FROM campaigns ORDER BY created DESC"
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT id,name,version,created,user_id,case when json_extract(state,'$.nat20') is null then 'solo' else 'nat20' end as backend "
                "FROM campaigns WHERE user_id=? ORDER BY created DESC",
                (uid,),
            ).fetchall()
    return [dict(r) for r in rows]


def check_campaign_access(store, campaign_id: str, user: dict | None, *, require_owner: bool = False) -> bool:
    if user is None:
        return not require_owner
    uid = int(user['id'])
    if is_admin_user(store, user):
        return True
    with store.connection(False) as db:
        row = db.execute('SELECT user_id FROM campaigns WHERE id=?', (campaign_id,)).fetchone()
        if not row:
            return True  # Let route return canonical 404
        owner = row['user_id']
        return owner is not None and int(owner) == uid


def check_asset_access(store, owner_id: str, user: dict | None, *, require_owner: bool = False) -> bool:
    if user is None:
        return not require_owner
    uid = int(user['id'])
    if is_admin_user(store, user):
        return True
    with store.connection(False) as db:
        crow = db.execute('SELECT user_id FROM campaigns WHERE id=?', (owner_id,)).fetchone()
        if crow:
            return crow['user_id'] is not None and int(crow['user_id']) == uid
        arow = db.execute('SELECT user_id FROM asset_owners WHERE owner_id=?', (owner_id,)).fetchone()
        if arow:
            return int(arow['user_id']) == uid
        # Unclaimed draft asset id: allow only for creation flow when explicitly new
        return False


def _read_settings_db(db) -> dict[str, str]:
    out = dict(_DEFAULT_SETTINGS)
    for r in db.execute('SELECT key, value FROM saas_settings').fetchall():
        out[str(r['key'])] = str(r['value'])
    return out


def get_saas_settings(store) -> dict[str, Any]:
    with store.connection(False) as db:
        raw = _read_settings_db(db)
    return {
        'allow_register': raw.get('allow_register', '0') == '1',
        'invite_only': raw.get('invite_only', '1') == '1',
        'default_daily_turns': int(raw.get('default_daily_turns') or 60),
        'default_daily_images': int(raw.get('default_daily_images') or 3),
    }


def update_saas_settings(store, patch: dict[str, Any]) -> dict[str, Any]:
    with store.connection(True) as db:
        if 'allow_register' in patch:
            db.execute("INSERT OR REPLACE INTO saas_settings VALUES('allow_register',?)", ('1' if patch['allow_register'] else '0',))
        if 'invite_only' in patch:
            db.execute("INSERT OR REPLACE INTO saas_settings VALUES('invite_only',?)", ('1' if patch['invite_only'] else '0',))
        if 'default_daily_turns' in patch:
            val = max(-1, min(10000, int(patch['default_daily_turns'])))
            db.execute("INSERT OR REPLACE INTO saas_settings VALUES('default_daily_turns',?)", (str(val),))
        if 'default_daily_images' in patch:
            val = max(-1, min(1000, int(patch['default_daily_images'])))
            db.execute("INSERT OR REPLACE INTO saas_settings VALUES('default_daily_images',?)", (str(val),))
    return get_saas_settings(store)


def create_invite(store, *, max_uses: int = 1, note: str = '', created_by: int | None = None) -> dict[str, Any]:
    code = 'SR-' + secrets.token_urlsafe(6).replace('-', '').replace('_', '').upper()[:8]
    max_u = max(1, min(500, int(max_uses or 1)))
    clean_note = str(note or '').strip()[:120]
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO saas_invites(code,max_uses,used,note,created_by,created) VALUES(?,?,0,?,?,?)',
            (code, max_u, clean_note, created_by, time.time()),
        )
    return {'code': code, 'max_uses': max_u, 'used': 0, 'note': clean_note}


def list_invites(store) -> list[dict[str, Any]]:
    with store.connection(False) as db:
        rows = db.execute('SELECT code,max_uses,used,note,created FROM saas_invites ORDER BY created DESC LIMIT 100').fetchall()
    return [dict(r) for r in rows]


def delete_invite(store, code: str) -> bool:
    with store.connection(True) as db:
        cur = db.execute('DELETE FROM saas_invites WHERE code=?', (str(code or '').strip().upper(),))
        return cur.rowcount > 0


def consume_invite(store, code: str) -> bool:
    clean = str(code or '').strip().upper()
    if not clean:
        return False
    con = sqlite3.connect(store.path, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute('BEGIN IMMEDIATE')
        row = con.execute('SELECT max_uses, used FROM saas_invites WHERE code=?', (clean,)).fetchone()
        if not row or int(row['used']) >= int(row['max_uses']):
            con.rollback()
            return False
        con.execute('UPDATE saas_invites SET used=used+1 WHERE code=?', (clean,))
        con.commit()
        return True
    finally:
        con.close()


async def probe_byok_key(base_url: str, api_key: str) -> None:
    """Verify that the user's BYOK key is accepted by the provider before disabling platform quotas."""
    clean_url = str(base_url or 'https://routerai.ru/api/v1').strip().rstrip('/')
    clean_key = str(api_key or '').strip()
    if len(clean_key) < 12:
        raise ValueError('Введите корректный API-ключ (не короче 12 символов).')
    if not clean_url.startswith(('https://', 'http://localhost', 'http://127.0.0.1')):
        raise ValueError('Адрес провайдера должен начинаться с https://.')
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(
                f'{clean_url}/key',
                headers={'Authorization': f'Bearer {clean_key}'},
            )
            if r.status_code == 404:
                r = await client.post(
                    f'{clean_url}/chat/completions',
                    headers={'Authorization': f'Bearer {clean_key}', 'Content-Type': 'application/json'},
                    json={'model': 'deepseek/deepseek-v4.1-flash-1214', 'messages': [{'role': 'user', 'content': 'ping'}], 'max_tokens': 1},
                )
        if r.status_code in (401, 403):
            raise ValueError('Провайдер отклонил ключ (HTTP 401/403). Проверьте API-ключ и попробуйте снова.')
        if r.status_code >= 400:
            raise ValueError(f'Не удалось подтвердить ключ у провайдера (HTTP {r.status_code}).')
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f'Не удалось связаться с провайдером для проверки ключа: {exc}') from exc


def save_user_byok(store, user_id: int, *, api_key: str, base_url: str = 'https://routerai.ru/api/v1', verified: bool = False) -> dict[str, Any]:
    clean_key = str(api_key or '').strip()
    if len(clean_key) < 12 or len(clean_key) > 300:
        raise ValueError('Введите корректный API-ключ (не короче 12 символов).')
    clean_url = str(base_url or 'https://routerai.ru/api/v1').strip().rstrip('/')
    if not clean_url.startswith(('https://', 'http://localhost', 'http://127.0.0.1')):
        raise ValueError('Адрес провайдера должен начинаться с https://.')
    token = _fernet_for(store).encrypt(clean_key.encode('utf-8')).decode('ascii')
    hint = clean_key[:5] + '…' + clean_key[-4:]
    with store.connection(True) as db:
        db.execute(
            """INSERT OR REPLACE INTO user_byok(user_id,base_url,api_key_enc,key_hint,verified_at,updated_at)
               VALUES(?,?,?,?,?,?)""",
            (int(user_id), clean_url, token, hint, time.time() if verified else None, time.time()),
        )
    return {'configured': True, 'base_url': clean_url, 'key_hint': hint}


def get_user_byok_masked(store, user_id: int) -> dict[str, Any]:
    with store.connection(False) as db:
        row = db.execute('SELECT base_url,key_hint,verified_at,updated_at FROM user_byok WHERE user_id=?', (int(user_id),)).fetchone()
    if not row:
        return {'configured': False, 'base_url': 'https://routerai.ru/api/v1', 'key_hint': ''}
    return {
        'configured': True,
        'base_url': str(row['base_url']),
        'key_hint': str(row['key_hint']),
        'verified_at': row['verified_at'],
    }


def get_user_byok_decrypted(store, user_id: int) -> tuple[str, str] | None:
    with store.connection(False) as db:
        row = db.execute('SELECT base_url,api_key_enc FROM user_byok WHERE user_id=?', (int(user_id),)).fetchone()
    if not row:
        return None
    try:
        raw = _fernet_for(store).decrypt(str(row['api_key_enc']).encode('ascii')).decode('utf-8')
        return str(row['base_url']), raw
    except InvalidToken:
        return None


def delete_user_byok(store, user_id: int) -> bool:
    with store.connection(True) as db:
        cur = db.execute('DELETE FROM user_byok WHERE user_id=?', (int(user_id),))
        return cur.rowcount > 0


def get_user_quota_summary(store, user_id: int) -> dict[str, Any]:
    q = ensure_user_quota_row(store, user_id)
    day = _today()
    with store.connection(False) as db:
        tu = db.execute(
            "SELECT COALESCE(SUM(amount),0) AS cnt, COALESCE(SUM(cost_rub),0) AS cost FROM user_usage WHERE user_id=? AND day=? AND kind='turn'",
            (int(user_id), day),
        ).fetchone()
        iu = db.execute(
            "SELECT COALESCE(SUM(amount),0) AS cnt, COALESCE(SUM(cost_rub),0) AS cost FROM user_usage WHERE user_id=? AND day=? AND kind='image'",
            (int(user_id), day),
        ).fetchone()
        total_cost = db.execute(
            'SELECT COALESCE(SUM(cost_rub),0) FROM user_usage WHERE user_id=?',
            (int(user_id),),
        ).fetchone()[0]
    byok = get_user_byok_masked(store, user_id)
    t_eff = -1 if int(q['turn_limit']) < 0 else int(q['turn_limit']) + int(q['bonus_turns'])
    i_eff = -1 if int(q['image_limit']) < 0 else int(q['image_limit']) + int(q['bonus_images'])
    return {
        'is_admin': bool(q['is_admin']),
        'is_blocked': bool(q['is_blocked']),
        'day': day,
        'turns_used': int(tu['cnt'] or 0),
        'turns_limit': t_eff,
        'turns_remaining': -1 if t_eff < 0 else max(0, t_eff - int(tu['cnt'] or 0)),
        'images_used': int(iu['cnt'] or 0),
        'images_limit': i_eff,
        'images_remaining': -1 if i_eff < 0 else max(0, i_eff - int(iu['cnt'] or 0)),
        'today_cost_rub': round(float(tu['cost'] or 0) + float(iu['cost'] or 0), 3),
        'total_cost_rub': round(float(total_cost or 0), 3),
        'bonus_turns': int(q['bonus_turns']),
        'bonus_images': int(q['bonus_images']),
        'byok': byok,
    }


def check_and_consume_quota(
    store,
    user_id: int | None,
    kind: str = 'turn',
    *,
    amount: int = 1,
    cost_rub: float = 0.0,
) -> dict[str, Any]:
    """Atomically verify & record one turn or image generation for a user."""
    if user_id is None:
        return {'allowed': True, 'using_byok': False}
    uid = int(user_id)
    q = ensure_user_quota_row(store, uid)
    if q.get('is_blocked'):
        raise QuotaExceededError('Ваш аккаунт временно ограничен администратором.')
    using_byok = get_user_byok_decrypted(store, uid) is not None
    day = _today()
    amt = max(1, int(amount))

    con = sqlite3.connect(store.path, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.execute('BEGIN IMMEDIATE')
        qrow = con.execute('SELECT * FROM user_quotas WHERE user_id=?', (uid,)).fetchone()
        if kind == 'image':
            base_lim = int(qrow['image_limit'])
            bonus = int(qrow['bonus_images'])
        else:
            base_lim = int(qrow['turn_limit'])
            bonus = int(qrow['bonus_turns'])
        eff_lim = -1 if base_lim < 0 else base_lim + bonus
        used = int(con.execute(
            'SELECT COALESCE(SUM(amount),0) FROM user_usage WHERE user_id=? AND day=? AND kind=?',
            (uid, day, kind),
        ).fetchone()[0] or 0)

        if not using_byok and eff_lim >= 0 and (used + amt) > eff_lim:
            con.rollback()
            label = 'генераций изображений' if kind == 'image' else 'игровых ходов'
            raise QuotaExceededError(
                f'Исчерпан дневной лимит {label} ({used}/{eff_lim}). Подключите свой API-ключ (BYOK) в разделе «Аккаунт» или запросите бонус.'
            )
        con.execute(
            'INSERT INTO user_usage(user_id,day,kind,amount,cost_rub,using_byok,created) VALUES(?,?,?,?,?,?,?)',
            (uid, day, kind, amt, float(cost_rub or 0.0), 1 if using_byok else 0, time.time()),
        )
        con.commit()
        return {'allowed': True, 'using_byok': using_byok, 'used': used + amt, 'limit': eff_lim}
    finally:
        con.close()


def admin_update_user_quota(store, target_user_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    uid = int(target_user_id)
    ensure_user_quota_row(store, uid)
    with store.connection(True) as db:
        if 'turn_limit' in patch:
            db.execute('UPDATE user_quotas SET turn_limit=?, updated_at=? WHERE user_id=?', (int(patch['turn_limit']), time.time(), uid))
        if 'image_limit' in patch:
            db.execute('UPDATE user_quotas SET image_limit=?, updated_at=? WHERE user_id=?', (int(patch['image_limit']), time.time(), uid))
        if 'add_bonus_turns' in patch:
            db.execute('UPDATE user_quotas SET bonus_turns=MAX(0, bonus_turns+?), updated_at=? WHERE user_id=?', (int(patch['add_bonus_turns']), time.time(), uid))
        if 'add_bonus_images' in patch:
            db.execute('UPDATE user_quotas SET bonus_images=MAX(0, bonus_images+?), updated_at=? WHERE user_id=?', (int(patch['add_bonus_images']), time.time(), uid))
        if 'is_blocked' in patch and uid != 1:
            db.execute('UPDATE user_quotas SET is_blocked=?, updated_at=? WHERE user_id=?', (1 if patch['is_blocked'] else 0, time.time(), uid))
    return get_user_quota_summary(store, uid)


def admin_overview(store, auth_store) -> dict[str, Any]:
    users = []
    if auth_store is not None:
        with auth_store._connect() as ac:
            rows = ac.execute('SELECT id,email,name,created FROM users ORDER BY id ASC').fetchall()
        for r in rows:
            uid = int(r['id'])
            qs = get_user_quota_summary(store, uid)
            with store.connection(False) as db:
                c_cnt = db.execute('SELECT COUNT(*) FROM campaigns WHERE user_id=?', (uid,)).fetchone()[0]
            users.append({
                'id': uid,
                'email': r['email'],
                'name': r['name'],
                'created': r['created'],
                'campaigns_count': int(c_cnt or 0),
                **qs,
            })
    return {
        'settings': get_saas_settings(store),
        'invites': list_invites(store),
        'users': users,
    }


def create_shared_chronicle(store, campaign_id: str, user_id: int, title: str, html_snapshot: str) -> dict[str, Any]:
    token = secrets.token_urlsafe(12)
    with store.connection(True) as db:
        db.execute(
            'INSERT INTO shared_chronicles(token,campaign_id,user_id,title,html_snapshot,created,revoked) VALUES(?,?,?,?,?,?,0)',
            (token, campaign_id, int(user_id), str(title or 'Хроника')[:140], html_snapshot, time.time()),
        )
    return {'token': token, 'url': f'/share/{token}', 'title': str(title or 'Хроника')[:140]}


def get_shared_chronicle(store, token: str) -> dict[str, Any] | None:
    clean = re.sub(r'[^A-Za-z0-9_-]', '', str(token or ''))
    if not clean:
        return None
    with store.connection(False) as db:
        row = db.execute(
            'SELECT token,campaign_id,title,html_snapshot,created,revoked FROM shared_chronicles WHERE token=?',
            (clean,),
        ).fetchone()
    if not row or int(row['revoked']):
        return None
    return dict(row)


def list_shared_chronicles(store, campaign_id: str) -> list[dict[str, Any]]:
    with store.connection(False) as db:
        rows = db.execute(
            'SELECT token,title,created,revoked FROM shared_chronicles WHERE campaign_id=? ORDER BY created DESC LIMIT 20',
            (campaign_id,),
        ).fetchall()
    return [{'token': r['token'], 'url': f"/share/{r['token']}", 'title': r['title'], 'created': r['created'], 'revoked': bool(r['revoked'])} for r in rows]


def revoke_shared_chronicle(store, campaign_id: str, token: str) -> bool:
    with store.connection(True) as db:
        cur = db.execute(
            'UPDATE shared_chronicles SET revoked=1 WHERE campaign_id=? AND token=?',
            (campaign_id, str(token or '')),
        )
        return cur.rowcount > 0
