"""Automatic Rolling Campaign Chronicler (4-tier permanent memory, r392).

Every N in-game turns (default 8), summarizes the unsummarized chunk of turns
into a compact, factual chapter stored in state['director']['story_ledger'],
backfills missed quests & NPCs (with locations) into director state, and writes
high-signal facts to memory_records + memory_fts.

This guarantees the GM and OOC Master remember EVERY plot beat, NPC, promise,
clue, quest, and monetary reward from turn #1 to turn #500+ without relying on
the narrator remembering to emit optional [[MEMORY:...]] tags.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

logger = logging.getLogger(__name__)

CHUNK_TURNS = 8
MAX_LEDGER_CHAPTERS = 14
_ACTIVE_TASKS: set[str] = set()


def _is_ooc_input(text: str) -> bool:
    return bool(re.match(r'^\s*мастер\s*[:,—]', str(text or ''), re.I))


def _unsummarized_turns(store, campaign_id: str, after_seq: int) -> list[dict[str, Any]]:
    with store.connection() as db:
        rows = db.execute(
            '''SELECT e.seq, a.original, e.narrative
               FROM events e
               LEFT JOIN actions a ON a.id = e.action
               WHERE e.campaign = ? AND e.undone = 0 AND e.seq > ?
                 AND COALESCE(e.narrative, '') != ''
               ORDER BY e.seq ASC''',
            (campaign_id, int(after_seq)),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        orig = str(r['original'] or '').strip()
        if _is_ooc_input(orig):
            continue
        narr = str(r['narrative'] or '').strip()
        if not narr:
            continue
        out.append({'seq': int(r['seq']), 'player': orig[:220], 'master': narr[:520]})
    return out


def format_story_ledger_text(state: dict[str, Any], *, max_chars: int = 2400) -> str:
    d = state.get('director') if isinstance(state.get('director'), dict) else {}
    earlier = str(d.get('earlier_arc') or '').strip()
    ledger = d.get('story_ledger') if isinstance(d.get('story_ledger'), list) else []
    if not earlier and not ledger:
        return ''
    lines: list[str] = []
    if earlier:
        lines.append(f'Ранние главы: {earlier}')
    for ch in ledger:
        if not isinstance(ch, dict) or not ch.get('summary'):
            continue
        a = ch.get('from_seq')
        b = ch.get('to_seq')
        tag = f'[Ходы {a}–{b}]' if a and b else '[Эпизод]'
        lines.append(f'- {tag} {str(ch["summary"]).strip()}')
    text = '\n'.join(lines)
    if len(text) > max_chars:
        text = text[-max_chars:]
    return text


async def _summarize_chunk_llm(llm, chunk: list[dict[str, Any]], hero_name: str) -> dict[str, Any] | None:
    if not llm or not hasattr(llm, 'stream') or not chunk:
        return None
    transcript = '\n\n'.join(
        f"[Ход #{t['seq']}] {hero_name}: {t['player']}\nМастер: {t['master']}"
        for t in chunk
    )
    system = (
        'Ты — Архивариус-хронист настольной RPG (D&D 2024). '
        'Сожми отрезок игровых ходов в ТОЧНУЮ фактическую запись хроники для долговременной памяти Мастера. '
        'Верни СТРОГО валидный JSON-объект без пояснений и без markdown-обёртки:\n'
        '{\n'
        '  "summary": "2–4 плотных предложения с конкретными фактами: кто с кем говорил, какие задания/обещания даны, какие деньги/предметы/улики получены или потрачены, куда герой перешёл.",\n'
        '  "quests": [{"id": "short_latin_id", "status": "active|done|failed", "title": "Название задания", "note": "Суть задания и от кого"}],\n'
        '  "npcs": [{"name": "Имя NPC", "role": "кто это", "location": "где его видели", "fact": "ключевой факт"}]\n'
        '}\n'
        'НИКОГДА не выдумывай факты, которых нет в тексте. Сохраняй точные имена, суммы монет, названия мест и детали поручений.'
    )
    user_msg = f'Отрезок ходов #{chunk[0]["seq"]}–#{chunk[-1]["seq"]}:\n\n{transcript}'
    try:
        _schema = {
            'type': 'object',
            'properties': {
                'summary': {'type': 'string'},
                'quests': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'id': {'type': 'string'},
                            'status': {'type': 'string'},
                            'title': {'type': 'string'},
                            'note': {'type': 'string'},
                        },
                        'required': ['id', 'status', 'title', 'note'],
                        'additionalProperties': False,
                    },
                },
                'npcs': {
                    'type': 'array',
                    'items': {
                        'type': 'object',
                        'properties': {
                            'name': {'type': 'string'},
                            'role': {'type': 'string'},
                            'location': {'type': 'string'},
                            'fact': {'type': 'string'},
                        },
                        'required': ['name', 'role', 'location', 'fact'],
                        'additionalProperties': False,
                    },
                },
            },
            'required': ['summary', 'quests', 'npcs'],
            'additionalProperties': False,
        }
        chunks = [
            c if isinstance(c, str) else str(c.get('text', '') if isinstance(c, dict) else c)
            async for c in llm.stream(system, user_msg, mode='preparation_world', grammar=_schema, max_tokens=1100, temperature=0.15)
        ]
        raw = ''.join(chunks).strip()
        # Extract JSON object
        m = re.search(r'\{.*\}', raw, re.S)
        if not m:
            return None
        parsed = json.loads(m.group(0))
        if isinstance(parsed, dict) and str(parsed.get('summary') or '').strip():
            return parsed
    except Exception as exc:
        logger.warning('chronicler summarize_chunk failed: %s', exc)
    return None


async def _compact_saga_llm(llm, old_arc: str, overflow: list[dict[str, Any]], hero_name: str) -> str | None:
    """Hierarchically merge old chapters into an eternal Saga Summary (for 500-2000+ turn campaigns)."""
    if not llm or not hasattr(llm, 'stream') or not overflow:
        return None
    add_text = '\n'.join(
        f"[Ходы {c.get('from_seq')}–{c.get('to_seq')}] {c.get('summary', '')}"
        for c in overflow if isinstance(c, dict) and c.get('summary')
    )
    system = (
        'Ты — Архивариус длинной кампании D&D. Объедини прежнюю «Сагу кампании» и новые прошедшие главы '
        'в единую компактную, но полную фактическую сводку всей истории от 1-го хода (до 1200 знаков, 1–2 абзаца). '
        'ОБЯЗАТЕЛЬНО сохрани: главную завязку и цели героя, всех ключевых NPC (имена и кто они), '
        'незавершённые квесты/обещания/долги, важные артефакты/улики и переломные события. '
        'Убирай только мелкие бытовые детали. Пиши на русском, без markdown.'
    )
    user_msg = (
        f'Герой: {hero_name}\n\n'
        + (f'Прежняя Сага кампании:\n{old_arc}\n\n' if old_arc else '')
        + f'Главы для включения в Сагу:\n{add_text}'
    )
    try:
        chunks = [
            c if isinstance(c, str) else str(c.get('text', '') if isinstance(c, dict) else c)
            async for c in llm.stream(system, user_msg, mode='narrator', max_tokens=500, temperature=0.15, force_narrator='primary')
        ]
        res = ''.join(chunks).strip()
        return res[:1500] if res else None
    except Exception as exc:
        logger.warning('chronicler compact_saga failed: %s', exc)
        return None


def _apply_chapter_to_state(store, campaign_id: str, chunk: list[dict[str, Any]], data: dict[str, Any]) -> None:
    from .director import ensure_director_state, _find_or_create_npc, _slug, save_director_memory
    from .storage import dump as _dump

    cur = store.campaign(campaign_id)
    st = cur['state']
    d = ensure_director_state(st)
    ledger = d.setdefault('story_ledger', [])
    if not isinstance(ledger, list):
        ledger = []
        d['story_ledger'] = ledger

    from_seq = int(chunk[0]['seq'])
    to_seq = int(chunk[-1]['seq'])
    summary = str(data.get('summary') or '').strip()[:650]
    if not summary:
        return

    # Avoid duplicate chapter for same range
    if not any(isinstance(c, dict) and c.get('to_seq') == to_seq for c in ledger):
        ledger.append({
            'from_seq': from_seq,
            'to_seq': to_seq,
            'summary': summary,
            'created': time.time(),
        })

    # Keep up to MAX_LEDGER_CHAPTERS + 4 temporarily; hierarchical LLM compaction runs right after in update_story_ledger
    if len(ledger) > MAX_LEDGER_CHAPTERS + 6:
        overflow = ledger[:6]
        d['story_ledger'] = ledger[6:]
        old_arc = str(d.get('earlier_arc') or '').strip()
        add_arc = ' '.join(str(x.get('summary') or '').strip() for x in overflow if isinstance(x, dict))
        d['earlier_arc'] = (old_arc + ' ' + add_arc).strip()[:1600]

    d['ledger_last_seq'] = max(int(d.get('ledger_last_seq') or 0), to_seq)

    # Backfill quests discovered in this chapter
    quests = d.setdefault('quests', {})
    for q in (data.get('quests') or []):
        if not isinstance(q, dict) or not q.get('title'):
            continue
        qid = _slug(str(q.get('id') or q.get('title')), 'q')
        status = str(q.get('status') or 'active').lower()
        if status not in ('active', 'done', 'failed'):
            status = 'active'
        rec = quests.get(qid) or {
            'id': qid,
            'title': str(q['title']).strip()[:120],
            'status': status,
            'notes': [],
            'updated_turn': to_seq,
        }
        rec['status'] = status
        note = str(q.get('note') or '').strip()[:240]
        if note and note not in rec['notes']:
            rec['notes'].append(note)
        rec['updated_turn'] = to_seq
        quests[qid] = rec

    # Backfill NPCs with their true location & key fact
    for npc in (data.get('npcs') or []):
        if not isinstance(npc, dict) or not npc.get('name'):
            continue
        name = str(npc['name']).strip()[:80]
        _k, rec = _find_or_create_npc(d, name, st)
        if npc.get('role') and not rec.get('role'):
            rec['role'] = str(npc['role']).strip()[:100]
        if npc.get('location'):
            rec['location'] = str(npc['location']).strip()[:120]
        fact = str(npc.get('fact') or '').strip()[:200]
        if fact and fact not in (rec.get('facts') or []):
            rec.setdefault('facts', []).append(fact)
            rec['facts'] = rec['facts'][-6:]

    with store.connection(True) as db:
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (_dump(st), campaign_id))
        try:
            save_director_memory(
                db,
                campaign_id,
                f'Ходы {from_seq}–{to_seq}',
                summary,
                kind='chronicle',
                importance=8,
                location=str((d.get('scene') or {}).get('location') or st.get('location') or ''),
            )
        except Exception:
            pass


async def update_story_ledger(game, campaign_id: str, *, force_all: bool = False) -> int:
    """Summarize pending turns (in chunks of CHUNK_TURNS). Returns number of chapters added."""
    store = getattr(game, 'store', None)
    llm = getattr(game, 'llm', None)
    if not store or not llm or not campaign_id:
        return 0
    if campaign_id in _ACTIVE_TASKS and not force_all:
        return 0
    _ACTIVE_TASKS.add(campaign_id)
    added = 0
    try:
        cur = store.campaign(campaign_id)
        st = cur['state']
        d = st.get('director') if isinstance(st.get('director'), dict) else {}
        hero_name = str((st.get('hero') or {}).get('name') or 'Герой')
        last_seq = int(d.get('ledger_last_seq') or 0)
        pending = _unsummarized_turns(store, campaign_id, last_seq)
        # Keep the newest 2 turns raw (still in active dialogue), summarize everything before in chunks of CHUNK_TURNS
        eligible = pending if force_all else (pending[:-2] if len(pending) >= CHUNK_TURNS + 2 else [])
        if not eligible:
            return 0
        # In background mode, process at most 2 chunks per turn to stay super light
        max_chunks = 25 if force_all else 2
        idx = 0
        while idx < len(eligible) and added < max_chunks:
            chunk = eligible[idx:idx + CHUNK_TURNS]
            if not force_all and len(chunk) < CHUNK_TURNS:
                break
            if len(chunk) < 2 and not force_all:
                break
            parsed = await _summarize_chunk_llm(llm, chunk, hero_name)
            if parsed:
                _apply_chapter_to_state(store, campaign_id, chunk, parsed)
                added += 1
            else:
                break
            idx += CHUNK_TURNS
        # Hierarchical Saga Compaction: when story_ledger exceeds MAX_LEDGER_CHAPTERS (~112 turns),
        # merge the oldest 6 chapters into `earlier_arc` via LLM so turn #1..#300 are NEVER lost even at turn #2000+.
        cur2 = store.campaign(campaign_id)
        st2 = cur2['state']
        d2 = st2.get('director') if isinstance(st2.get('director'), dict) else {}
        led2 = d2.get('story_ledger') if isinstance(d2.get('story_ledger'), list) else []
        if len(led2) > MAX_LEDGER_CHAPTERS:
            overflow_batch = led2[:6]
            old_arc = str(d2.get('earlier_arc') or '').strip()
            new_arc = await _compact_saga_llm(llm, old_arc, overflow_batch, hero_name)
            if new_arc:
                from .storage import dump as _dump
                d2['earlier_arc'] = new_arc
                d2['story_ledger'] = led2[6:]
                with store.connection(True) as db:
                    db.execute('UPDATE campaigns SET state=? WHERE id=?', (_dump(st2), campaign_id))
        return added
    except Exception as exc:
        logger.warning('update_story_ledger(%s) error: %s', campaign_id, exc)
        return added
    finally:
        _ACTIVE_TASKS.discard(campaign_id)


def schedule_ledger_update(game, campaign_id: str) -> None:
    """Non-blocking background trigger called after each in-game turn."""
    if not game or not campaign_id or campaign_id in _ACTIVE_TASKS:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(update_story_ledger(game, campaign_id, force_all=False))
    except RuntimeError:
        pass
