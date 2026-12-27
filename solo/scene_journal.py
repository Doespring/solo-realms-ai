"""Spoiler-free Scene, NPC & Quests journal + Tactical Combat Map selector (r338).

Strictly excludes private_facts, campaign_bible, source_text, hidden notes, and
private memory records so the player never sees GM spoilers.
"""
from __future__ import annotations

import secrets
import time
from typing import Any

from .storage import dump

SAFE_MAP_PREFIXES = (
    '/static/assets/combat/',
    '/api/assets/',
    '/api/assets-media/',
)


def _is_safe_map_url(url: str) -> bool:
    u = str(url or '').strip()
    if not u:
        return True
    if any(ch in u for ch in ('"', "'", '<', '>', '\n', '\r', 'javascript:')):
        return False
    return any(u.startswith(p) for p in SAFE_MAP_PREFIXES)


def set_combat_map(store, campaign_id: str, map_url: str) -> str:
    """Persist chosen tactical combat map background URL in campaign state."""
    clean = str(map_url or '').strip()
    if clean in ('auto', 'default'):
        clean = ''
    if not _is_safe_map_url(clean):
        raise ValueError('Недопустимый адрес тактической карты.')
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        if clean:
            st['active_combat_map'] = clean
        else:
            st.pop('active_combat_map', None)
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))
    return clean


def _format_game_time(minutes: Any) -> str:
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return ''
    if m <= 0:
        return ''
    day = (m // 1440) + 1
    hh = (m % 1440) // 60
    mm = m % 60
    return f'День {day}, {hh:02d}:{mm:02d}'



def _npc_introduced(name: str, visible_blob_lower: str) -> bool:
    n = str(name or '').strip().lower()
    if not n or not visible_blob_lower:
        return False
    if n in visible_blob_lower:
        return True
    # Also check meaningful name tokens (length >= 4) for Russian declensions (stem without last 1-2 chars)
    for tok in n.replace('«', ' ').replace('»', ' ').replace('"', ' ').split():
        clean = tok.strip('.,!?;:()[]')
        if len(clean) >= 4:
            stem = clean[:-1] if len(clean) >= 5 else clean
            if stem in visible_blob_lower:
                return True
    return False

def build_scene_journal(store, campaign_id: str) -> dict[str, Any]:
    """Build spoiler-free scene, met NPCs, active quests, and player notes."""
    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
        nat = st.get('nat20') or {}

        # 1. Current Scene (public only)
        loc_name = str(st.get('location') or (nat.get('scene') or {}).get('location') or camp.get('name') or 'Неизвестная локация').strip()
        loc_desc = ''
        locations = st.get('locations') if isinstance(st.get('locations'), list) else []
        for loc in locations:
            if isinstance(loc, dict) and str(loc.get('name') or '').strip() == loc_name:
                loc_desc = str(loc.get('description') or loc.get('summary') or '').strip()[:360]
                break

        time_str = _format_game_time(st.get('game_minutes') or st.get('minutes'))
        turn_count = db.execute(
            'SELECT COUNT(*) FROM events WHERE campaign=? AND undone=0',
            (campaign_id,),
        ).fetchone()[0]

        # Build visible story text (opening + non-undone event narratives) to prevent showing unmet NPCs
        ev_rows = db.execute(
            'SELECT narrative FROM events WHERE campaign=? AND undone=0 ORDER BY seq ASC',
            (campaign_id,),
        ).fetchall()
        visible_parts = [loc_desc]
        for loc in locations:
            if isinstance(loc, dict) and str(loc.get('name') or '').strip() == loc_name:
                pub = str(loc.get('public_scene') or '').strip()
                if pub:
                    visible_parts.append(pub)
        for er in ev_rows:
            nt = str(er['narrative'] or '').strip()
            if nt:
                visible_parts.append(nt)
        visible_blob = '\n'.join(visible_parts).lower()

        # 2. Met NPCs (public only — strictly introduced in visible story or explicitly met=True)
        npcs_by_key: dict[str, dict[str, Any]] = {}
        for loc in locations:
            if not isinstance(loc, dict):
                continue
            lname = str(loc.get('name') or '').strip()
            for n in (loc.get('npc') or []):
                if not isinstance(n, dict):
                    continue
                nname = str(n.get('name') or '').strip()
                if not nname:
                    continue
                if not bool(n.get('met', False)) and not _npc_introduced(nname, visible_blob):
                    continue
                key = nname.lower()
                present = bool(n.get('present', True)) and (lname == loc_name)
                role = str(n.get('role') or n.get('title') or n.get('occupation') or '').strip()[:120]
                attitude = str(n.get('attitude') or n.get('disposition') or '').strip()[:80]
                npcs_by_key[key] = dict(
                    name=nname,
                    role=role,
                    attitude=attitude,
                    location=lname,
                    here=present,
                )

        # Supplement with memory_entities of kind='npc' (public names only)
        try:
            rows = db.execute(
                "SELECT name FROM memory_entities WHERE campaign=? AND kind='npc' ORDER BY rowid DESC LIMIT 30",
                (campaign_id,),
            ).fetchall()
            for r in rows:
                nname = str(r['name'] or '').strip()
                if not nname or not _npc_introduced(nname, visible_blob):
                    continue
                key = nname.lower()
                if key not in npcs_by_key:
                    npcs_by_key[key] = dict(
                        name=nname,
                        role='',
                        attitude='',
                        location='',
                        here=False,
                    )
        except Exception:
            pass

        # Supplement with spoiler-free live location & introduced NPCs from campaign_bible
        # STRICTLY excludes gm_secret / secret; only reveals locations/NPCs already named in visible story!
        bible = st.get('campaign_bible') if isinstance(st.get('campaign_bible'), dict) else None
        if bible and ev_rows:
            recent_blob = '\n'.join(str(er['narrative'] or '') for er in ev_rows[-3:]).lower()
            for bloc in (bible.get('locations') or []):
                if not isinstance(bloc, dict):
                    continue
                bname = str(bloc.get('name') or '').strip()
                if bname and _npc_introduced(bname, recent_blob):
                    loc_name = bname
                    batm = str(bloc.get('atmosphere') or '').strip()
                    if batm:
                        loc_desc = batm[:360]
            for bnpc in (bible.get('npcs') or []):
                if not isinstance(bnpc, dict):
                    continue
                bname = str(bnpc.get('name') or '').strip()
                if not bname or not _npc_introduced(bname, visible_blob):
                    continue
                bkey = bname.lower()
                if bkey not in npcs_by_key:
                    npcs_by_key[bkey] = dict(
                        name=bname,
                        role=str(bnpc.get('role') or '').strip()[:120],
                        attitude='',
                        location=loc_name,
                        here=_npc_introduced(bname, recent_blob),
                    )

        npcs = sorted(npcs_by_key.values(), key=lambda x: (not x['here'], x['name'].lower()))[:24]

        # 3. Public quests / objectives (strictly scope='public' from memory_records or explicit state.quests)
        quests: list[dict[str, Any]] = []
        seen_q: set[str] = set()
        for src_key in ('quests', 'objectives', 'active_goals'):
            raw_list = st.get(src_key)
            if not isinstance(raw_list, list):
                continue
            for item in raw_list:
                if isinstance(item, dict):
                    title = str(item.get('title') or item.get('name') or item.get('text') or '').strip()
                    status = str(item.get('status') or 'active').strip()
                else:
                    title = str(item or '').strip()
                    status = 'active'
                if title and title.lower() not in seen_q:
                    seen_q.add(title.lower())
                    quests.append(dict(text=title[:220], status=status))

        try:
            qrows = db.execute(
                """SELECT content FROM memory_records
                   WHERE campaign=? AND scope='public'
                     AND kind IN ('quest', 'goal', 'objective', 'promise', 'hook')
                   ORDER BY importance DESC, id DESC LIMIT 10""",
                (campaign_id,),
            ).fetchall()
            for r in qrows:
                txt = str(r['content'] or '').strip()
                if txt and txt.lower() not in seen_q:
                    seen_q.add(txt.lower())
                    quests.append(dict(text=txt[:220], status='active'))
        except Exception:
            pass

        # 4. Player's own journal notes / checklist
        raw_notes = st.get('player_notes') if isinstance(st.get('player_notes'), list) else []
        notes = [
            dict(
                id=str(n.get('id') or ''),
                text=str(n.get('text') or '').strip(),
                done=bool(n.get('done', False)),
            )
            for n in raw_notes
            if isinstance(n, dict) and str(n.get('text') or '').strip()
        ]

        from .director import director_public_snapshot
        dir_snap = director_public_snapshot(store, campaign_id)
        for dq in dir_snap.get('quests') or []:
            qt = str(dq.get('title') or '').strip()
            if qt and qt.lower() not in seen_q:
                seen_q.add(qt.lower())
                st_lbl = {'active': 'active', 'done': 'done', 'failed': 'failed'}.get(dq.get('status'), 'active')
                quests.insert(0, dict(text=qt[:220], status=st_lbl, note=dq.get('note') or ''))
        return dict(
            scene=dict(
                location=dir_snap['scene']['location'] or loc_name,
                description=loc_desc,
                time=time_str,
                turn_count=int(turn_count or 0),
                mood=dir_snap['scene'].get('mood') or '',
                backdrop_url=dir_snap['scene'].get('backdrop_url') or '',
            ),
            npcs=npcs,
            quests=quests[:16],
            notes=notes,
            active_combat_map=str(st.get('active_combat_map') or ''),
            director=dir_snap,
        )


def mutate_player_note(
    store,
    campaign_id: str,
    action: str,
    text: str = '',
    note_id: str = '',
) -> dict[str, Any]:
    """Add, toggle, or delete a player note/task in the scene journal."""
    act = str(action or '').strip().lower()
    if act not in ('add', 'toggle', 'delete'):
        raise ValueError('Неизвестное действие с заметкой.')

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        notes = st.get('player_notes')
        if not isinstance(notes, list):
            notes = []

        if act == 'add':
            clean = str(text or '').strip()[:400]
            if not clean:
                raise ValueError('Текст заметки не может быть пустым.')
            if len(notes) >= 50:
                raise ValueError('Достигнут лимит заметок (50). Удалите старые.')
            notes.insert(0, dict(
                id=secrets.token_hex(6),
                text=clean,
                done=False,
                created_at=round(time.time(), 2),
            ))
        elif act == 'toggle':
            nid = str(note_id or '').strip()
            found = False
            for n in notes:
                if isinstance(n, dict) and str(n.get('id')) == nid:
                    n['done'] = not bool(n.get('done', False))
                    found = True
                    break
            if not found:
                raise ValueError('Заметка не найдена.')
        elif act == 'delete':
            nid = str(note_id or '').strip()
            before_len = len(notes)
            notes = [n for n in notes if not (isinstance(n, dict) and str(n.get('id')) == nid)]
            if len(notes) == before_len:
                raise ValueError('Заметка не найдена.')

        st['player_notes'] = notes
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))

    return build_scene_journal(store, campaign_id)
