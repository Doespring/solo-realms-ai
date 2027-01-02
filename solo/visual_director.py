"""Cached AI visual director for NPC portraits and scene backdrops.

Reuses solo/portrait_gen.py (google/gemini-3.1-flash-image via RouterAI) and
solo/campaign_assets.py with strict caching:
  - Prioritizes existing PDF/uploaded assets before calling any image API.
  - Generates at most 1 image per NPC / 1 backdrop per location.
  - Auto-visuals hook generates at most 1 new image per turn.
  - Gracefully returns None on missing credentials or provider errors.
"""
from __future__ import annotations

import io
import logging
import re
from typing import Any

import httpx

from .campaign_assets import load_manifest, public_asset, save_uploaded_image
from .director import _slug, ensure_director_state, get_director_settings
from .portrait_gen import DEFAULT_IMAGE_MODEL, _extract_image_bytes
from .storage import dump

log = logging.getLogger(__name__)


def _resolve_image_credentials(cloud_settings) -> tuple[str, str] | None:
    """Resolve (base_url, api_key) from per-user BYOK first, then CloudSettings."""
    try:
        from .saas import BYOK_OVERRIDE
        _byok = BYOK_OVERRIDE.get()
        if _byok and _byok[1]:
            return str(_byok[0] or 'https://routerai.ru/api/v1').rstrip('/'), _byok[1]
    except Exception:
        pass
    if not cloud_settings:
        return None
    try:
        if hasattr(cloud_settings, 'configured'):
            profile, api_key = cloud_settings.configured()
            if profile and api_key:
                base_url = str(getattr(profile, 'base_url', '') or 'https://routerai.ru/api/v1').rstrip('/')
                return base_url, api_key
    except Exception:
        pass
    try:
        active_id = getattr(cloud_settings, 'active', None)
        if callable(active_id):
            profile = active_id()
        elif active_id and hasattr(cloud_settings, 'profile'):
            profile = cloud_settings.profile(active_id)
        else:
            profile = None
        if not profile:
            return None
        api_key = None
        if hasattr(cloud_settings, 'vault') and cloud_settings.vault:
            api_key = cloud_settings.vault.get(profile.id)
        elif hasattr(cloud_settings, 'secret'):
            api_key = cloud_settings.secret(profile.id)
        if not api_key:
            return None
        base_url = str(getattr(profile, 'base_url', '') or 'https://routerai.ru/api/v1').rstrip('/')
        return base_url, api_key
    except Exception:
        return None


def _match_existing_asset(store, campaign_id: str, name: str, kinds: tuple[str, ...]) -> str:
    """Find an already uploaded/PDF/generated asset matching entity name & kind."""
    target = str(name or '').strip().lower()
    if len(target) < 3:
        return ''
    stems = [t[:-1] if len(t) >= 5 else t for t in re.findall(r'[\wа-яё]{3,}', target, flags=re.UNICODE)]
    try:
        manifest = load_manifest(store, campaign_id)
        for item in manifest.get('assets') or []:
            if not isinstance(item, dict):
                continue
            kind = str(item.get('kind') or '').lower()
            if kinds and kind not in kinds:
                continue
            blob = f"{item.get('title') or ''} {item.get('description') or ''} {item.get('player_caption') or ''}".lower()
            if target in blob or (stems and all(s in blob for s in stems[:2])):
                pub = public_asset(campaign_id, item)
                return str(pub.get('url') or '')
    except Exception:
        pass
    return ''


async def _call_image_model(
    base_url: str,
    api_key: str,
    prompt: str,
    *,
    model: str = DEFAULT_IMAGE_MODEL,
) -> tuple[bytes, dict[str, Any]]:
    payload = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
        'modalities': ['image', 'text'],
    }
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }
    async with httpx.AsyncClient(timeout=75.0) as client:
        r = await client.post(f'{base_url}/chat/completions', headers=headers, json=payload)
        if r.status_code >= 400:
            raise ValueError(f'HTTP {r.status_code}: {r.text[:200]}')
        data = r.json()
    raw = _extract_image_bytes(data)
    if not raw:
        raise ValueError('Image model returned no image bytes')
    usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
    return raw, usage


def _encode_jpeg(raw_bytes: bytes, max_size: tuple[int, int], *, quality: int = 84, crop_16_9: bool = False) -> bytes:
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
        if crop_16_9:
            w, h = im.size
            target_ratio = 16.0 / 9.0
            cur_ratio = w / float(h or 1)
            if cur_ratio > target_ratio:
                nw = int(h * target_ratio)
                x0 = (w - nw) // 2
                im = im.crop((x0, 0, x0 + nw, h))
            elif cur_ratio < target_ratio:
                nh = int(w / target_ratio)
                y0 = (h - nh) // 2
                im = im.crop((0, y0, w, y0 + nh))
        im.thumbnail(max_size)
        buf = io.BytesIO()
        im.save(buf, format='JPEG', quality=quality, optimize=True)
        return buf.getvalue()
    except Exception:
        return raw_bytes


async def generate_npc_portrait(
    store,
    cloud_settings,
    campaign_id: str,
    npc_key: str,
    *,
    name: str = '',
    role: str = '',
    mood: str = '',
    force: bool = False,
    model: str = DEFAULT_IMAGE_MODEL,
) -> dict[str, Any] | None:
    """Return cached/PDF/generated NPC portrait URL."""
    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
        d = st.get('director') if isinstance(st.get('director'), dict) else {}
        rec = ((d.get('npcs') or {}).get(npc_key)) if isinstance(d.get('npcs'), dict) else None
        resolved_name = name or (rec.get('name') if isinstance(rec, dict) else npc_key)
        resolved_role = role or (rec.get('role') if isinstance(rec, dict) else '')
        existing_url = str(rec.get('portrait_url') or '') if isinstance(rec, dict) else ''

    if existing_url and not force:
        return {'url': existing_url, 'cached': True, 'source': 'director_cache'}

    if not force:
        pdf_url = _match_existing_asset(store, campaign_id, resolved_name, ('npc', 'portrait', 'character', 'handout'))
        if pdf_url:
            _attach_npc_portrait(store, campaign_id, npc_key, resolved_name, pdf_url)
            return {'url': pdf_url, 'cached': True, 'source': 'campaign_asset'}

    creds = _resolve_image_credentials(cloud_settings)
    if not creds:
        return None
    base_url, api_key = creds

    role_part = f', role: {resolved_role}' if resolved_role else ''
    mood_part = f', atmosphere: {mood}' if mood else ''
    prompt = (
        f"Painterly dark fantasy RPG character portrait of {resolved_name}{role_part}{mood_part}. "
        "Head and shoulders, dramatic warm candlelight rim lighting, Baldur's Gate 3 painterly realism style, "
        "expressive face, rich fabric textures, muted atmospheric background, square composition, "
        "NO text, NO letters, NO watermark, NO frame border."
    )
    raw_bytes, usage = await _call_image_model(base_url, api_key, prompt, model=model)
    jpeg = _encode_jpeg(raw_bytes, (512, 512), quality=85)
    saved = save_uploaded_image(
        store,
        campaign_id,
        jpeg,
        f'npc_{_slug(npc_key, "npc")}.jpg',
        kind='npc',
        title=f'NPC: {resolved_name}',
        description=f'Портрет NPC {resolved_name}' + (f' ({resolved_role})' if resolved_role else ''),
        source='ai_npc_portrait',
    )
    url = saved['url']
    _attach_npc_portrait(store, campaign_id, npc_key, resolved_name, url)
    return {'url': url, 'cached': False, 'source': 'generated', 'usage': usage, 'bytes': len(jpeg)}


def _attach_npc_portrait(store, campaign_id: str, npc_key: str, name: str, url: str) -> None:
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        d = ensure_director_state(st)
        rec = d['npcs'].get(npc_key)
        if not isinstance(rec, dict):
            rec = {
                'id': npc_key,
                'name': name,
                'role': '',
                'relation': 0,
                'status': 'жив',
                'facts': [],
                'portrait_url': url,
                'location': str(d['scene'].get('location') or st.get('location') or ''),
                'last_reason': '',
                'updated_turn': 0,
            }
            d['npcs'][npc_key] = rec
        else:
            rec['portrait_url'] = url
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))


async def generate_scene_backdrop(
    store,
    cloud_settings,
    campaign_id: str,
    *,
    location: str,
    mood: str = '',
    weather: str = '',
    time_of_day: str = '',
    force: bool = False,
    model: str = DEFAULT_IMAGE_MODEL,
) -> dict[str, Any] | None:
    """Return cached/PDF/generated 16:9 atmospheric scene backdrop URL."""
    loc = str(location or '').strip()
    if not loc:
        return None
    loc_key = _slug(loc, 'loc')

    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
        d = st.get('director') if isinstance(st.get('director'), dict) else {}
        cached_url = str(((d.get('backdrops_cache') or {}).get(loc_key)) or '')

    if cached_url and not force:
        _attach_scene_backdrop(store, campaign_id, loc_key, cached_url)
        return {'url': cached_url, 'cached': True, 'source': 'director_cache'}

    if not force:
        pdf_url = _match_existing_asset(store, campaign_id, loc, ('location', 'scene', 'illustration'))
        if pdf_url:
            _attach_scene_backdrop(store, campaign_id, loc_key, pdf_url)
            return {'url': pdf_url, 'cached': True, 'source': 'campaign_asset'}

    creds = _resolve_image_credentials(cloud_settings)
    if not creds:
        return None
    base_url, api_key = creds

    extras = ', '.join(x for x in (
        f'mood: {mood}' if mood else '',
        f'time: {time_of_day}' if time_of_day else '',
        f'weather: {weather}' if weather else '',
    ) if x)
    prompt = (
        f"Wide cinematic dark fantasy RPG environment illustration of: {loc}. "
        f"{extras + '. ' if extras else ''}"
        "Atmospheric painterly concept art in Baldur's Gate 3 style, volumetric lighting, rich depth, "
        "16:9 landscape composition, suitable as subtle UI scene banner, NO characters close-up, NO text, NO letters, NO watermark."
    )
    raw_bytes, usage = await _call_image_model(base_url, api_key, prompt, model=model)
    jpeg = _encode_jpeg(raw_bytes, (1024, 576), quality=82, crop_16_9=True)
    saved = save_uploaded_image(
        store,
        campaign_id,
        jpeg,
        f'scene_{loc_key}.jpg',
        kind='location',
        title=f'Сцена: {loc}',
        description=f'Фоновая иллюстрация локации «{loc}»',
        source='ai_scene_backdrop',
    )
    url = saved['url']
    _attach_scene_backdrop(store, campaign_id, loc_key, url)
    return {'url': url, 'cached': False, 'source': 'generated', 'usage': usage, 'bytes': len(jpeg)}


def _attach_scene_backdrop(store, campaign_id: str, loc_key: str, url: str) -> None:
    with store.connection(True) as db:
        camp = store.campaign(campaign_id, db)
        st = camp['state']
        d = ensure_director_state(st)
        d['backdrops_cache'][loc_key] = url
        d['scene']['backdrop_url'] = url
        d['scene']['backdrop_key'] = loc_key
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign_id))


async def maybe_auto_visuals(
    store,
    cloud_settings,
    campaign_id: str,
    director_result: dict[str, Any],
) -> dict[str, Any] | None:
    return None  # Paid image generation is strictly user-initiated
    """Budget-safe hook: at most 1 new image generation per turn (location backdrop first, else NPC portrait)."""
    if not isinstance(director_result, dict):
        return None
    with store.connection(False) as db:
        camp = store.campaign(campaign_id, db)
        st = camp.get('state') or {}
        if not get_director_settings(st).get('auto_visuals', False):
            return None
        d = st.get('director') if isinstance(st.get('director'), dict) else {}
        sc = d.get('scene') if isinstance(d.get('scene'), dict) else {}
        has_bg = bool(sc.get('backdrop_url'))
        loc = str(director_result.get('new_location') or sc.get('location') or st.get('location') or '').strip()
        mood = str(director_result.get('new_mood') or sc.get('mood') or '').strip()
        weather = str(sc.get('weather') or '').strip()
        tod = str(sc.get('time_of_day') or '').strip()

    try:
        if loc and (director_result.get('scene_changed') or not has_bg):
            res = await generate_scene_backdrop(
                store, cloud_settings, campaign_id,
                location=loc, mood=mood, weather=weather, time_of_day=tod,
            )
            if res:
                return {'kind': 'backdrop', **res}
        for npc in (director_result.get('touched_npcs') or []):
            if not npc.get('has_portrait'):
                res = await generate_npc_portrait(
                    store, cloud_settings, campaign_id,
                    npc['key'], name=npc.get('name') or '', role=npc.get('role') or '', mood=mood,
                )
                if res:
                    return {'kind': 'npc_portrait', 'npc': npc.get('name'), **res}
    except Exception as exc:
        log.warning('auto_visuals skipped for %s: %s', campaign_id, exc)
    return None
