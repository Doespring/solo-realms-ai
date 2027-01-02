"""Recap ("Previously on...") generator and standalone HTML/PDF Chronicle export.

Strictly spoiler-free: excludes private_facts, campaign_bible, hidden GM notes.
HTML export is self-contained with embedded base64 images and zero scripts/CDNs.
PDF export uses PyMuPDF with the project's bundled Cyrillic book/UI fonts.
"""
from __future__ import annotations

import base64
import html
import mimetypes
import time
from pathlib import Path
from typing import Any

from .campaign_assets import assets_root
from .director import director_public_snapshot, ensure_director_state, strip_director_tags
from .storage import dump

FONTS_DIR = Path(__file__).resolve().parent.parent / 'web' / 'visual' / 'fonts'


def _read_asset_data_uri(store, campaign_id: str, url: str) -> tuple[str, bytes | None, str]:
    """Resolve a local /api/assets-media/{owner}/{file} URL to (data_uri, raw_bytes, mime)."""
    u = str(url or '').strip()
    if not u.startswith('/api/assets-media/'):
        return '', None, ''
    parts = u[len('/api/assets-media/'):].split('/')
    if len(parts) != 2:
        return '', None, ''
    owner_seg, fname = parts
    if '..' in owner_seg or '..' in fname or '/' in fname or '\\' in fname:
        return '', None, ''
    fpath = assets_root(store) / owner_seg / fname
    if not fpath.is_file():
        return '', None, ''
    try:
        raw = fpath.read_bytes()
        mime = mimetypes.guess_type(str(fpath))[0] or 'image/jpeg'
        b64 = base64.b64encode(raw).decode('ascii')
        return f'data:{mime};base64,{b64}', raw, mime
    except Exception:
        return '', None, ''


def build_chronicle_data(store, campaign_id: str) -> dict[str, Any]:
    """Assemble spoiler-free chronicle structure for recap & HTML/PDF export."""
    snap = director_public_snapshot(store, campaign_id)
    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
        hero = st.get('hero') or {}
        ev_rows = db.execute(
            """SELECT e.id, e.seq, COALESCE(a.original, '') AS prompt, e.narrative, e.created
               FROM events e
               LEFT JOIN actions a ON a.id = e.action
               WHERE e.campaign=? AND e.undone=0
               ORDER BY e.seq ASC""",
            (campaign_id,),
        ).fetchall()

        chapters: list[dict[str, Any]] = []
        for r in ev_rows:
            nt = strip_director_tags(str(r['narrative'] or ''), drop_show_asset=True, drop_incomplete=True)
            pr = str(r['prompt'] or '').strip()
            if not nt and not pr:
                continue
            chapters.append({
                'seq': int(r['seq'] or 0),
                'action': pr[:400],
                'narrative': nt[:3000],
                'created': float(r['created'] or 0),
            })

    nat_hero = ((((st.get('nat20') or {}).get('runtime') or {}).get('hero')) or {})
    level = int(nat_hero.get('character_level') or hero.get('level') or 1)
    species = str(hero.get('species') or nat_hero.get('species_slug') or '')
    klass = str(hero.get('class_name') or hero.get('class') or '')
    bg_text = str(hero.get('background_story') or hero.get('biography') or '').strip()[:1500]
    portrait_url = str(hero.get('custom_portrait_url') or hero.get('portrait_url') or '')

    return {
        'campaign_id': campaign_id,
        'title': str(camp.get('name') or 'Хроника приключения'),
        'version': int(camp.get('version') or 0),
        'exported_at': time.strftime('%d.%m.%Y %H:%M'),
        'hero': {
            'name': str(hero.get('name') or 'Безымянный герой'),
            'species': species,
            'class_name': klass,
            'level': level,
            'biography': bg_text,
            'portrait_url': portrait_url,
        },
        'scene': snap['scene'],
        'npcs': snap['npcs'],
        'quests': snap['quests'],
        'memories': snap['memories'],
        'acts_progress': snap['acts_progress'],
        'chapters': chapters,
    }


def build_recap_deterministic(data: dict[str, Any]) -> str:
    """Fast local fallback recap when LLM is unavailable."""
    sc = data.get('scene') or {}
    hero = data.get('hero') or {}
    active_q = [q['title'] for q in (data.get('quests') or []) if q.get('status') == 'active'][:3]
    done_q = [q['title'] for q in (data.get('quests') or []) if q.get('status') == 'done'][:2]
    met = [n['name'] for n in (data.get('npcs') or [])][:4]
    chapters = data.get('chapters') or []

    lines = [
        f"{hero.get('name') or 'Герой'} (ур. {hero.get('level') or 1}) сейчас находится в локации «{sc.get('location') or data.get('title')}»."
    ]
    if met:
        lines.append('Встреченные персонажи: ' + ', '.join(met) + '.')
    if done_q:
        lines.append('Уже завершено: ' + '; '.join(done_q) + '.')
    if active_q:
        lines.append('Активные задачи: ' + '; '.join(active_q) + '.')
    if chapters:
        last_n = chapters[-1]['narrative']
        snippet = last_n[:260].rsplit(' ', 1)[0] + ('…' if len(last_n) > 260 else '')
        if snippet:
            lines.append('Последнее, что произошло: ' + snippet)
    return ' '.join(lines)


async def generate_campaign_recap(store, game, campaign_id: str, *, force: bool = False) -> dict[str, Any]:
    """Generate and cache a concise cinematic 'Previously on...' recap."""
    data = build_chronicle_data(store, campaign_id)
    version = data['version']

    if not force:
        with store.connection(False) as db:
            st = (store.campaign(campaign_id, db).get('state') or {})
            recap = ((st.get('director') or {}).get('last_recap') or {})
            if recap.get('text') and int(recap.get('version') or 0) == version:
                return {
                    'text': str(recap['text']),
                    'version': version,
                    'cached': True,
                    'scene': data['scene'],
                    'turn_count': len(data['chapters']),
                }

    recap_text = ''
    if len(data['chapters']) >= 1 and getattr(game, 'llm', None) is not None and callable(getattr(game.llm, 'stream', None)):
        try:
            tail = data['chapters'][-8:]
            digest = '\n\n'.join(
                f"Ход {c['seq']}: {c['action']}\nОтвет: {c['narrative'][:450]}"
                for c in tail
            )
            quests_str = ', '.join(q['title'] for q in (data.get('quests') or []) if q.get('status') == 'active') or 'нет'
            npcs_str = ', '.join(f"{n['name']} ({n['attitude']})" for n in (data.get('npcs') or [])[:6]) or 'нет'
            system = (
                'Ты — рассказчик настольной RPG. Напиши кинематографическую сводку «В предыдущей серии…» '
                'на русском языке: ровно 3–5 ёмких предложений, живой литературный слог, без списков, '
                'без спойлеров, без выдумывания новых фактов и без обращения к правилам/числам.'
            )
            user = (
                f"Кампания: {data['title']}\n"
                f"Герой: {data['hero']['name']} (ур. {data['hero']['level']})\n"
                f"Текущая локация: {data['scene'].get('location')}\n"
                f"Активные задачи: {quests_str}\n"
                f"Встреченные NPC: {npcs_str}\n\n"
                f"Последние сцены:\n{digest}"
            )
            chunks = []
            async for ch in game.llm.stream(system, user, mode='narrator', max_tokens=360, temperature=0.45):
                chunks.append(ch if isinstance(ch, str) else str(ch))
            candidate = strip_director_tags(''.join(chunks), drop_show_asset=True, drop_incomplete=True).strip()
            if len(candidate) >= 40:
                recap_text = candidate[:1200]
        except Exception:
            recap_text = ''

    if not recap_text:
        recap_text = build_recap_deterministic(data)

    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        d = ensure_director_state(st)
        d['last_recap'] = {
            'version': version,
            'text': recap_text,
            'generated_at': round(time.time(), 1),
        }
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))

    return {
        'text': recap_text,
        'version': version,
        'cached': False,
        'scene': data['scene'],
        'turn_count': len(data['chapters']),
    }


def render_chronicle_html(data: dict[str, Any], store=None, campaign_id: str | None = None, *, standalone: bool = True) -> str:
    """Render a self-contained offline HTML chronicle book (zero scripts, zero external URLs)."""
    esc = html.escape
    hero = data.get('hero') or {}
    sc = data.get('scene') or {}

    hero_img = ''
    if store and campaign_id and hero.get('portrait_url'):
        uri, _, _ = _read_asset_data_uri(store, campaign_id, hero['portrait_url'])
        if uri:
            hero_img = f'<img class="portrait" src="{uri}" alt="{esc(hero.get("name") or "Герой")}">'

    backdrop_img = ''
    if store and campaign_id and sc.get('backdrop_url'):
        uri, _, _ = _read_asset_data_uri(store, campaign_id, sc['backdrop_url'])
        if uri:
            backdrop_img = f'<img class="banner" src="{uri}" alt="{esc(sc.get("location") or "")}">'

    npc_cards = []
    for n in (data.get('npcs') or []):
        p_html = ''
        if store and campaign_id and n.get('portrait_url'):
            uri, _, _ = _read_asset_data_uri(store, campaign_id, n['portrait_url'])
            if uri:
                p_html = f'<img class="npc-ava" src="{uri}" alt="{esc(n["name"])}">'
        facts_html = ''.join(f'<li>{esc(f)}</li>' for f in (n.get('facts') or [])[:4])
        rel_str = f"отношение {n.get('relation', 0):+d} ({n.get('attitude') or 'нейтрален'})"
        npc_cards.append(
            f'<div class="npc">{p_html}<div><h3>{esc(n["name"])}</h3>'
            f'<p class="meta">{esc(" · ".join(x for x in (n.get("role"), n.get("status"), rel_str) if x))}</p>'
            + (f'<ul>{facts_html}</ul>' if facts_html else '')
            + '</div></div>'
        )

    quest_items = []
    for q in (data.get('quests') or []):
        st_ru = {'active': 'Активен', 'done': 'Завершён', 'failed': 'Провален'}.get(q.get('status'), q.get('status'))
        quest_items.append(
            f'<li><strong>{esc(q["title"])}</strong> <span class="badge">{esc(st_ru)}</span>'
            + (f' — {esc(q["note"])}' if q.get('note') else '')
            + '</li>'
        )

    mem_items = ''.join(f'<li>{esc(m["content"])}</li>' for m in (data.get('memories') or [])[:12])

    chapter_blocks = []
    for ch in (data.get('chapters') or []):
        paras = ''.join(f'<p>{esc(p.strip())}</p>' for p in ch['narrative'].split('\n\n') if p.strip())
        act_html = f'<div class="act"><strong>Действие:</strong> {esc(ch["action"])}</div>' if ch.get('action') else ''
        chapter_blocks.append(f'<article class="chapter"><div class="ch-num">Ход {ch["seq"]}</div>{act_html}{paras}</article>')

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(data['title'])} — Хроника Solo Realms AI</title>
{('<link rel="stylesheet" href="/static/v2/chronicle-share.css?v=r361" />' if not standalone else '''<style>
  body { margin:0; background:#f6f1e7; color:#1f1a16; font-family:Georgia,'Times New Roman',serif; line-height:1.68; }
  .wrap { max-width:820px; margin:0 auto; padding:36px 24px 72px; }
  header { border-bottom:2px solid #c7b89c; padding-bottom:22px; margin-bottom:28px; }
  .eyebrow { font-family:system-ui,sans-serif; font-size:12px; letter-spacing:.12em; text-transform:uppercase; color:#6d5b45; }
  h1 { font-size:34px; margin:8px 0 6px; }
  h2 { font-size:22px; margin:34px 0 12px; border-bottom:1px solid #d9cbb2; padding-bottom:6px; }
  h3 { margin:0 0 4px; font-size:17px; }
  .meta { font-family:system-ui,sans-serif; font-size:13px; color:#6b5c4d; margin:0; }
  .banner { width:100%; border-radius:12px; max-height:300px; object-fit:cover; margin:16px 0; }
  .hero-box { display:flex; gap:18px; align-items:flex-start; background:#fffaf0; border:1px solid #e0d4be; border-radius:12px; padding:18px; }
  .portrait { width:112px; height:112px; object-fit:cover; border-radius:10px; flex-shrink:0; border:1px solid #c7b89c; }
  .npc { display:flex; gap:14px; background:#fffaf0; border:1px solid #e0d4be; border-radius:10px; padding:14px; margin-bottom:10px; }
  .npc-ava { width:64px; height:64px; object-fit:cover; border-radius:8px; flex-shrink:0; }
  .badge { font-family:system-ui,sans-serif; font-size:11px; padding:2px 8px; border-radius:999px; background:#e7dcc7; color:#4f3e2b; }
  .chapter { margin-bottom:24px; padding:18px 20px; background:#fffdf8; border-left:3px solid #b88b4a; border-radius:4px 10px 10px 4px; }
  .ch-num { font-family:system-ui,sans-serif; font-size:11px; letter-spacing:.08em; text-transform:uppercase; color:#8e6b35; margin-bottom:6px; }
  .act { font-family:system-ui,sans-serif; font-size:13px; color:#57493d; background:#f3ead8; padding:8px 12px; border-radius:6px; margin-bottom:12px; }
  footer { margin-top:48px; padding-top:16px; border-top:1px solid #d9cbb2; font-family:system-ui,sans-serif; font-size:12px; color:#7c6d5f; text-align:center; }
  @media print { body { background:#fff; } .chapter,.hero-box,.npc { break-inside:avoid; } }
</style>''')}
</head>
<body>
<div class="wrap">
  <header>
    <div class="eyebrow">Solo Realms AI · Книга Хроники</div>
    <h1>{esc(data['title'])}</h1>
    <p class="meta">Сцена: {esc(sc.get('location') or '—')} · Ходов: {len(data.get('chapters') or [])} · Выгружено: {esc(data['exported_at'])}</p>
    {backdrop_img}
  </header>

  <section class="hero-box">
    {hero_img}
    <div>
      <h2>{esc(hero.get('name') or 'Герой')}</h2>
      <p class="meta">Уровень {hero.get('level') or 1} {esc(' · '.join(x for x in (hero.get('species'), hero.get('class_name')) if x))}</p>
      {f'<p>{esc(hero["biography"])}</p>' if hero.get('biography') else ''}
    </div>
  </section>

  {f'<section><h2>Встреченные персонажи</h2>{"".join(npc_cards)}</section>' if npc_cards else ''}
  {f'<section><h2>Квесты и зацепки</h2><ul>{"".join(quest_items)}</ul></section>' if quest_items else ''}
  {f'<section><h2>Ключевые события памяти</h2><ul>{mem_items}</ul></section>' if mem_items else ''}

  <section>
    <h2>Летопись ходов</h2>
    {"".join(chapter_blocks) if chapter_blocks else '<p class="meta">Пока нет записанных ходов.</p>'}
  </section>

  <footer>Сформировано в Solo Realms AI · Без спойлеров и скрытых заметок Мастера</footer>
</div>
</body>
</html>"""


def render_chronicle_pdf(data: dict[str, Any], store=None, campaign_id: str | None = None) -> bytes:
    """Render an illustrated multi-page Cyrillic PDF Chronicle via PyMuPDF."""
    import pymupdf

    doc = pymupdf.open()
    font_body = str(FONTS_DIR / 'book-regular.ttf')
    font_bold = str(FONTS_DIR / 'ui-bold.ttf')
    font_italic = str(FONTS_DIR / 'book-italic.ttf')
    use_body = 'book' if Path(font_body).is_file() else 'helv'
    use_bold = 'uibold' if Path(font_bold).is_file() else 'helv'
    use_italic = 'bookit' if Path(font_italic).is_file() else use_body

    page_w, page_h = 595, 842  # A4
    margin_x, margin_y = 48, 52
    usable_w = page_w - 2 * margin_x

    def new_page():
        pg = doc.new_page(width=page_w, height=page_h)
        if use_body == 'book':
            pg.insert_font(fontname='book', fontfile=font_body)
        if use_bold == 'uibold':
            pg.insert_font(fontname='uibold', fontfile=font_bold)
        if use_italic == 'bookit':
            pg.insert_font(fontname='bookit', fontfile=font_italic)
        # Subtle warm parchment tint
        pg.draw_rect(pymupdf.Rect(0, 0, page_w, page_h), color=None, fill=(0.975, 0.958, 0.922))
        pg.draw_rect(pymupdf.Rect(24, 24, page_w - 24, page_h - 24), color=(0.78, 0.72, 0.62), width=0.6)
        return pg

    _font_cache = {
        'book': pymupdf.Font(fontfile=font_body) if use_body == 'book' else pymupdf.Font('helv'),
        'uibold': pymupdf.Font(fontfile=font_bold) if use_bold == 'uibold' else pymupdf.Font('helv'),
        'bookit': pymupdf.Font(fontfile=font_italic) if use_italic == 'bookit' else pymupdf.Font('helv'),
        'helv': pymupdf.Font('helv'),
    }

    def draw_wrapped(pg, y: float, text: str, *, fontsize: float = 10.5, fontname: str = use_body,
                     color=(0.14, 0.11, 0.09), line_gap: float = 1.42, x: float = margin_x, width: float = usable_w):
        clean = str(text or '').strip()
        if not clean:
            return pg, y
        fobj = _font_cache.get(fontname) or _font_cache['helv']
        paras = [p.strip() for p in clean.split('\n') if p.strip()]
        for p in paras:
            words = p.split()
            lines: list[str] = []
            cur = ''
            for w in words:
                cand = (cur + ' ' + w).strip()
                if cur and _font_cache[fontname].text_length(cand, fontsize=fontsize) > width:
                    lines.append(cur)
                    cur = w
                else:
                    cur = cand
            if cur:
                lines.append(cur)
            step = fontsize * line_gap
            for ln in lines:
                if y + step > page_h - margin_y:
                    pg = new_page()
                    y = margin_y
                pg.insert_text(pymupdf.Point(x, y + fontsize), ln, fontname=fontname, fontsize=fontsize, color=color)
                y += step
            y += fontsize * 0.4
        return pg, y

    # Cover / Header Page
    pg = new_page()
    y = margin_y
    pg.insert_text(pymupdf.Point(margin_x, y + 10), 'SOLO REALMS AI · КНИГА ХРОНИКИ', fontname=use_bold, fontsize=9, color=(0.52, 0.39, 0.22))
    y += 28
    pg, y = draw_wrapped(pg, y, data['title'], fontsize=24, fontname=use_bold, color=(0.12, 0.09, 0.07), line_gap=1.2)
    sc = data.get('scene') or {}
    hero = data.get('hero') or {}
    pg, y = draw_wrapped(
        pg, y + 2,
        f"Локация: {sc.get('location') or '—'} · Ходов: {len(data.get('chapters') or [])} · {data['exported_at']}",
        fontsize=9.5, fontname=use_body, color=(0.42, 0.36, 0.29),
    )
    y += 8

    # Optional backdrop image on cover
    if store and campaign_id and sc.get('backdrop_url'):
        _, img_bytes, _ = _read_asset_data_uri(store, campaign_id, sc['backdrop_url'])
        if img_bytes:
            try:
                rect = pymupdf.Rect(margin_x, y, page_w - margin_x, y + 210)
                pg.insert_image(rect, stream=img_bytes, keep_proportion=True)
                y += 224
            except Exception:
                pass

    # Hero card
    pg.draw_line(pymupdf.Point(margin_x, y), pymupdf.Point(page_w - margin_x, y), color=(0.75, 0.67, 0.54), width=0.8)
    y += 14
    hero_x = margin_x
    hero_w = usable_w
    if store and campaign_id and hero.get('portrait_url'):
        _, p_bytes, _ = _read_asset_data_uri(store, campaign_id, hero['portrait_url'])
        if p_bytes:
            try:
                pg.insert_image(pymupdf.Rect(margin_x, y, margin_x + 86, y + 86), stream=p_bytes, keep_proportion=True)
                hero_x = margin_x + 102
                hero_w = usable_w - 102
            except Exception:
                pass
    pg, hy = draw_wrapped(pg, y, f"Герой: {hero.get('name') or 'Герой'}", fontsize=14, fontname=use_bold, x=hero_x, width=hero_w)
    meta_hero = f"Уровень {hero.get('level') or 1}"
    if hero.get('species') or hero.get('class_name'):
        meta_hero += ' · ' + ' '.join(x for x in (hero.get('species'), hero.get('class_name')) if x)
    pg, hy = draw_wrapped(pg, hy, meta_hero, fontsize=10, fontname=use_italic, color=(0.35, 0.28, 0.22), x=hero_x, width=hero_w)
    if hero.get('biography'):
        pg, hy = draw_wrapped(pg, hy + 2, hero['biography'][:550], fontsize=9.5, x=hero_x, width=hero_w)
    y = max(hy + 12, y + 102)

    # NPCs section
    if data.get('npcs'):
        pg.draw_line(pymupdf.Point(margin_x, y), pymupdf.Point(page_w - margin_x, y), color=(0.75, 0.67, 0.54), width=0.6)
        y += 12
        pg, y = draw_wrapped(pg, y, 'Встреченные персонажи', fontsize=14, fontname=use_bold)
        for n in data['npcs']:
            line = f"• {n['name']} — {n.get('attitude') or 'нейтрален'} ({n.get('relation', 0):+d}), {n.get('status') or 'жив'}"
            if n.get('role'):
                line += f" [{n['role']}]"
            pg, y = draw_wrapped(pg, y, line, fontsize=10, fontname=use_bold, line_gap=1.25)
            for f in (n.get('facts') or [])[:3]:
                pg, y = draw_wrapped(pg, y, f"  — {f}", fontsize=9.5, x=margin_x + 12, width=usable_w - 12, line_gap=1.3)

    # Quests section
    if data.get('quests'):
        y += 8
        pg, y = draw_wrapped(pg, y, 'Квесты и зацепки', fontsize=14, fontname=use_bold)
        for q in data['quests']:
            st_ru = {'active': 'активен', 'done': 'завершён', 'failed': 'провален'}.get(q.get('status'), q.get('status'))
            line = f"• {q['title']} ({st_ru})" + (f" — {q['note']}" if q.get('note') else '')
            pg, y = draw_wrapped(pg, y, line, fontsize=10, line_gap=1.3)

    # Chapters
    pg = new_page()
    y = margin_y
    pg, y = draw_wrapped(pg, y, 'Летопись ходов', fontsize=16, fontname=use_bold)
    y += 4
    for ch in (data.get('chapters') or []):
        if y > page_h - 140:
            pg = new_page()
            y = margin_y
        pg, y = draw_wrapped(pg, y, f"Ход {ch['seq']}", fontsize=10, fontname=use_bold, color=(0.56, 0.39, 0.16), line_gap=1.2)
        if ch.get('action'):
            pg, y = draw_wrapped(pg, y, f"Действие: {ch['action']}", fontsize=9.5, fontname=use_italic, color=(0.32, 0.27, 0.22), line_gap=1.3)
        pg, y = draw_wrapped(pg, y, ch['narrative'], fontsize=10.2, fontname=use_body, line_gap=1.42)
        pg.draw_line(pymupdf.Point(margin_x, y + 2), pymupdf.Point(page_w - margin_x, y + 2), color=(0.86, 0.81, 0.72), width=0.5)
        y += 12

    try:
        doc.subset_fonts()
    except Exception:
        pass
    out = doc.tobytes(deflate=True, garbage=3)
    doc.close()
    return out
