"""Living Campaign Director protocol, state sync, and spoiler-free FTS5 memory.

Parses hidden GM tags emitted by the narrator (strictly stripped before display
and during SSE streaming) and updates:
  - scene state (location, mood/ambient, time_of_day, weather)
  - NPC relationship graph (relation -100..+100, status, revealed facts)
  - active/completed/failed quests
  - milestone offers linked to campaign_bible acts
  - long-term public memory rows in memory_entities/memory_records/memory_fts
  - short contextual companion reaction lines

Never mutates Nat20 combat math, HP, AC, gold, inventory, or vendor/nat20/.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from typing import Any

from .storage import dump

ALLOWED_MOODS = (
    'tavern',
    'forest',
    'rain',
    'dungeon',
    'tension',
    'battle',
    'town',
    'night',
    'cave',
    'sea',
)

MOOD_LABELS_RU = {
    'tavern': 'Таверна и очаг',
    'forest': 'Лес и тракт',
    'rain': 'Дождь и буря',
    'dungeon': 'Подземелье',
    'tension': 'Тревога',
    'battle': 'Бой',
    'town': 'Город и рынок',
    'night': 'Ночь и костёр',
    'cave': 'Пещера',
    'sea': 'Море и берег',
}

DIRECTOR_TAG_NAMES = (
    'NPC_REL',
    'NPC_FACT',
    'QUEST',
    'MILESTONE',
    'SET_SCENE',
    'MEMORY',
    'COMPANION_REACT',
    'OPEN_SHOP',
    'CLOSE_SHOP',
    'GOLD',
)

_DIRECTOR_TAG_RE = re.compile(
    r'\[\[(' + '|'.join(DIRECTOR_TAG_NAMES) + r'):([^\]]{1,420})\]\]',
    re.IGNORECASE,
)

_SHOW_ASSET_RE = re.compile(r'\[\[SHOW_ASSET:([a-zA-Z0-9_-]{2,64})\]\]')

_ALL_KNOWN_OR_PARTIAL_TAIL_RE = re.compile(
    r'\[\[(?:SHOW_ASSET|' + '|'.join(DIRECTOR_TAG_NAMES) + r')(?::[^\]]*)?\]?$',
    re.IGNORECASE,
)

_ALL_KNOWN_TAG_OR_BROKEN_RE = re.compile(
    r'\[\[(?:' + '|'.join(DIRECTOR_TAG_NAMES) + r'):[^\]]{0,420}\]?\]?',
    re.IGNORECASE,
)

_PARTIAL_BRACKET_RE = re.compile(r'\[\[(?:[A-Za-z_]{0,20})$')

_LIMITS = {
    'npc_rel': 3,
    'npc_fact': 2,
    'quests': 2,
    'milestones': 1,
    'scenes': 1,
    'memories': 2,
    'companion_react': 1,
}

_ALLOWED_QUEST_STATUS = {'active', 'done', 'failed'}
_ALLOWED_NPC_STATUS = ('жив', 'ранен', 'союзник', 'враг', 'исчез', 'пленён', 'погиб', 'нейтрален')


def _slug(value: str, fallback: str = 'item') -> str:
    raw = str(value or '').strip().lower()
    raw = re.sub(r'[^\wа-яё-]+', '-', raw, flags=re.UNICODE)
    raw = re.sub(r'-{2,}', '-', raw).strip('-_')
    if not raw:
        raw = fallback + '-' + hashlib.sha1(str(value).encode('utf-8', 'ignore')).hexdigest()[:6]
    return raw[:64]


def _clean_text(value: Any, max_len: int = 220) -> str:
    s = re.sub(r'[\r\n\t]+', ' ', str(value or '')).strip()
    s = re.sub(r'\s{2,}', ' ', s)
    s = s.replace('[[', '').replace(']]', '')
    return s[:max_len]


def attitude_label_ru(relation: int) -> str:
    r = int(relation or 0)
    if r >= 60:
        return 'союзник'
    if r >= 25:
        return 'дружелюбен'
    if r <= -60:
        return 'враждебен'
    if r <= -25:
        return 'насторожен'
    return 'нейтрален'


def strip_director_tags(
    text: str,
    *,
    drop_show_asset: bool = False,
    drop_incomplete: bool = True,
) -> str:
    """Remove hidden director directives from text, optionally preserving [[SHOW_ASSET:id]]."""
    out = str(text or '')
    if not out:
        return ''
    out = _DIRECTOR_TAG_RE.sub('', out)
    out = _ALL_KNOWN_TAG_OR_BROKEN_RE.sub('', out)
    if drop_show_asset:
        out = _SHOW_ASSET_RE.sub('', out)
        out = re.sub(r'\[\[SHOW_ASSET:[a-zA-Z0-9_-]{0,64}\]?\]?', '', out)
    if drop_incomplete:
        out = _ALL_KNOWN_OR_PARTIAL_TAIL_RE.sub('', out)
    # Clean dangling empty lines caused by stripped trailing tags
    out = re.sub(r'[ \t]+\n', '\n', out)
    out = re.sub(r'\n{3,}', '\n\n', out)
    return out.strip()


class DirectorStreamSanitizer:
    """Stateful chunk filter preventing hidden [[TAG:...]] flashes during SSE streaming."""

    def __init__(self, *, drop_show_asset: bool = True) -> None:
        self._drop_show_asset = drop_show_asset
        self._buf = ''

    def reset(self) -> None:
        self._buf = ''

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ''
        self._buf += chunk
        out_parts: list[str] = []
        while self._buf:
            idx = self._buf.find('[[')
            if idx == -1:
                # Hold a lone trailing '[' in case the next chunk starts with '['
                if self._buf.endswith('['):
                    out_parts.append(self._buf[:-1])
                    self._buf = '['
                else:
                    out_parts.append(self._buf)
                    self._buf = ''
                break
            if idx > 0:
                out_parts.append(self._buf[:idx])
                self._buf = self._buf[idx:]
            end = self._buf.find(']]')
            if end == -1:
                # If the buffered candidate is absurdly long or has a newline inside, flush to avoid stalling
                if len(self._buf) > 460 or '\n' in self._buf[:40]:
                    out_parts.append(self._buf[:2])
                    self._buf = self._buf[2:]
                    continue
                break
            token = self._buf[: end + 2]
            self._buf = self._buf[end + 2 :]
            if _DIRECTOR_TAG_RE.fullmatch(token):
                continue
            if self._drop_show_asset and _SHOW_ASSET_RE.fullmatch(token):
                continue
            out_parts.append(token)
        return ''.join(out_parts)

    def flush(self) -> str:
        if not self._buf:
            return ''
        tail = strip_director_tags(
            self._buf,
            drop_show_asset=self._drop_show_asset,
            drop_incomplete=True,
        )
        self._buf = ''
        return tail


def extract_director_directives(text: str) -> tuple[str, dict[str, Any]]:
    """Extract validated hidden directives from narrator output and return clean text.

    [[SHOW_ASSET:id]] is preserved in clean_text so the existing handout card renderer keeps working.
    """
    directives: dict[str, Any] = {
        'npc_rel': [],
        'npc_fact': [],
        'quests': [],
        'milestones': [],
        'scenes': [],
        'memories': [],
        'companion_react': [],
        'shop_events': [],
        'gold': [],
    }
    raw = str(text or '')
    if not raw or '[[' not in raw:
        return raw.strip(), directives

    for match in _DIRECTOR_TAG_RE.finditer(raw):
        tag = match.group(1).upper()
        body = match.group(2).strip()
        parts = [p.strip() for p in body.split('|')]
        if tag == 'NPC_REL' and len(directives['npc_rel']) < _LIMITS['npc_rel'] and len(parts) >= 2:
            npc_ref = _clean_text(parts[0], 80)
            try:
                delta = int(str(parts[1]).replace('−', '-').replace('+', '').strip())
            except ValueError:
                continue
            delta = max(-25, min(25, delta))
            reason = _clean_text(parts[2] if len(parts) >= 3 else '', 180)
            if npc_ref and delta != 0:
                directives['npc_rel'].append({'npc': npc_ref, 'delta': delta, 'reason': reason})
        elif tag == 'NPC_FACT' and len(directives['npc_fact']) < _LIMITS['npc_fact'] and len(parts) >= 2:
            npc_ref = _clean_text(parts[0], 80)
            if len(parts) >= 3:
                status_raw = _clean_text(parts[1], 32).lower()
                fact = _clean_text('|'.join(parts[2:]), 220)
            else:
                status_raw = ''
                fact = _clean_text(parts[1], 220)
            status = status_raw if status_raw in _ALLOWED_NPC_STATUS else ''
            if npc_ref and (fact or status):
                directives['npc_fact'].append({'npc': npc_ref, 'status': status, 'fact': fact})
        elif tag == 'QUEST' and len(directives['quests']) < _LIMITS['quests'] and len(parts) >= 3:
            qid = _slug(parts[0], 'quest')
            qstatus = parts[1].strip().lower()
            if qstatus in ('completed', 'complete', 'выполнен', 'завершён', 'завершен'):
                qstatus = 'done'
            elif qstatus in ('fail', 'провален'):
                qstatus = 'failed'
            elif qstatus in ('open', 'new', 'updated', 'активен', 'обновлён'):
                qstatus = 'active'
            if qstatus not in _ALLOWED_QUEST_STATUS:
                continue
            title = _clean_text(parts[2], 140)
            note = _clean_text(parts[3] if len(parts) >= 4 else '', 240)
            if title:
                directives['quests'].append({'id': qid, 'status': qstatus, 'title': title, 'note': note})
        elif tag == 'MILESTONE' and len(directives['milestones']) < _LIMITS['milestones'] and len(parts) >= 1:
            act_id = _clean_text(parts[0], 80)
            reason = _clean_text(parts[1] if len(parts) >= 2 else parts[0], 200)
            if act_id:
                directives['milestones'].append({'act_id': _slug(act_id, 'act'), 'label': act_id, 'reason': reason})
        elif tag == 'SET_SCENE' and len(directives['scenes']) < _LIMITS['scenes'] and len(parts) >= 1:
            location = _clean_text(parts[0], 120)
            mood_raw = _clean_text(parts[1] if len(parts) >= 2 else '', 32).lower()
            mood = mood_raw if mood_raw in ALLOWED_MOODS else ''
            time_of_day = _clean_text(parts[2] if len(parts) >= 3 else '', 48)
            weather = _clean_text(parts[3] if len(parts) >= 4 else '', 64)
            if location or mood or time_of_day or weather:
                directives['scenes'].append({
                    'location': location,
                    'mood': mood,
                    'time_of_day': time_of_day,
                    'weather': weather,
                })
        elif tag == 'MEMORY' and len(directives['memories']) < _LIMITS['memories'] and len(parts) >= 2:
            entity = _clean_text(parts[0], 80)
            summary = _clean_text('|'.join(parts[1:]), 280)
            if entity and summary:
                directives['memories'].append({'entity': entity, 'summary': summary})
        elif tag == 'COMPANION_REACT' and len(directives['companion_react']) < _LIMITS['companion_react'] and len(parts) >= 2:
            cname = _clean_text(parts[0], 80)
            ctext = _clean_text('|'.join(parts[1:]), 260)
            if cname and ctext:
                directives['companion_react'].append({'name': cname, 'text': ctext})
        elif tag == 'OPEN_SHOP' and len(directives['shop_events']) < 1:
            mname = _clean_text(parts[0], 80) or 'Торговец'
            directives['shop_events'].append({'open': True, 'merchant': mname})
        elif tag == 'GOLD' and len(directives['gold']) < 2 and len(parts) >= 1:
            m_g = re.match(r'^([+-]?\d+)', parts[0].strip())
            if m_g:
                delta_gp = max(-5000, min(5000, int(m_g.group(1))))
                if delta_gp != 0:
                    directives['gold'].append({'delta': delta_gp, 'reason': (parts[1].strip()[:140] if len(parts) >= 2 else '')})
        elif tag == 'CLOSE_SHOP' and len(directives['shop_events']) < 1:
            directives['shop_events'].append({'open': False, 'merchant': ''})

    clean = strip_director_tags(raw, drop_show_asset=False, drop_incomplete=True)
    return clean, directives


def has_any_directives(directives: dict[str, Any] | None) -> bool:
    if not isinstance(directives, dict):
        return False
    return any(bool(directives.get(k)) for k in (
        'npc_rel', 'npc_fact', 'quests', 'milestones', 'scenes', 'memories', 'companion_react', 'shop_events',
    ))


def detect_mood_from_scene(
    location: str = '',
    text: str = '',
    weather: str = '',
    *,
    in_combat: bool = False,
) -> str:
    if in_combat:
        return 'battle'
    blob = f'{location} {weather} {text}'.lower()
    if any(w in blob for w in ('дожд', 'ливень', 'гроз', 'шторм', 'метель', 'rain', 'storm')):
        return 'rain'
    if any(w in blob for w in ('таверн', 'трактир', 'корчм', 'очаг', 'камин', 'кабак', 'постоял', 'tavern', 'inn')):
        return 'tavern'
    if any(w in blob for w in ('пещер', 'грот', 'шахт', 'берлог', 'cave')):
        return 'cave'
    if any(w in blob for w in ('подземель', 'склеп', 'катакомб', 'темниц', 'тюрьм', 'башн', 'руин', 'крипт', 'dungeon', 'crypt')):
        return 'dungeon'
    if any(w in blob for w in ('мор', 'порт', 'гаван', 'корабл', 'остров', 'берег', 'маяк', 'sea', 'coast', 'harbor')):
        return 'sea'
    if any(w in blob for w in ('лес', 'чащ', 'рощ', 'болот', 'троп', 'тракт', 'дорог', 'перевал', 'forest', 'road')):
        return 'forest'
    if any(w in blob for w in ('ноч', 'полноч', 'костёр', 'костер', 'лагер', 'привал', 'лун', 'night', 'camp')):
        return 'night'
    if any(w in blob for w in ('город', 'рынок', 'площад', 'улиц', 'лавк', 'кузниц', 'храм', 'дворец', 'деревн', 'town', 'city', 'village')):
        return 'town'
    if any(w in blob for w in ('тревог', 'засад', 'шепот', 'шёпот', 'тень', 'опасн', 'кровь', 'tension')):
        return 'tension'
    return 'town'


def ensure_director_state(st: dict[str, Any]) -> dict[str, Any]:
    d = st.get('director')
    if not isinstance(d, dict):
        d = {}
        st['director'] = d
    d.setdefault('scene', {
        'location': '',
        'mood': '',
        'time_of_day': '',
        'weather': '',
        'backdrop_url': '',
        'backdrop_key': '',
        'updated_turn': 0,
    })
    if not isinstance(d.get('npcs'), dict):
        d['npcs'] = {}
    if not isinstance(d.get('quests'), dict):
        d['quests'] = {}
    if not isinstance(d.get('acts_done'), list):
        d['acts_done'] = []
    if not isinstance(d.get('backdrops_cache'), dict):
        d['backdrops_cache'] = {}
    if not isinstance(d.get('recent_changes'), list):
        d['recent_changes'] = []
    if not isinstance(d.get('last_recap'), dict):
        d['last_recap'] = {'version': 0, 'text': '', 'generated_at': 0}
    if not isinstance(st.get('director_settings'), dict):
        st['director_settings'] = {'auto_visuals': False, 'ambient_volume': 0.35}
    return d


def get_director_settings(st: dict[str, Any]) -> dict[str, Any]:
    raw = st.get('director_settings') if isinstance(st.get('director_settings'), dict) else {}
    auto_v = raw.get('auto_visuals')
    if auto_v is None:
        auto_v = False
    try:
        vol = float(raw.get('ambient_volume', 0.35))
    except (TypeError, ValueError):
        vol = 0.35
    vol = max(0.0, min(1.0, vol))
    return {'auto_visuals': bool(auto_v), 'ambient_volume': round(vol, 2)}


def _find_or_create_npc(d: dict[str, Any], npc_ref: str, st: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    ref_norm = npc_ref.strip().lower()
    npcs: dict[str, Any] = d['npcs']
    # Match existing by key or name or token overlap
    for k, rec in npcs.items():
        if not isinstance(rec, dict):
            continue
        if k.lower() == ref_norm or str(rec.get('name') or '').strip().lower() == ref_norm:
            return k, rec
    for k, rec in npcs.items():
        if not isinstance(rec, dict):
            continue
        nm = str(rec.get('name') or '').strip().lower()
        if len(ref_norm) >= 4 and (ref_norm in nm or nm in ref_norm):
            return k, rec

    # Try enriching role/name from campaign_bible or state.npc without leaking private facts
    resolved_name = npc_ref.strip()
    role = ''
    portrait_url = ''
    bible = st.get('campaign_bible') if isinstance(st.get('campaign_bible'), dict) else {}
    for bn in (bible.get('npcs') or []):
        if not isinstance(bn, dict):
            continue
        bname = str(bn.get('name') or '').strip()
        bid = str(bn.get('id') or '').strip()
        if ref_norm in (bname.lower(), bid.lower()) or (len(ref_norm) >= 4 and ref_norm in bname.lower()):
            resolved_name = bname or resolved_name
            role = _clean_text(bn.get('role') or '', 80)
            break
    for sn in (st.get('npc') or []):
        if not isinstance(sn, dict):
            continue
        sname = str(sn.get('name') or '').strip()
        sid = str(sn.get('id') or '').strip()
        if ref_norm in (sname.lower(), sid.lower()):
            resolved_name = sname or resolved_name
            role = role or _clean_text(sn.get('role') or '', 80)
            break

    key = _slug(resolved_name, 'npc')
    # Avoid colliding with another unrelated NPC slug
    if key in npcs and str(npcs[key].get('name') or '').strip().lower() != resolved_name.lower():
        key = key + '-' + hashlib.sha1(resolved_name.encode('utf-8')).hexdigest()[:4]
    rec = {
        'id': key,
        'name': resolved_name[:80],
        'role': role,
        'relation': 0,
        'status': 'жив',
        'facts': [],
        'portrait_url': portrait_url,
        'location': _clean_text(d['scene'].get('location') or st.get('location') or '', 120),
        'last_reason': '',
        'updated_turn': 0,
    }
    npcs[key] = rec
    return key, rec


def _ensure_entity_row(db, campaign_id: str, kind: str, name: str, identity: str | None = None) -> str:
    ident = _slug(identity or name, kind)
    row = db.execute(
        'SELECT id FROM memory_entities WHERE campaign=? AND kind=? AND identity=?',
        (campaign_id, kind, ident),
    ).fetchone()
    if row:
        return str(row['id'])
    eid = 'dir-' + secrets.token_hex(8)
    db.execute(
        'INSERT INTO memory_entities(id,campaign,kind,identity,name,aliases,source_ref) VALUES(?,?,?,?,?,?,?)',
        (eid, campaign_id, kind, ident, _clean_text(name, 100), '[]', 'director'),
    )
    return eid


def save_director_memory(
    db,
    campaign_id: str,
    *,
    entity_name: str,
    summary: str,
    location: str = '',
    event_id: str | None = None,
    game_minutes: int = 0,
    scope: str = 'public',
    kind: str = 'director_fact',
    importance: int = 7,
) -> dict[str, Any] | None:
    """Persist a concise spoiler-safe memory into memory_records + memory_fts."""
    clean_sum = _clean_text(summary, 280)
    clean_ent = _clean_text(entity_name, 80) or 'Событие'
    if not clean_sum:
        return None
    full_text = f'{clean_ent}: {clean_sum}' if clean_ent.lower() not in clean_sum.lower() else clean_sum
    digest = hashlib.sha256(f'{campaign_id}:{kind}:{full_text.lower()}'.encode('utf-8')).hexdigest()[:20]
    rkey = f'dir:{digest}'
    existing = db.execute('SELECT id FROM memory_records WHERE record_key=?', (rkey,)).fetchone()
    if existing:
        return None

    loc_id = _ensure_entity_row(db, campaign_id, 'location', location or 'Мир')
    subj_id = _ensure_entity_row(db, campaign_id, 'npc', clean_ent)
    hero_id = _ensure_entity_row(db, campaign_id, 'hero', 'Герой', identity='hero')

    # Guard event_id FK existence
    safe_event_id = None
    if event_id:
        er = db.execute('SELECT id FROM events WHERE id=? AND campaign=?', (event_id, campaign_id)).fetchone()
        if er:
            safe_event_id = str(er['id'])

    cur = db.execute(
        """INSERT INTO memory_records(
               record_key, campaign, event_id, kind, provenance, truth, scope,
               location_id, content, importance, game_minutes, source_ref, created
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            rkey,
            campaign_id,
            safe_event_id,
            kind,
            'director',
            'fact',
            scope,
            loc_id,
            full_text,
            int(max(1, min(10, importance))),
            int(game_minutes or 0),
            'director_tag',
            time.time(),
        ),
    )
    rid = int(cur.lastrowid)
    db.execute('INSERT OR IGNORE INTO memory_access(record_id,entity_id) VALUES(?,?)', (rid, hero_id))
    db.execute('INSERT OR IGNORE INTO memory_subjects(record_id,entity_id) VALUES(?,?)', (rid, subj_id))
    try:
        db.execute('INSERT INTO memory_fts(rowid,content) VALUES(?,?)', (rid, full_text))
    except Exception:
        pass
    return {'id': rid, 'key': rkey, 'content': full_text}


def retrieve_director_memories(
    store,
    campaign_id: str,
    *,
    query: str = '',
    location: str = '',
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Retrieve strictly public, spoiler-free long-term memories using FTS5 + recency/importance."""
    tokens = [
        t for t in re.findall(r'[\wа-яё]{3,}', f'{location} {query}'.lower(), flags=re.UNICODE)
        if t not in ('как', 'что', 'где', 'это', 'его', 'она', 'они', 'для', 'или', 'при', 'под', 'над', 'ещё', 'еще')
    ]
    seen_ids: set[int] = set()
    rows_out: list[dict[str, Any]] = []

    with store.connection(False) as db:
        # 1. FTS5 search
        if tokens:
            safe_q = ' OR '.join('"' + t.replace('"', '') + '*"' for t in tokens[:8])
            try:
                frows = db.execute(
                    """SELECT m.id, m.kind, m.content, m.importance, m.created
                       FROM memory_fts f
                       JOIN memory_records m ON m.id = f.rowid
                       WHERE m.campaign=? AND m.scope='public'
                         AND m.kind IN ('director_fact','npc_fact','quest','milestone','promise','hook','fact')
                         AND memory_fts MATCH ?
                       ORDER BY bm25(memory_fts), m.importance DESC, m.id DESC
                       LIMIT ?""",
                    (campaign_id, safe_q, int(limit)),
                ).fetchall()
                for r in frows:
                    rid = int(r['id'])
                    if rid in seen_ids:
                        continue
                    seen_ids.add(rid)
                    rows_out.append({
                        'id': rid,
                        'kind': str(r['kind']),
                        'content': str(r['content']),
                        'importance': int(r['importance'] or 5),
                    })
            except Exception:
                pass

        # 2. Fill remaining slots with most important recent public memories
        if len(rows_out) < limit:
            try:
                rrows = db.execute(
                    """SELECT id, kind, content, importance
                       FROM memory_records
                       WHERE campaign=? AND scope='public'
                         AND kind IN ('director_fact','npc_fact','quest','milestone','promise','hook')
                       ORDER BY importance DESC, id DESC
                       LIMIT ?""",
                    (campaign_id, int(limit * 2)),
                ).fetchall()
                for r in rrows:
                    rid = int(r['id'])
                    if rid in seen_ids:
                        continue
                    seen_ids.add(rid)
                    rows_out.append({
                        'id': rid,
                        'kind': str(r['kind']),
                        'content': str(r['content']),
                        'importance': int(r['importance'] or 5),
                    })
                    if len(rows_out) >= limit:
                        break
            except Exception:
                pass
    return rows_out[:limit]


def apply_director_directives(
    store,
    campaign_id: str,
    directives: dict[str, Any],
    *,
    event_id: str | None = None,
    turn_num: int = 0,
    fallback_location: str = '',
    fallback_text: str = '',
) -> dict[str, Any]:
    """Persist validated director directives atomically and return compact UI change list."""
    changes: list[dict[str, Any]] = []
    touched_npcs: list[dict[str, Any]] = []
    scene_changed = False
    new_location = ''
    new_mood = ''

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        d = ensure_director_state(st)
        game_minutes = int(st.get('game_minutes') or st.get('elapsed_minutes') or st.get('minutes') or 0)
        cur_loc = str(d['scene'].get('location') or fallback_location or st.get('location') or camp.get('name') or '').strip()

        # 1. Scene shift
        for sc in (directives.get('scenes') or []):
            loc = sc.get('location') or cur_loc
            mood = sc.get('mood') or detect_mood_from_scene(loc, fallback_text, sc.get('weather') or '')
            prev_loc = str(d['scene'].get('location') or '')
            prev_mood = str(d['scene'].get('mood') or '')
            if loc and loc != prev_loc:
                scene_changed = True
                new_location = loc
                d['scene']['location'] = loc
                st['location'] = loc
                # Check cached backdrop for new location
                lk = _slug(loc, 'loc')
                cached_bg = (d.get('backdrops_cache') or {}).get(lk)
                if cached_bg:
                    d['scene']['backdrop_url'] = cached_bg
                    d['scene']['backdrop_key'] = lk
                else:
                    d['scene']['backdrop_url'] = ''
                    d['scene']['backdrop_key'] = lk
            if mood:
                d['scene']['mood'] = mood
                new_mood = mood
            if sc.get('time_of_day'):
                d['scene']['time_of_day'] = sc['time_of_day']
            if sc.get('weather'):
                d['scene']['weather'] = sc['weather']
            d['scene']['updated_turn'] = int(turn_num)
            cur_loc = d['scene']['location'] or cur_loc
            if sc.get('location') and isinstance(st, dict):
                st['location'] = sc['location']
            if scene_changed or (mood and mood != prev_mood):
                label = cur_loc or MOOD_LABELS_RU.get(mood, mood)
                changes.append({'type': 'scene', 'label': label, 'mood': d['scene'].get('mood') or mood})

        # Ensure mood is initialized even without SET_SCENE tag
        if not d['scene'].get('mood'):
            d['scene']['mood'] = detect_mood_from_scene(
                cur_loc,
                fallback_text,
                str(d['scene'].get('weather') or ''),
                in_combat=bool(((st.get('nat20') or {}).get('combat') or {}).get('active')),
            )
            if cur_loc and not d['scene'].get('location'):
                d['scene']['location'] = cur_loc
                d['scene']['backdrop_key'] = _slug(cur_loc, 'loc')

        # 2. NPC relationships
        for rel in (directives.get('npc_rel') or []):
            key, rec = _find_or_create_npc(d, rel['npc'], st)
            old_val = int(rec.get('relation') or 0)
            new_val = max(-100, min(100, old_val + int(rel['delta'])))
            rec['relation'] = new_val
            rec['last_reason'] = rel.get('reason') or rec.get('last_reason') or ''
            rec['location'] = cur_loc
            rec['updated_turn'] = int(turn_num)
            touched_npcs.append({'key': key, 'name': rec['name'], 'role': rec.get('role') or '', 'has_portrait': bool(rec.get('portrait_url'))})
            sign = '+' if rel['delta'] > 0 else ''
            changes.append({
                'type': 'npc_rel',
                'npc': rec['name'],
                'delta': int(rel['delta']),
                'relation': new_val,
                'label': f"{rec['name']}: {sign}{rel['delta']} ({attitude_label_ru(new_val)})",
                'reason': rel.get('reason') or '',
            })
            if rel.get('reason') and abs(int(rel['delta'])) >= 5:
                save_director_memory(
                    db, campaign_id,
                    entity_name=rec['name'],
                    summary=f"Отношение {sign}{rel['delta']} — {rel['reason']}",
                    location=cur_loc,
                    event_id=event_id,
                    game_minutes=game_minutes,
                    kind='npc_fact',
                    importance=6 if abs(int(rel['delta'])) < 12 else 8,
                )

        # 3. NPC facts & status
        for nf in (directives.get('npc_fact') or []):
            key, rec = _find_or_create_npc(d, nf['npc'], st)
            if nf.get('status'):
                rec['status'] = nf['status']
            fact = nf.get('fact') or ''
            if fact:
                facts = list(rec.get('facts') or [])
                if all(fact.lower() != str(f).lower() for f in facts):
                    facts.append(fact)
                    rec['facts'] = facts[-8:]
                save_director_memory(
                    db, campaign_id,
                    entity_name=rec['name'],
                    summary=fact,
                    location=cur_loc,
                    event_id=event_id,
                    game_minutes=game_minutes,
                    kind='npc_fact',
                    importance=6,
                )
            rec['location'] = cur_loc
            rec['updated_turn'] = int(turn_num)
            touched_npcs.append({'key': key, 'name': rec['name'], 'role': rec.get('role') or '', 'has_portrait': bool(rec.get('portrait_url'))})
            changes.append({
                'type': 'npc_fact',
                'npc': rec['name'],
                'status': rec.get('status') or '',
                'label': f"{rec['name']}: {nf.get('status') or fact[:60]}",
            })

        # 4. Quests
        for q in (directives.get('quests') or []):
            qid = q['id']
            prev = d['quests'].get(qid) if isinstance(d['quests'].get(qid), dict) else {}
            is_new = not prev
            prev_status = prev.get('status')
            rec = {
                'id': qid,
                'title': q['title'] or prev.get('title') or qid,
                'status': q['status'],
                'note': q.get('note') or prev.get('note') or '',
                'updated_turn': int(turn_num),
            }
            d['quests'][qid] = rec
            if is_new or prev_status != q['status']:
                status_ru = {'active': 'новый квест', 'done': 'завершён', 'failed': 'провален'}.get(q['status'], q['status'])
                changes.append({'type': 'quest', 'id': qid, 'status': q['status'], 'label': f"{rec['title']} ({status_ru})"})
                save_director_memory(
                    db, campaign_id,
                    entity_name='Квест',
                    summary=f"{rec['title']} — {status_ru}" + (f". {rec['note']}" if rec['note'] else ''),
                    location=cur_loc,
                    event_id=event_id,
                    game_minutes=game_minutes,
                    kind='quest',
                    importance=8 if q['status'] == 'done' else 7,
                )

        # 4b. Story gold rewards/expenses ([[GOLD:+50|reason]])
        for g_item in (directives.get('gold') or []):
            delta_gp = int(g_item.get('delta') or 0)
            if not delta_gp:
                continue
            hero_st = st.setdefault('hero', {})
            cur_gp = int(hero_st.get('gold_gp') or 0)
            new_gp = max(0, cur_gp + delta_gp)
            hero_st['gold_gp'] = new_gp
            sign = '+' if delta_gp > 0 else ''
            reason_g = g_item.get('reason') or 'сюжетная операция'
            changes.append({'type': 'gold', 'delta': delta_gp, 'gold_gp': new_gp, 'label': f'Золото: {sign}{delta_gp} зм ({reason_g})'})
            if db is not None:
                save_director_memory(db, campaign_id, 'Кошель героя', f'{sign}{delta_gp} зм ({reason_g}); всего {new_gp} зм', kind='fact', importance=7, location=cur_loc)

        # 5. Milestones linked to campaign_bible acts
        for ms in (directives.get('milestones') or []):
            aid = ms['act_id']
            if aid not in d['acts_done']:
                d['acts_done'].append(aid)
                cur_lvl = int(((((st.get('nat20') or {}).get('runtime') or {}).get('hero') or {}).get('character_level'))
                              or (st.get('hero') or {}).get('level') or 1)
                target_lvl = min(20, max(cur_lvl + 1, int(st.get('manual_milestone_level') or 0)))
                st['manual_milestone_level'] = target_lvl
                d['milestone_offer'] = {
                    'act_id': aid,
                    'label': ms.get('label') or aid,
                    'reason': ms.get('reason') or 'Завершён важный сюжетный этап.',
                    'target_level': target_lvl,
                    'turn': int(turn_num),
                }
                changes.append({
                    'type': 'milestone',
                    'target_level': target_lvl,
                    'label': f"Веха достигнута! Доступен {target_lvl} уровень",
                    'reason': ms.get('reason') or '',
                })
                save_director_memory(
                    db, campaign_id,
                    entity_name='Веха',
                    summary=f"Этап {ms.get('label') or aid}: {ms.get('reason') or 'достигнута веха'}. Доступен уровень {target_lvl}.",
                    location=cur_loc,
                    event_id=event_id,
                    game_minutes=game_minutes,
                    kind='milestone',
                    importance=10,
                )

        # 6. Explicit long-term memories
        for mem in (directives.get('memories') or []):
            saved_m = save_director_memory(
                db, campaign_id,
                entity_name=mem['entity'],
                summary=mem['summary'],
                location=cur_loc,
                event_id=event_id,
                game_minutes=game_minutes,
                kind='director_fact',
                importance=7,
            )
            if saved_m:
                changes.append({'type': 'memory', 'label': f"Запомнено: {mem['entity']}"})

        # 7. Companion reaction
        for cr in (directives.get('companion_react') or []):
            d['companion_react'] = {
                'name': cr['name'],
                'text': cr['text'],
                'turn': int(turn_num),
                'at': round(time.time(), 1),
            }
            changes.append({'type': 'companion', 'name': cr['name'], 'label': f"{cr['name']}: «{cr['text'][:80]}»"})

        # 8. Narrative merchant open/close (auto-closes on location change)
        tac_shop = (st.get('tactics') or {}).get('shop')
        if scene_changed and isinstance(tac_shop, dict) and tac_shop.get('active'):
            tac_shop['active'] = False
        for se in (directives.get('shop_events') or []):
            tac = st.setdefault('tactics', {})
            sh = tac.setdefault('shop', {'merchant_name': 'Торговец', 'discount_pct': 0, 'haggled': False, 'active': False})
            if se.get('open'):
                sh['active'] = True
                sh['merchant_name'] = se.get('merchant') or 'Торговец'
                sh['location'] = cur_loc
                changes.append({'type': 'shop', 'label': f"Торговец в сцене: {sh['merchant_name']}"})
            else:
                sh['active'] = False

        if changes:
            d['recent_changes'] = (changes + list(d.get('recent_changes') or []))[:12]

        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))

    return {
        'changes': changes,
        'scene_changed': scene_changed,
        'new_location': new_location or cur_loc,
        'new_mood': new_mood or d['scene'].get('mood') or '',
        'touched_npcs': touched_npcs,
    }


def update_director_settings(store, campaign_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        cur = get_director_settings(st)
        if 'auto_visuals' in patch:
            cur['auto_visuals'] = bool(patch['auto_visuals'])
        if 'ambient_volume' in patch:
            try:
                cur['ambient_volume'] = round(max(0.0, min(1.0, float(patch['ambient_volume']))), 2)
            except (TypeError, ValueError):
                pass
        st['director_settings'] = cur
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        return cur


def set_companion_tactic(store, campaign_id: str, member_id: str, tactic: str) -> dict[str, Any]:
    allowed = ('aggressive', 'defensive', 'support')
    clean = str(tactic or '').strip().lower()
    if clean not in allowed:
        raise ValueError('Неизвестная тактика спутника.')
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        d = ensure_director_state(st)
        tactics = d.get('companion_tactics') if isinstance(d.get('companion_tactics'), dict) else {}
        tactics[str(member_id)[:64]] = clean
        d['companion_tactics'] = tactics
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
        return {'member_id': str(member_id), 'tactic': clean, 'tactics': tactics}



_HIST_STOP = {
    'мастер', 'какой', 'какое', 'какая', 'какие', 'меня', 'мне', 'мой', 'моя', 'мои',
    'тебя', 'тебе', 'него', 'неё', 'ним', 'них', 'это', 'что', 'как', 'где', 'когда',
    'почему', 'зачем', 'кто', 'который', 'которая', 'которые', 'помнишь', 'поснишь',
    'знаю', 'знаешь', 'скажи', 'расскажи', 'напомни', 'дал', 'дала', 'дали', 'был',
    'была', 'было', 'были', 'есть', 'нет', 'или', 'для', 'про', 'под', 'над', 'при',
    'уже', 'ещё', 'еще', 'тут', 'там', 'здесь', 'сейчас', 'потом', 'тогда', 'если',
    'хочу', 'могу', 'надо', 'нужно', 'можно', 'очень', 'просто', 'всё', 'все', 'весь',
}


def _ru_stem(word: str) -> str:
    w = word.lower().replace('ё', 'е')
    if w.isdigit():
        return w
    if len(w) <= 3:
        return w
    if len(w) == 4:
        return w[:3]
    if len(w) <= 6:
        return w[:-1]
    return w[:-2]


def search_campaign_history(
    store,
    campaign_id: str,
    query: str,
    *,
    limit: int = 5,
    exclude_last_n: int = 0,
) -> list[dict[str, Any]]:
    """Search all non-undone public campaign turns for relevant past scenes by Russian stems."""
    if not store or not campaign_id or not str(query or '').strip():
        return []
    raw_tokens = re.findall(r'[а-яёa-z0-9]{2,}', str(query).lower())
    stems: list[str] = []
    for tok in raw_tokens:
        if tok in _HIST_STOP:
            continue
        if len(tok) < 3 and not tok.isdigit():
            continue
        st = _ru_stem(tok)
        if st and st not in stems:
            stems.append(st)
    if not stems:
        return []
    try:
        with store.connection() as db:
            rows = db.execute(
                '''SELECT e.seq, a.original, e.narrative
                   FROM events e
                   LEFT JOIN actions a ON a.id = e.action
                   WHERE e.campaign = ? AND e.undone = 0
                     AND COALESCE(e.narrative, '') != ''
                   ORDER BY e.seq ASC''',
                (campaign_id,),
            ).fetchall()
    except Exception:
        return []
    if not rows:
        return []
    pool = rows[:-exclude_last_n] if exclude_last_n > 0 and len(rows) > exclude_last_n else (rows if exclude_last_n == 0 else [])
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for r in pool:
        orig = str(r['original'] or '').strip()
        narr = str(r['narrative'] or '').strip()
        # Skip OOC meta-questions from polluting recall unless they are the only match
        if re.match(r'^\s*мастер\s*[:,—]', orig, re.I):
            continue
        blob = (orig + ' ' + narr).lower().replace('ё', 'е')
        hits = 0
        for st in stems:
            if st in blob:
                hits += 2 if (st.isdigit() or len(st) >= 4) else 1
        if hits <= 0:
            continue
        score = float(hits)
        scored.append((score, int(r['seq']), {
            'seq': int(r['seq']),
            'player': orig[:180],
            'master': narr[:480],
        }))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    top = [item for _, _, item in scored[:limit]]
    top.sort(key=lambda x: x['seq'])
    return top


def build_director_prompt_block(
    store,
    current: dict[str, Any],
    *,
    query: str = '',
    max_chars: int = 1800,
) -> str:
    """Build a compact director instruction & live memory context block for the GM system prompt."""
    st = current.get('state') or {}
    d = st.get('director') if isinstance(st.get('director'), dict) else {}
    sc = d.get('scene') if isinstance(d.get('scene'), dict) else {}
    cur_loc = str(sc.get('location') or st.get('location') or '').strip()

    parts: list[str] = []
    try:
        from .chronicler import format_story_ledger_text
        _ledger_txt = format_story_ledger_text(st, max_chars=2400)
        if _ledger_txt:
            parts.append('Хроника всей кампании (ключевые события с 1-го хода — ПОМНИ ЭТО ВСЕГДА!):\n' + _ledger_txt)
    except Exception:
        pass
    if cur_loc or sc.get('mood') or sc.get('time_of_day') or sc.get('weather'):
        meta = [x for x in (
            cur_loc,
            f"настроение={sc.get('mood')}" if sc.get('mood') else '',
            f"время={sc.get('time_of_day')}" if sc.get('time_of_day') else '',
            f"погода={sc.get('weather')}" if sc.get('weather') else '',
        ) if x]
        parts.append('Текущая сцена: ' + ', '.join(meta))

    npcs = d.get('npcs') if isinstance(d.get('npcs'), dict) else {}
    if npcs:
        nlines = []
        for rec in list(npcs.values())[:8]:
            if not isinstance(rec, dict):
                continue
            rel = int(rec.get('relation') or 0)
            st_lbl = rec.get('status') or 'жив'
            npc_loc = str(rec.get('location') or '').strip()
            loc_tag = f", локация: {npc_loc}" if npc_loc else ""
            facts = '; '.join((rec.get('facts') or [])[-2:])
            line = f"- {rec.get('name')} ({rel:+d}, {attitude_label_ru(rel)}, {st_lbl}{loc_tag})"
            if facts:
                line += f": {facts[:100]}"
            nlines.append(line)
        if nlines:
            parts.append(
                'Справочник NPC мира (НЕ переноси их в текущую сцену, если их локация другая или их нет в recent_turns!):\n'
                + '\n'.join(nlines)
            )

    quests = d.get('quests') if isinstance(d.get('quests'), dict) else {}
    active_q = [q for q in quests.values() if isinstance(q, dict) and q.get('status') == 'active']
    if active_q:
        parts.append('Активные квесты:\n' + '\n'.join(f"- [{q.get('id')}] {q.get('title')}" for q in active_q[:5]))

    memories = retrieve_director_memories(store, current['id'], query=query, location=cur_loc, limit=5)
    recalled_turns = search_campaign_history(store, current['id'], query, limit=4, exclude_last_n=5) if query else []
    if recalled_turns:
        r_lines = [
            f"- [Ход #{t['seq']}] Игрок: «{t['player']}» → {t['master'][:260]}"
            for t in recalled_turns
        ]
        parts.append('Релевантные прошлые события из хроники кампании (помни эти факты!):\n' + '\n'.join(r_lines))
    if memories:
        parts.append('Долгосрочная память (последствия прошлых ходов):\n' + '\n'.join(f"- {m['content'][:160]}" for m in memories))

    party = ((st.get('nat20') or {}).get('party') or [])
    companions = [m for m in party if isinstance(m, dict) and m.get('role') != 'hero' and m.get('id') != 'hero']
    if companions:
        c = companions[0]
        parts.append(
            f"Спутник рядом: {c.get('name')} (можно дать короткую реакцию 1 фразой через [[COMPANION_REACT:{c.get('name')}|текст]] на важные события)."
        )

    mood_list = '/'.join(ALLOWED_MOODS)
    tag_guide = (
        'Скрытые теги Режиссёра (необязательные, ТОЛЬКО в самом конце ответа, каждый с новой строки; НИКОГДА не упоминай теги в прозе):\n'
        f'- [[SET_SCENE:локация|{mood_list}|время суток|погода]] — ОБЯЗАТЕЛЬНО при любом переходе героя в другое место (таверна → улица → особняк → комната).\n'
        '- [[NPC_REL:Имя|+5 или -10|причина]] — если поступок героя заметно изменил отношение NPC.\n'
        '- [[NPC_FACT:Имя|статус|новый факт]] — если раскрылся важный факт/изменился статус (жив/ранен/союзник/враг/исчез).\n'
        '- [[QUEST:короткий_id|active/done/failed|Название|краткая заметка]] — при получении/обновлении/завершении квеста.\n'
        '- [[MILESTONE:act_id|причина]] — ТОЛЬКО когда реально завершён крупный сюжетный акт из плана кампании.\n'
        '- [[MEMORY:Сущность|краткий факт]] — если случилось важное последствие, которое надо помнить через десятки ходов.\n'
        '- [[GOLD:+50|причина]] или [[GOLD:-10|причина]] — ОБЯЗАТЕЛЬНО, если в этой сцене герой реально получил или потратил золотые монеты по сюжету.\n'
        '- [[OPEN_SHOP:Имя торговца]] — ТОЛЬКО если герой прямо сейчас общается с реальным торговцем/лавочником и просит посмотреть товары.'
    )
    if companions:
        tag_guide += '\n- [[COMPANION_REACT:Имя спутника|короткая реплика в характере]] — на значимый выбор игрока.'

    body = '\n'.join(parts)
    if len(body) > max_chars:
        body = body[:max_chars]
    return (body + '\n\n' + tag_guide).strip() if body else tag_guide


def _build_acts_progress(st: dict[str, Any], d: dict[str, Any]) -> list[dict[str, Any]]:
    """Spoiler-free act tracker: completed acts + only the title/label of the current act."""
    bible = st.get('campaign_bible') if isinstance(st.get('campaign_bible'), dict) else {}
    raw_acts = bible.get('acts') or bible.get('chapters') or []
    acts_done = set(str(x) for x in (d.get('acts_done') or []))
    out: list[dict[str, Any]] = []
    if not isinstance(raw_acts, list):
        return out
    current_shown = False
    for idx, act in enumerate(raw_acts, start=1):
        if isinstance(act, dict):
            aid = _slug(str(act.get('id') or act.get('title') or f'act-{idx}'), f'act-{idx}')
            title = str(act.get('title') or act.get('name') or f'Акт {idx}').strip()[:120]
        else:
            aid = f'act-{idx}'
            title = f'Акт {idx}'
        done = aid in acts_done or f'act-{idx}' in acts_done or f'act_{idx}' in acts_done
        if done:
            out.append({'id': aid, 'index': idx, 'title': title, 'status': 'done'})
        elif not current_shown:
            out.append({'id': aid, 'index': idx, 'title': f'Текущая глава ({idx})', 'status': 'current'})
            current_shown = True
    return out


def director_public_snapshot(store, campaign_id: str) -> dict[str, Any]:
    """Return spoiler-free live director state for header, ambient engine, journal, and companion UI."""
    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
        d = st.get('director') if isinstance(st.get('director'), dict) else {}
        sc = d.get('scene') if isinstance(d.get('scene'), dict) else {}
        nat = st.get('nat20') or {}
        in_combat = bool((nat.get('combat') or {}).get('active'))

        loc = str(sc.get('location') or st.get('location') or (nat.get('scene') or {}).get('location') or camp.get('name') or '').strip()
        mood = str(sc.get('mood') or '').strip().lower()
        if in_combat:
            mood = 'battle'
        elif mood not in ALLOWED_MOODS:
            mood = detect_mood_from_scene(loc, '', str(sc.get('weather') or ''))

        npcs_list = []
        raw_npcs = d.get('npcs') if isinstance(d.get('npcs'), dict) else {}
        for k, rec in raw_npcs.items():
            if not isinstance(rec, dict):
                continue
            rel = int(rec.get('relation') or 0)
            npcs_list.append({
                'id': str(rec.get('id') or k),
                'name': str(rec.get('name') or k),
                'role': str(rec.get('role') or ''),
                'relation': rel,
                'attitude': attitude_label_ru(rel),
                'status': str(rec.get('status') or 'жив'),
                'facts': list(rec.get('facts') or [])[-6:],
                'portrait_url': str(rec.get('portrait_url') or ''),
                'location': str(rec.get('location') or ''),
                'here': bool(loc and str(rec.get('location') or '').strip().lower() == loc.lower()),
                'last_reason': str(rec.get('last_reason') or ''),
                'updated_turn': int(rec.get('updated_turn') or 0),
            })
        npcs_list.sort(key=lambda x: (not x['here'], -x['updated_turn'], x['name']))

        quests_list = []
        raw_q = d.get('quests') if isinstance(d.get('quests'), dict) else {}
        for qid, q in raw_q.items():
            if not isinstance(q, dict):
                continue
            quests_list.append({
                'id': str(q.get('id') or qid),
                'title': str(q.get('title') or qid),
                'status': str(q.get('status') or 'active'),
                'note': str(q.get('note') or ''),
                'updated_turn': int(q.get('updated_turn') or 0),
            })
        order = {'active': 0, 'done': 1, 'failed': 2}
        quests_list.sort(key=lambda x: (order.get(x['status'], 9), -x['updated_turn']))

        memories = retrieve_director_memories(store, campaign_id, location=loc, limit=8)

        party = nat.get('party') or []
        tactics = d.get('companion_tactics') if isinstance(d.get('companion_tactics'), dict) else {}
        companions = []
        for m in party:
            if not isinstance(m, dict) or m.get('role') == 'hero' or m.get('id') == 'hero':
                continue
            mid = str(m.get('id') or m.get('name') or 'companion')
            companions.append({
                'id': mid,
                'name': str(m.get('name') or 'Спутник'),
                'role': str(m.get('role') or 'companion'),
                'hp_current': m.get('hp_current', m.get('hp')),
                'hp_max': m.get('hp_max', m.get('max_hp')),
                'ac': m.get('ac'),
                'tactic': tactics.get(mid, 'support'),
                'portrait_url': str(m.get('portrait_url') or ''),
                'traits': list(m.get('traits') or []),
            })

        # Keep milestone offer only if hero hasn't already reached it
        offer = d.get('milestone_offer') if isinstance(d.get('milestone_offer'), dict) else None
        if offer:
            cur_lvl = int(((nat.get('runtime') or {}).get('hero') or {}).get('character_level')
                          or (st.get('hero') or {}).get('level') or 1)
            if cur_lvl >= int(offer.get('target_level') or 0):
                offer = None

        recap = d.get('last_recap') if isinstance(d.get('last_recap'), dict) else {}
        turn_count = db.execute(
            'SELECT COUNT(*) FROM events WHERE campaign=? AND undone=0',
            (campaign_id,),
        ).fetchone()[0]

        return {
            'scene': {
                'location': loc,
                'mood': mood,
                'mood_label': MOOD_LABELS_RU.get(mood, mood),
                'time_of_day': str(sc.get('time_of_day') or ''),
                'weather': str(sc.get('weather') or ''),
                'backdrop_url': str(sc.get('backdrop_url') or ''),
                'in_combat': in_combat,
                'turn_count': int(turn_count or 0),
            },
            'npcs': npcs_list,
            'quests': quests_list,
            'acts_progress': _build_acts_progress(st, d),
            'memories': memories,
            'milestone_offer': offer,
            'companions': companions,
            'companion_react': d.get('companion_react') if isinstance(d.get('companion_react'), dict) else None,
            'settings': get_director_settings(st),
            'recent_changes': list(d.get('recent_changes') or [])[:6],
            'recap_cached': bool(recap.get('text')) and int(recap.get('version') or 0) == int(camp.get('version') or 0),
        }
