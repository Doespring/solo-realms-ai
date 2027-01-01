"""Adaptive AI hero portrait generation via RouterAI (google/gemini-3.1-flash-image) (r350)."""
from __future__ import annotations

import base64
import io
import re
from typing import Any

import httpx

DEFAULT_IMAGE_MODEL = 'google/gemini-3.1-flash-image'


def build_hero_portrait_prompt(
    hero: dict[str, Any],
    build: dict[str, Any] | None = None,
    inventory: list[dict[str, Any]] | None = None,
    gender: str = '',
) -> str:
    b = build if isinstance(build, dict) else {}
    sp = str(b.get('species_slug') or hero.get('species') or hero.get('race') or 'human').strip()
    cls = str(b.get('class_slug') or b.get('class') or hero.get('class_name') or hero.get('klass') or 'adventurer').strip()
    g_raw = str(gender or hero.get('gender') or '').strip().lower()
    if g_raw in ('f', 'female', 'ж', 'жен'):
        g_word = 'female'
    elif g_raw in ('m', 'male', 'м', 'муж'):
        g_word = 'male'
    else:
        bg_l = str(hero.get('background') or '').lower()
        f_hits = len(re.findall(r'(?:она|её|родилась|оказалась|шла|беспризорница|проклятая)', bg_l))
        m_hits = len(re.findall(r'(?:он|его|родился|оказался|шёл|беспризорник|проклятый)', bg_l))
        g_word = 'female' if f_hits > m_hits else 'male'

    gear_names: list[str] = []
    for it in (inventory or []):
        if isinstance(it, dict) and (it.get('equipped') or it.get('slot')):
            nm = str(it.get('name') or it.get('slug') or '').strip()
            if nm and nm not in gear_names:
                gear_names.append(nm)
        if len(gear_names) >= 3:
            break
    gear_part = f', wearing/holding {", ".join(gear_names)}' if gear_names else ''

    bg_snippet = str(hero.get('background') or '').strip().replace('\n', ' ')
    bg_snippet = re.sub(r'[#*_`]+', '', bg_snippet)
    bg_snippet = re.sub(r'\s+', ' ', bg_snippet)[:380]
    lore_part = f' Character visual mood & details from backstory: {bg_snippet}.' if bg_snippet else ''

    return (
        f"Painterly Baldur's Gate 3 oil-painting bust portrait of a {g_word} {sp} {cls}{gear_part}, "
        f"rich medieval dark-fantasy lighting, warm candlelight rim light, atmospheric blurred tavern/road background, "
        f"expressive face, high detail, no text, no watermark, no frame.{lore_part}"
    )


def _extract_image_bytes(resp_json: dict[str, Any]) -> bytes | None:
    """Extract raw image bytes from OpenRouter/RouterAI chat/completions image response."""
    choices = resp_json.get('choices') or []
    if not choices:
        return None
    msg = (choices[0] or {}).get('message') or {}

    # Format 1: message.images = [{image_url: {url: "data:image/png;base64,..."}}]
    for img in (msg.get('images') or []):
        url = ''
        if isinstance(img, dict):
            iu = img.get('image_url')
            if isinstance(iu, dict):
                url = str(iu.get('url') or '')
            elif isinstance(iu, str):
                url = iu
            else:
                url = str(img.get('url') or '')
        if url.startswith('data:image/') and ';base64,' in url:
            return base64.b64decode(url.split(';base64,', 1)[1])

    # Format 2: message.content list with image_url / inline_data
    content = msg.get('content')
    if isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            iu = part.get('image_url')
            if isinstance(iu, dict):
                u = str(iu.get('url') or '')
                if u.startswith('data:image/') and ';base64,' in u:
                    return base64.b64decode(u.split(';base64,', 1)[1])
            b64 = part.get('b64_json') or (part.get('inline_data') or {}).get('data')
            if b64:
                return base64.b64decode(b64)
    elif isinstance(content, str):
        m = re.search(r'data:image/[a-zA-Z0-9+.-]+;base64,([A-Za-z0-9+/=]+)', content)
        if m:
            return base64.b64decode(m.group(1))
    return None


async def generate_hero_portrait(
    store,
    cloud_settings,
    campaign_id: str,
    *,
    gender: str = '',
    custom_hint: str = '',
    model: str = DEFAULT_IMAGE_MODEL,
) -> dict[str, Any]:
    """Generate a unique hero portrait via RouterAI and persist it in campaign assets + hero state."""
    from .campaign_assets import save_uploaded_image
    from .storage import dump

    camp = store.campaign(campaign_id)
    st = camp.get('state') or {}
    hero = st.get('hero') or {}
    build = ((st.get('nat20') or {}).get('definition') or {}).get('build') or {}
    inv = (st.get('inventory') or {}).get('items') or []

    prompt = build_hero_portrait_prompt(hero, build, inv, gender=gender)
    if custom_hint and custom_hint.strip():
        prompt += ' Extra visual note: ' + custom_hint.strip()[:220]

    # Honor per-user BYOK key if active for this request
    _byok = None
    try:
        from .saas import BYOK_OVERRIDE
        _byok = BYOK_OVERRIDE.get()
    except Exception:
        _byok = None
    if _byok and _byok[1]:
        base_url = str(_byok[0] or 'https://routerai.ru/api/v1').rstrip('/')
        api_key = _byok[1]
    else:
        base_url = ''
        api_key = None
    # Resolve active RouterAI profile + key (same pattern as campaign_assets.py)
    active_id = (getattr(cloud_settings, 'active', None) if cloud_settings else None) if not api_key else None
    if callable(active_id):
        profile = active_id()
    elif active_id and hasattr(cloud_settings, 'profile'):
        profile = cloud_settings.profile(active_id)
    else:
        profile = None
    if not api_key and not profile:
        raise ValueError('Не настроен облачный профиль RouterAI для генерации портрета.')
    if not api_key:
        if hasattr(cloud_settings, 'vault') and cloud_settings.vault:
            api_key = cloud_settings.vault.get(profile.id)
        elif hasattr(cloud_settings, 'secret'):
            api_key = cloud_settings.secret(profile.id)
    if not api_key:
        raise ValueError('Не задан API-ключ RouterAI.')
    if not base_url:
        base_url = str(getattr(profile, 'base_url', '') or 'https://routerai.ru/api/v1').rstrip('/')

    payload = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
        'modalities': ['image', 'text'],
    }
    headers = {
        'Authorization': f'Bearer {api_key}',
        'Content-Type': 'application/json',
    }
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            r = await client.post(f'{base_url}/chat/completions', headers=headers, json=payload)
            if r.status_code >= 400:
                raise ValueError(f'Ошибка генерации портрета (HTTP {r.status_code}): {r.text[:240]}')
            data = r.json()
    except httpx.HTTPError as exc:
        raise ValueError(f'Сетевая ошибка при генерации портрета: {exc}') from exc

    raw_bytes = _extract_image_bytes(data)
    if not raw_bytes:
        raise ValueError('Модель не вернула изображение портрета. Попробуйте ещё раз.')

    # Crop/resize to clean 768x768 portrait JPEG via Pillow
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
        im.thumbnail((768, 768))
        out_buf = io.BytesIO()
        im.save(out_buf, format='JPEG', quality=88, optimize=True)
        raw_bytes = out_buf.getvalue()
    except Exception:
        pass

    saved = save_uploaded_image(
        store,
        campaign_id,
        raw_bytes,
        'hero_portrait.jpg',
        kind='portrait',
        title=f"Портрет: {hero.get('name') or 'Герой'}",
        description='Сгенерированный портрет героя',
        source='ai_portrait',
    )
    url = saved['url']

    with store.connection(True) as db:
        fresh = store.campaign(campaign_id, db)
        fst = fresh['state']
        fhero = fst.setdefault('hero', {})
        fhero['custom_portrait_url'] = url
        if gender:
            fhero['gender'] = gender
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(fst), campaign_id))

    return dict(status='ok', url=url, asset=saved, model=model)


async def generate_wizard_portrait(
    store,
    cloud_settings,
    *,
    owner_id: str,
    name: str = '',
    species_slug: str = 'human',
    class_slug: str = 'fighter',
    gender: str = 'm',
    backstory: str = '',
    equipment: list[str] | None = None,
    model: str = DEFAULT_IMAGE_MODEL,
) -> dict[str, Any]:
    """Generate an optional AI portrait during the final step of character creation (saved to draft assets)."""
    from .campaign_assets import save_uploaded_image

    hero = {
        'name': str(name or 'Герой').strip()[:80],
        'species': str(species_slug or 'human').strip(),
        'class_name': str(class_slug or 'fighter').strip(),
        'gender': str(gender or 'm').strip(),
        'background': str(backstory or '').strip()[:1600],
    }
    build = {'species_slug': hero['species'], 'class_slug': hero['class_name']}
    inv = [{'name': str(x), 'equipped': True} for x in (equipment or [])[:4] if x]
    prompt = build_hero_portrait_prompt(hero, build, inv, gender=hero['gender'])

    _byok = None
    try:
        from .saas import BYOK_OVERRIDE
        _byok = BYOK_OVERRIDE.get()
    except Exception:
        _byok = None
    if _byok and _byok[1]:
        base_url = str(_byok[0] or 'https://routerai.ru/api/v1').rstrip('/')
        api_key = _byok[1]
    else:
        base_url = ''
        api_key = None
        active_id = getattr(cloud_settings, 'active', None) if cloud_settings else None
        if callable(active_id):
            profile = active_id()
        elif active_id and hasattr(cloud_settings, 'profile'):
            profile = cloud_settings.profile(active_id)
        else:
            profile = None
        if not profile:
            raise ValueError('Не настроен облачный профиль RouterAI для генерации портрета.')
        if hasattr(cloud_settings, 'vault') and cloud_settings.vault:
            api_key = cloud_settings.vault.get(profile.id)
        elif hasattr(cloud_settings, 'secret'):
            api_key = cloud_settings.secret(profile.id)
        if not api_key:
            raise ValueError('Не задан API-ключ RouterAI.')
        base_url = str(getattr(profile, 'base_url', '') or 'https://routerai.ru/api/v1').rstrip('/')

    payload = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
        'modalities': ['image', 'text'],
    }
    headers = {'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            r = await client.post(f'{base_url}/chat/completions', headers=headers, json=payload)
            if r.status_code >= 400:
                raise ValueError(f'Ошибка генерации портрета (HTTP {r.status_code}): {r.text[:240]}')
            data = r.json()
    except httpx.HTTPError as exc:
        raise ValueError(f'Сетевая ошибка при генерации портрета: {exc}') from exc

    raw_bytes = _extract_image_bytes(data)
    if not raw_bytes:
        raise ValueError('Модель не вернула изображение портрета. Попробуйте ещё раз.')

    try:
        from PIL import Image
        im = Image.open(io.BytesIO(raw_bytes)).convert('RGB')
        im.thumbnail((768, 768))
        out_buf = io.BytesIO()
        im.save(out_buf, format='JPEG', quality=88, optimize=True)
        raw_bytes = out_buf.getvalue()
    except Exception:
        pass

    saved = save_uploaded_image(
        store,
        owner_id,
        raw_bytes,
        'wizard_hero_portrait.jpg',
        kind='portrait',
        title=f"Портрет: {hero['name']}",
        description='Сгенерированный портрет героя',
        source='ai_portrait',
    )
    return {'url': saved['url'], 'filename': saved['filename'], 'owner_id': owner_id, 'asset': saved}
