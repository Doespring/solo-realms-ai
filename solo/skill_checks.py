"""Narrative skill checks (all 18 D&D 5e skills + advantage/disadvantage 2d20) and rest-by-text bridge."""
from __future__ import annotations

import re
import secrets
from typing import Any

# (slug, ru_name, ability_key, default_dc, regex_pattern)
SKILL_SPECS: list[tuple[str, str, str, int, str]] = [
    ('stealth', 'Скрытность', 'dexterity', 13,
     r'(?:крадусь|прокраст|подкраст|прячусь|спрятат|незаметно\s+пройт|провер\w*\s+скрытн|скрытность)'),
    ('sleight-of-hand', 'Ловкость рук', 'dexterity', 15,
     r'(?:взламыва\w*\s+замок|взломат\w*\s+замок|отмычк|украст|обчист|ловкость\s+рук|стащить\s+кошел|вытащить\s+из\s+карман)'),
    ('acrobatics', 'Акробатика', 'dexterity', 13,
     r'(?:акробатик|перепрыгива|прыгаю\s+через|балансиру|удержать\s+равновес|сальто)'),
    ('athletics', 'Атлетика', 'strength', 14,
     r'(?:выламыва\w*\s+двер|выбит\w*\s+двер|влезаю|забираюсь\s+на|карабкаюсь|переплыва|сдвигаю\s+кам|атлетик|силой\s+откр)'),
    ('perception', 'Восприятие', 'wisdom', 13,
     r'(?:прислушива|вслушива|присматрива|приглядыва|высматрива|внимательно\s+осматрива|осматрива\w*\s+внимательно|осматрива\w*\s+(?:комнат|помещен|зал|переулок|подвал)|ищу\s+источник|ищу\s+ловушк|проверя\w*\s+на\s+ловушк|провер\w*\s+восприят|восприятие|внимательност|осматриваю\s+на\s+засад|нет\s+ли\s+слежк)'),
    ('investigation', 'Расследование', 'intelligence', 13,
     r'(?:ищу\s+улик|осматриваю\s+улик|рассматрива\w*\s+(?:подоконник|замок|двер|стол|стен|пол|письм|бумаг|царапин|след|печать|герб|шкаф|кроват|тайник|вещ|предмет)|изуча\w*\s+(?:подоконник|замок|письм|бумаг|царапин|след|печать|герб|тайник|улик)|проверя\w*\s+(?:подоконник|замок|тайник|щел|плит|двер|стол|шкаф)|обыскива\w*\s+(?:комнат|стол|сундук|тело|труп|тайник)|ищу\s+тайник|ищу\s+скрыт|потайную\s+двер|расследован|анализ)'),
    ('insight', 'Проницательность', 'wisdom', 13,
     r'(?:врёт|врет|лжёт|лжет|проницательн|читаю\s+по\s+лиц|понять\s+мотив|пытаюсь\s+понять\s+(?:что\s+он|почему\s+он|намерен|какое\s+наказан|скрывает)|искренн|оценива\w*\s+его\s+реакц)'),
    ('persuasion', 'Убеждение', 'charisma', 14,
     r'(?:убеждаю|уговарива|прошу\s+о\s+помощ|торгуюсь|договарива|убеждени|соблазн|флирт|очаров|обольст|заигрыв|ухажив|намек\w*\s+на\s+(?:секс|близост|ночь))'),
    ('deception', 'Обман', 'charisma', 14,
     r'(?:обманыва|блефую|лгу|соврат|выдаю\s+себя\s+за|представляюсь\s+чужим|притворяюсь|прикидываюсь|делаю\s+вид\s+что|обман)'),
    ('intimidation', 'Запугивание', 'charisma', 14,
     r'(?:запугива|угрожаю|припугн|давить\s+на\s+страх|запугивани)'),
    ('performance', 'Выступление', 'charisma', 13,
     r'(?:выступаю|пою|играю\s+на\s+(?:лютн|флейт)|развлекаю\s+толп|выступлени)'),
    ('arcana', 'Магия', 'intelligence', 14,
     r'(?:определяю\s+маги|изучаю\s+рун|магическ\w*\s+след|провер\w*\s+маги|аркан|чар\w*\s+на\s+предмет)'),
    ('history', 'История', 'intelligence', 13,
     r'(?:вспоминаю\s+легенд|вспоминаю\s+истор|что\s+я\s+знаю\s+об\s+этом\s+мест|историч|древн\w*\s+герб)'),
    ('religion', 'Религия', 'intelligence', 13,
     r'(?:символ\s+бог|определяю\s+культ|религиозн\w*\s+обряд|провер\w*\s+религ|молитв\w*\s+и\s+ритуал)'),
    ('nature', 'Природа', 'intelligence', 13,
     r'(?:определяю\s+растен|ядовит\w*\s+ли|провер\w*\s+природ|изучаю\s+звер|по\s+погоде)'),
    ('survival', 'Выживание', 'wisdom', 13,
     r'(?:выслежива|иду\s+по\s+след|ищу\s+след|читаю\s+след|ориентируюсь\s+в\s+лес|выживани)'),
    ('medicine', 'Медицина', 'wisdom', 13,
     r'(?:перевязыва|осматриваю\s+ран|оказываю\s+помощь|стабилизиру|определяю\s+причин\w*\s+смерт|медицин)'),
    ('animal-handling', 'Уход за животными', 'wisdom', 13,
     r'(?:успокаиваю\s+(?:лошад|коня|звер|волк|пса)|приручаю|уход\s+за\s+животн)'),
]

COMPILED_SKILLS = [(slug, ru, ab, dc, re.compile(r'(?:^|\b)(' + pat + r')', re.I)) for slug, ru, ab, dc, pat in SKILL_SPECS]

ADV_RE = re.compile(r'\b(с\s+преимуществом|advantage)\b', re.I)
DIS_RE = re.compile(r'\b(с\s+помехой|disadvantage)\b', re.I)

SHORT_REST_RE = re.compile(
    r'(?:^|\b)(коротк\w*\s+отдых|дела\w*\s+привал|устраива\w*\s+привал|перевожу\s+дух\s+и\s+отдыха|передохн\w*\s+час|short\s+rest)(?:\b|$)',
    re.I,
)
LONG_REST_RE = re.compile(
    r'(?:^|\b)(длинн\w*\s+отдых|длительн\w*\s+отдых|разбива\w*\s+лагерь|ложусь\s+спать|ложимся\s+спать|ночу\w*|оста\w*\s+на\s+ночлег|long\s+rest)(?:\b|$)',
    re.I,
)


SKILL_BY_SLUG: dict[str, tuple[str, str, int]] = {
    slug: (ru, ab, dc) for slug, ru, ab, dc, _ in SKILL_SPECS
}


def spec_from_skill(skill_slug: str, *, dc: int | None = None, roll_mode: str = 'normal', reason: str = '') -> dict[str, Any] | None:
    key = str(skill_slug or '').strip().lower().replace('_', '-')
    row = SKILL_BY_SLUG.get(key)
    if not row:
        return None
    ru, ab, default_dc = row
    eff_dc = max(8, min(22, int(dc))) if dc is not None else default_dc
    mode = roll_mode if roll_mode in ('normal', 'advantage', 'disadvantage') else 'normal'
    return dict(skill=key, ru_name=ru, ability=ab, dc=eff_dc, roll_mode=mode, reason=str(reason or '').strip())


def match_rest_intent(text: str) -> str | None:
    s = str(text or '').strip()
    if not s or len(s) > 220 or s.endswith('?'):
        return None
    if LONG_REST_RE.search(s):
        return 'long_rest'
    if SHORT_REST_RE.search(s):
        return 'short_rest'
    return None


def match_skill_check_intent(text: str) -> dict[str, Any] | None:
    s = str(text or '').strip()
    if not s or len(s) > 300:
        return None
    if s.endswith('?') and not re.search(r'\b(провер|кидаю|бросаю|пытаюсь)\b', s, re.I):
        return None
    for slug, ru, ab, dc, rx in COMPILED_SKILLS:
        if rx.search(s):
            mode = 'normal'
            if ADV_RE.search(s):
                mode = 'advantage'
            elif DIS_RE.search(s):
                mode = 'disadvantage'
            return dict(skill=slug, ru_name=ru, ability=ab, dc=dc, roll_mode=mode)
    return None


def hero_skill_modifier(current: dict[str, Any], skill_slug: str, ability_key: str) -> int:
    st = current.get('state') or {}
    hero = st.get('hero') or {}
    nat = st.get('nat20') or {}
    defn = nat.get('definition') or {}
    build = defn.get('build') or {}

    ab_scores = hero.get('abilities') or build.get('ability_scores') or {}
    score = int(ab_scores.get(ability_key) or 10)
    mod = (score - 10) // 2

    level = max(1, int(hero.get('level') or build.get('level') or 1))
    pb = 2 + (level - 1) // 4

    profs = set()
    for src in (hero.get('skills'), hero.get('skill_proficiencies'), build.get('skills'), build.get('skill_proficiencies')):
        if isinstance(src, (list, tuple, set)):
            for x in src:
                profs.add(str(x).lower().replace('_', '-'))
        elif isinstance(src, dict):
            for k, v in src.items():
                if v:
                    profs.add(str(k).lower().replace('_', '-'))

    exps = set()
    for src in (hero.get('expertise'), hero.get('skill_expertise'), build.get('expertise'), build.get('skill_expertise')):
        if isinstance(src, (list, tuple, set)):
            for x in src:
                exps.add(str(x).lower().replace('_', '-'))

    norm_slug = skill_slug.lower().replace('_', '-')
    if norm_slug in profs:
        mod += pb
    if norm_slug in exps:
        mod += pb
    return mod


def roll_skill_check(current: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    mod = hero_skill_modifier(current, spec['skill'], spec['ability'])
    dc = int(spec.get('dc') or 13)
    mode = spec.get('roll_mode') or 'normal'

    if mode in ('advantage', 'disadvantage'):
        r1 = secrets.randbelow(20) + 1
        r2 = secrets.randbelow(20) + 1
        kept_idx = (0 if r1 >= r2 else 1) if mode == 'advantage' else (0 if r1 <= r2 else 1)
        kept = r1 if kept_idx == 0 else r2
        total = kept + mod
        success = total >= dc
        dice_list = [
            dict(sides=20, value=r1, dropped=(kept_idx != 0)),
            dict(sides=20, value=r2, dropped=(kept_idx != 1)),
        ]
        formula_label = '2d20 (преимущество)' if mode == 'advantage' else '2d20 (помеха)'
        return dict(
            type='check',
            skill=spec['skill'],
            label=f"Проверка: {spec['ru_name']}",
            sides=20,
            dice=[r1, r2],
            kept_index=kept_idx,
            dice_list=dice_list,
            formula_label=formula_label,
            modifier=mod,
            total=total,
            dc=dc,
            success=success,
            crit=(kept == 20),
            fumble=(kept == 1),
            reason=str(spec.get('reason') or ''),
        )

    die = secrets.randbelow(20) + 1
    total = die + mod
    success = total >= dc
    return dict(
        type='check',
        skill=spec['skill'],
        label=f"Проверка: {spec['ru_name']}",
        sides=20,
        dice=[die],
        dice_list=[dict(sides=20, value=die)],
        formula_label='d20',
        modifier=mod,
        total=total,
        dc=dc,
        success=success,
        crit=(die == 20),
        fumble=(die == 1),
        reason=str(spec.get('reason') or ''),
    )


async def narrate_skill_check(game, current: dict[str, Any], text: str, roll_obj: dict[str, Any]) -> str:
    from .master_behavior import build_master_directive
    m_cfg = current.get('master') if isinstance(current.get('master'), dict) else {}
    directive = build_master_directive(m_cfg)
    st = current.get('state') or {}
    hero = st.get('hero') or {}
    hero_name = hero.get('name') or 'Герой'
    hero_sp = str(hero.get('species') or '').strip()
    hero_cls = str(hero.get('class_name') or '').strip()
    hero_lvl = hero.get('level') or 1
    hero_g = 'женщина' if str(hero.get('gender') or '').lower() in ('f', 'female') else ('мужчина' if str(hero.get('gender') or '').lower() in ('m', 'male') else '')
    hero_desc = ', '.join(x for x in (hero_sp, f'{hero_cls} {hero_lvl} ур.' if hero_cls else '', hero_g) if x)
    hero_line = f'{hero_name} ({hero_desc})' if hero_desc else hero_name
    loc = st.get('location') or 'текущая сцена'
    recent_ctx = ''
    try:
        from .chronicler import format_story_ledger_text
        _sl = format_story_ledger_text(st, max_chars=1200)
        if _sl:
            recent_ctx += '\n--- Хроника кампании (помни прошлые события и договорённости) ---\n' + _sl
    except Exception:
        pass
    try:
        cid = current.get('id')
        if cid and getattr(game, 'store', None):
            hist = [h for h in (game.store.history(cid) or []) if not h.get('undone') and str(h.get('narrative') or '').strip()]
            tail = [str(h['narrative']).strip()[:420] for h in hist[-3:]]
            if tail:
                recent_ctx = '\n--- Последние события сцены (СТРОГО сохраняй эти декорации и контекст!) ---\n' + '\n\n'.join(tail)
    except Exception:
        pass
    mod_s = f"+{roll_obj['modifier']}" if roll_obj['modifier'] >= 0 else str(roll_obj['modifier'])
    outcome = 'КРИТИЧЕСКИЙ УСПЕХ' if roll_obj.get('crit') else (
        'КРИТИЧЕСКИЙ ПРОВАЛ' if roll_obj.get('fumble') else (
            'УСПЕХ' if roll_obj.get('success') else 'ПРОВАЛ'
        )
    )
    mech = f"{roll_obj['label']}: {outcome} (бросок {roll_obj['dice']} {mod_s} = {roll_obj['total']} против Сл {roll_obj['dc']})."
    system = (
        'Ты живой Мастер настольной D&D 2024 на русском языке. '
        'Игрок выполнил проверку навыка, движок уже бросил кубик. Опиши яркий, живой результат проверки в 1–2 абзацах, '
        'двигая сцену вперёд, строго сохраняя текущие декорации, вид/пол героя и исход проверки (успех/провал). '
        'Если проверка ПРОВАЛЕНА — провал должен ощущаться по-настоящему (упущенная важная зацепка, подозрение или холодность NPC, лишний шум, потеря времени, осложнение ситуации), '
        'не сглаживай провал в бесплатный успех. Если проверка УСПЕШНА — дай реальную ценную зацепку, преимущество или прорыв. '
        'Не меняй место действия и не проси бросать кубик повторно.\n\n'
        + directive
    )
    reason_line = f"\nЧто проверялось: {roll_obj['reason']}" if roll_obj.get('reason') else ''
    user_msg = f'Локация: {loc}\nГерой: {hero_line}{recent_ctx}\n\nДействие игрока: {text}{reason_line}\nТочный результат проверки: {mech}'
    try:
        if hasattr(game.llm, 'narrate_with_duo'):
            res = await game.llm.narrate_with_duo(
                system, user_msg, master=m_cfg, player_text=text,
                max_tokens=min(540, max(420, int(m_cfg.get('max_tokens') or 420))),
                temperature=float(m_cfg.get('temperature') or 0.75),
            )
            out = str(res.get('text') or '').strip()
            if len(out) >= 16:
                return out
    except Exception:
        pass
    return mech
