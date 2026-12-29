"""World Builder assets: user maps/handouts, free PyMuPDF image extractor, ultra-cheap Vision classifier, and GM Campaign Bible."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from PIL import Image

ALLOWED_KINDS = ('tactical_map', 'world_map', 'handout', 'portrait', 'decor')
KIND_LABELS_RU = {
    'tactical_map': 'Тактическая карта',
    'world_map': 'Карта мира / локации',
    'handout': 'Раздатка',
    'portrait': 'Портрет / иллюстрация',
    'decor': 'Декор',
}
SAFE_ID_RE = re.compile(r'^[a-zA-Z0-9_.-]{1,120}$')


def assets_root(store) -> Path:
    root = Path(store.path).parent / 'campaign-assets'
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_segment(val: str) -> str:
    s = str(val or '').strip()
    if not SAFE_ID_RE.match(s) or '..' in s:
        raise ValueError('Недопустимый идентификатор ассета.')
    return s


def owner_dir(store, owner_id: str) -> Path:
    d = assets_root(store) / _safe_segment(owner_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _manifest_path(store, owner_id: str) -> Path:
    return owner_dir(store, owner_id) / 'manifest.json'


def load_manifest(store, owner_id: str) -> dict[str, Any]:
    mp = _manifest_path(store, owner_id)
    if not mp.exists():
        return {'assets': [], 'bible': None}
    try:
        data = json.loads(mp.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            data.setdefault('assets', [])
            data.setdefault('bible', None)
            return data
    except Exception:
        pass
    return {'assets': [], 'bible': None}


def save_manifest(store, owner_id: str, data: dict[str, Any]) -> None:
    mp = _manifest_path(store, owner_id)
    mp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def public_asset(owner_id: str, item: dict[str, Any]) -> dict[str, Any]:
    out = dict(item)
    out['url'] = f"/api/assets-media/{owner_id}/{item['filename']}"
    out['kind_label'] = KIND_LABELS_RU.get(item.get('kind', 'handout'), 'Раздатка')
    return out



_START_LEVEL_PATTERNS = [
    re.compile(r'(?:стартов\w*|начальн\w*)\s+уров\w*[^\d]{0,16}(\d{1,2})\b', re.I),
    re.compile(r'для\s+(?:персонаж\w*|геро\w*|игрок\w*|парти\w*|групп\w*)[^\d\n]{0,24}(\d{1,2})(?:\s*[-–—]\s*\d{1,2})?(?:-[а-яё]{1,3})?\s*уров', re.I),
    re.compile(r'(?:начинают|стартуют)[^\d\n]{0,24}(?:с|на)\s*(\d{1,2})(?:-[а-яё]{1,3})?\s*уров', re.I),
    re.compile(r'приключени\w*[^\d\n]{0,24}(\d{1,2})(?:\s*[-–—]\s*\d{1,2})?(?:-[а-яё]{1,3})?\s*уров', re.I),
    re.compile(r'уровн[иейя]\s+(?:персонаж\w*|геро\w*)[^\d\n]{0,12}(\d{1,2})\b', re.I),
    re.compile(r'(?:for|designed\s+for|starting\s+at|characters\s+of)\s+(\d{1,2})(?:st|nd|rd|th)?[-\s]*level', re.I),
    re.compile(r'\blevels?\s+(\d{1,2})\s*[-–—]\s*\d{1,2}\b', re.I),
]


def detect_starting_level(text: str) -> int | None:
    """Extract recommended starting character level (1..20) from adventure PDF/text intro."""
    head = str(text or '')[:16000]
    if not head.strip():
        return None
    for pat in _START_LEVEL_PATTERNS:
        m = pat.search(head)
        if m:
            try:
                lvl = int(m.group(1))
                if 1 <= lvl <= 20:
                    return lvl
            except (TypeError, ValueError):
                continue
    return None


def list_assets(store, owner_id: str) -> dict[str, Any]:
    m = load_manifest(store, owner_id)
    return {
        'assets': [public_asset(owner_id, a) for a in m.get('assets') or [] if a.get('kind') != 'decor'],
        'all_assets': [public_asset(owner_id, a) for a in m.get('assets') or []],
        'bible': m.get('bible'),
    }


def save_uploaded_image(
    store,
    owner_id: str,
    raw_bytes: bytes,
    orig_name: str,
    *,
    kind: str = 'handout',
    title: str = '',
    description: str = '',
    source: str = 'upload',
    page: int | None = None,
) -> dict[str, Any]:
    """Validate, optimize (max 1600px JPEG), and store a map or handout image."""
    if not raw_bytes or len(raw_bytes) > 18 * 1024 * 1024:
        raise ValueError('Файл изображения пуст или превышает 18 МБ.')
    eff_kind = kind if kind in ALLOWED_KINDS else 'handout'
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()
    except Exception as exc:
        raise ValueError('Не удалось прочитать изображение (поддерживаются PNG, JPG, WEBP).') from exc

    if img.mode not in ('RGB', 'L'):
        bg = Image.new('RGB', img.size, (22, 18, 14))
        rgba = img.convert('RGBA')
        bg.paste(rgba, mask=rgba.split()[-1])
        img = bg
    else:
        img = img.convert('RGB')

    max_side = 1600
    w, h = img.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
        w, h = img.size

    aid = uuid.uuid4().hex[:12]
    filename = f'{aid}.jpg'
    out_path = owner_dir(store, owner_id) / filename
    img.save(out_path, format='JPEG', quality=86, optimize=True)

    clean_title = (title or Path(orig_name or 'Материал').stem).strip()[:120] or 'Материал'
    item = {
        'id': aid,
        'filename': filename,
        'kind': eff_kind,
        'title': clean_title,
        'description': str(description or '').strip()[:800],
        'player_caption': str(description or '').strip()[:300],
        'width': w,
        'height': h,
        'source': source,
        'page': page,
        'revealed': (source == 'upload'),
        'created': int(time.time()),
    }
    m = load_manifest(store, owner_id)
    m['assets'].append(item)
    save_manifest(store, owner_id, m)
    return public_asset(owner_id, item)


def delete_asset(store, owner_id: str, asset_id: str) -> bool:
    m = load_manifest(store, owner_id)
    kept = []
    removed = None
    for a in m.get('assets') or []:
        if a.get('id') == asset_id:
            removed = a
        else:
            kept.append(a)
    if not removed:
        return False
    m['assets'] = kept
    save_manifest(store, owner_id, m)
    fpath = owner_dir(store, owner_id) / _safe_segment(removed['filename'])
    if fpath.exists():
        try:
            fpath.unlink()
        except Exception:
            pass
    return True


def transfer_assets(store, from_owner: str, to_owner: str) -> dict[str, Any]:
    """Copy draft assets and campaign bible into a newly launched campaign."""
    src_m = load_manifest(store, from_owner)
    if not src_m.get('assets') and not src_m.get('bible'):
        return {'assets': [], 'bible': None}
    src_d = owner_dir(store, from_owner)
    dst_d = owner_dir(store, to_owner)
    dst_m = load_manifest(store, to_owner)
    existing_ids = {a.get('id') for a in dst_m.get('assets') or []}
    for a in src_m.get('assets') or []:
        if a.get('id') in existing_ids:
            continue
        sf = src_d / a['filename']
        df = dst_d / a['filename']
        if sf.exists() and not df.exists():
            shutil.copy2(sf, df)
        dst_m['assets'].append(dict(a))
    if src_m.get('bible'):
        dst_m['bible'] = src_m['bible']
    save_manifest(store, to_owner, dst_m)
    return list_assets(store, to_owner)


def extract_pdf_locally(pdf_bytes: bytes, max_images: int = 12) -> tuple[str, list[dict[str, Any]], int]:
    """0 RUB local extraction via PyMuPDF: extracts full text by pages + embedded maps/handouts (>= 250x250)."""
    import pymupdf

    doc = pymupdf.open(stream=pdf_bytes, filetype='pdf')
    page_count = len(doc)
    text_parts: list[str] = []
    extracted: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    for pno in range(page_count):
        page = doc.load_page(pno)
        ptxt = (page.get_text('text') or '').strip()
        if ptxt:
            text_parts.append(f'--- Страница {pno + 1} ---\n{ptxt}')
        if len(extracted) >= max_images:
            continue
        for img_info in page.get_images(full=True):
            if len(extracted) >= max_images:
                break
            xref = img_info[0]
            try:
                base_img = doc.extract_image(xref)
                raw = base_img.get('image')
                w = int(base_img.get('width') or 0)
                h = int(base_img.get('height') or 0)
                if not raw or w < 250 or h < 250:
                    continue
                ratio = max(w, h) / max(1.0, float(min(w, h)))
                if ratio > 4.2:
                    continue  # skip thin page borders/headers
                digest = hashlib.sha256(raw).hexdigest()
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                extracted.append({
                    'bytes': raw,
                    'page': pno + 1,
                    'width': w,
                    'height': h,
                    'page_hint': ptxt[:260].replace('\n', ' '),
                })
            except Exception:
                continue
    doc.close()
    return '\n\n'.join(text_parts), extracted, page_count


def _image_to_vision_data_url(img_path: Path, max_side: int = 768) -> str:
    img = Image.open(img_path).convert('RGB')
    w, h = img.size
    if max(w, h) > max_side:
        sc = max_side / float(max(w, h))
        img = img.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=76, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/jpeg;base64,{b64}'


async def classify_image_via_vision(cloud_settings, img_path: Path, page: int | None, page_hint: str = '') -> dict[str, Any]:
    """Ultra-cheap Vision classification via RouterAI (qwen/qwen3.7-flash, ~0.03 RUB per image)."""
    import httpx
    p = cloud_settings.profile(cloud_settings.active) if cloud_settings and cloud_settings.active else None
    if not p:
        return {}
    try:
        from .cloud_cost import CostLedger
        from .cloud import CloudLLM
        api_key = cloud_settings.vault.get(p.id)
    except Exception:
        api_key = None
    if not api_key:
        return {}

    vis_model = (getattr(p, 'vision', None) and p.vision.model) or 'qwen/qwen3.7-flash'
    data_url = _image_to_vision_data_url(img_path, max_side=768)
    prompt = (
        'Классифицируй изображение из настольной RPG (D&D) и верни ТОЛЬКО JSON без markdown:\n'
        '{"kind": "tactical_map|world_map|handout|portrait|decor", '
        '"title": "краткое название на русском (3-6 слов)", '
        '"gm_description": "подробное описание для Мастера (комнаты, входы, надписи, детали — 2-3 предложения на русском)", '
        '"player_caption": "короткая подпись для игрока без спойлеров (1 предложение)"}\n'
        f'Страница PDF: {page or "?"}. Контекст рядом: {page_hint[:180]}'
    )
    payload = {
        'model': vis_model,
        'messages': [{
            'role': 'user',
            'content': [
                {'type': 'text', 'text': prompt},
                {'type': 'image_url', 'image_url': {'url': data_url}},
            ],
        }],
        'max_tokens': 240,
        'temperature': 0.15,
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                p.base_url.rstrip('/') + '/chat/completions',
                headers={'Authorization': f'Bearer {api_key}'},
                json=payload,
            )
            if r.status_code != 200:
                return {}
            txt = (((r.json().get('choices') or [{}])[0].get('message') or {}).get('content') or '').strip()
            if txt.startswith('```'):
                txt = txt.strip('`').lstrip('json').strip()
            m_obj = re.search(r'\{.*\}', txt, re.S)
            if not m_obj:
                return {}
            data = json.loads(m_obj.group(0))
            kind = str(data.get('kind') or 'handout')
            if kind not in ALLOWED_KINDS:
                kind = 'handout'
            return {
                'kind': kind,
                'title': str(data.get('title') or '').strip()[:120],
                'description': str(data.get('gm_description') or '').strip()[:800],
                'player_caption': str(data.get('player_caption') or '').strip()[:300],
            }
    except Exception:
        return {}


def _sample_text_for_bible(full_text: str, budget_chars: int = 24000) -> str:
    s = str(full_text or '').strip()
    if len(s) <= budget_chars:
        return s
    # Take beginning (intro/hook), middle slices, and ending so AI sees the whole arc cheaply
    head = s[:10000]
    mid_start = len(s) // 2 - 4000
    mid = s[max(10000, mid_start):max(10000, mid_start) + 8000]
    tail = s[-6000:]
    return f'{head}\n\n[...середина книги...]\n\n{mid}\n\n[...финал книги...]\n\n{tail}'


async def build_campaign_bible(
    game,
    title: str,
    description: str,
    gm_notes: str,
    book_text: str,
    assets_list: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Build a compact GM-only Campaign Bible (chapters, locations, NPCs, secrets, handout cues) using DeepSeek 1214 (~1-2 RUB)."""
    if not getattr(game, 'llm', None) or not hasattr(game.llm, 'stream'):
        return None
    sampled = _sample_text_for_bible(book_text, budget_chars=24000)
    asset_lines = [
        f"- [{a['id']}] ({KIND_LABELS_RU.get(a.get('kind', 'handout'), 'Материал')}, стр. {a.get('page') or 'польз.'}): {a.get('title')} — {a.get('description', '')[:160]}"
        for a in assets_list if a.get('kind') != 'decor'
    ]
    system = (
        'Ты опытный ведущий D&D 2024. На основе материалов приключения составь компактную «Библию кампании» '
        'ДЛЯ САМОГО МАСТЕРА (скрытый план повествования) на русском языке. Будь лаконичен (3-5 глав, 4-6 ключевых локаций, 4-6 NPC, до 6 раздаток, по 1-2 предложения в каждом поле), чтобы JSON гарантированно завершился. Верни ТОЛЬКО валидный JSON без markdown:\n'
        '{"premise": "главная завязка и конфликт (2-3 предложения)", "starting_level": 1, '
        '"chapters": [{"title": "глава/акт", "goal": "что происходит и к чему ведёт"}], '
        '"locations": [{"name": "локация", "atmosphere": "что видит игрок", "gm_secret": "тайна для Мастера"}], '
        '"npcs": [{"name": "имя NPC", "role": "роль и характер", "secret": "скрытый мотив"}], '
        '"handout_cues": [{"asset_id": "id", "when_to_show": "в какой сцене показать игроку"}]}'
    )
    user_msg = (
        f'Название: {title or "Без названия"}\n'
        f'Завязка игрока: {description or "—"}\n'
        f'Заметки для Мастера: {gm_notes or "—"}\n'
        f'Доступные карты и раздатки:\n' + ('\n'.join(asset_lines) if asset_lines else 'нет') + '\n\n'
        f'Текст книги/модуля:\n{sampled or "(без книги — построй каркас по завязке)"}'
    )
    bible_schema = {
        'type': 'object',
        'properties': {
            'premise': {'type': 'string'},
            'starting_level': {'type': 'integer'},
            'chapters': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {'title': {'type': 'string'}, 'goal': {'type': 'string'}},
                    'required': ['title', 'goal'],
                    'additionalProperties': False,
                },
            },
            'locations': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {'name': {'type': 'string'}, 'atmosphere': {'type': 'string'}, 'gm_secret': {'type': 'string'}},
                    'required': ['name', 'atmosphere', 'gm_secret'],
                    'additionalProperties': False,
                },
            },
            'npcs': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {'name': {'type': 'string'}, 'role': {'type': 'string'}, 'secret': {'type': 'string'}},
                    'required': ['name', 'role', 'secret'],
                    'additionalProperties': False,
                },
            },
            'handout_cues': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {'asset_id': {'type': 'string'}, 'when_to_show': {'type': 'string'}},
                    'required': ['asset_id', 'when_to_show'],
                    'additionalProperties': False,
                },
            },
        },
        'required': ['premise', 'starting_level', 'chapters', 'locations', 'npcs', 'handout_cues'],
        'additionalProperties': False,
    }
    try:
        chunks = [
            c if isinstance(c, str) else str(c.get('text', '') if isinstance(c, dict) else c)
            async for c in game.llm.stream(system, user_msg, mode='preparation_world', max_tokens=1800, temperature=0.2, grammar=bible_schema)
        ]
        txt = ''.join(chunks).strip()
        if txt.startswith('```'):
            txt = txt.strip('`').lstrip('json').strip()
        m_obj = re.search(r'\{.*\}', txt, re.S)
        if not m_obj:
            return None
        return json.loads(m_obj.group(0))
    except Exception:
        return None


async def process_pdf_upload(
    store,
    cloud_settings,
    game,
    owner_id: str,
    pdf_bytes: bytes,
    filename: str,
    *,
    title: str = '',
    description: str = '',
    gm_notes: str = '',
    run_vision: bool = True,
    run_bible: bool = True,
) -> dict[str, Any]:
    """Full low-cost pipeline: 0-RUB PyMuPDF extraction -> cheap qwen3.7-flash Vision -> DeepSeek 1214 Campaign Bible."""
    full_text, raw_imgs, page_count = await asyncio.to_thread(extract_pdf_locally, pdf_bytes, 12)
    saved_items: list[dict[str, Any]] = []
    for raw_item in raw_imgs:
        try:
            saved = save_uploaded_image(
                store, owner_id, raw_item['bytes'],
                f"page_{raw_item['page']}.jpg",
                kind='handout',
                title=f"Иллюстрация со стр. {raw_item['page']}",
                description='',
                source='pdf',
                page=raw_item['page'],
            )
            saved['_page_hint'] = raw_item.get('page_hint', '')
            saved_items.append(saved)
        except Exception:
            continue

    # Run ultra-cheap Vision classification in parallel (max 4 concurrent)
    if run_vision and saved_items and cloud_settings:
        sem = asyncio.Semaphore(4)
        odir = owner_dir(store, owner_id)

        async def _cls(it):
            async with sem:
                info = await classify_image_via_vision(cloud_settings, odir / it['filename'], it.get('page'), it.get('_page_hint', ''))
                return it['id'], info

        cls_results = await asyncio.gather(*(_cls(it) for it in saved_items))
        by_id = {aid: info for aid, info in cls_results if info}
        if by_id:
            m = load_manifest(store, owner_id)
            for a in m['assets']:
                info = by_id.get(a['id'])
                if info:
                    a['kind'] = info.get('kind') or a['kind']
                    if info.get('title'):
                        a['title'] = info['title']
                    if info.get('description'):
                        a['description'] = info['description']
                    if info.get('player_caption'):
                        a['player_caption'] = info['player_caption']
            save_manifest(store, owner_id, m)

    cur_data = list_assets(store, owner_id)
    bible = None
    if run_bible:
        bible = await build_campaign_bible(game, title, description, gm_notes, full_text, cur_data['assets'])
    detected_lvl = detect_starting_level(full_text)
    bible_lvl = None
    if isinstance(bible, dict):
        try:
            bl = int(bible.get('starting_level') or 0)
            if 1 <= bl <= 20:
                bible_lvl = bl
        except (TypeError, ValueError):
            pass
    starting_level = detected_lvl or bible_lvl or 1
    m = load_manifest(store, owner_id)
    if bible:
        m['bible'] = bible
        cur_data['bible'] = bible
    m['starting_level'] = starting_level
    save_manifest(store, owner_id, m)

    return {
        'pages': page_count,
        'text_chars': len(full_text),
        'extracted_count': len(cur_data['assets']),
        'assets': cur_data['assets'],
        'bible': cur_data['bible'],
        'starting_level': starting_level,
    }
