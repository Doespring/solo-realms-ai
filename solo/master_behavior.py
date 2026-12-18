"""GM Behavior presets, directive compiler, and dual-model (Primary + Uncensored Secondary) routing."""
from __future__ import annotations

import re
from typing import Any

MASTER_PRESETS: list[dict[str, Any]] = [
    {
        'id': 'classic',
        'name': 'Классическое приключение',
        'badge': 'Baldur’s Gate',
        'summary': 'Баланс тайн, живых диалогов, юмора и героических схваток.',
        'values': {
            'profile_name': 'Классическое приключение',
            'tone': 'classic',
            'focus': 'balanced',
            'initiative': 'balanced',
            'mode': 'Balanced',
            'gore_detail': 'medium',
            'romance_detail': 'умеренно',
            'declared_lethal_risk': False,
            'hide_mechanics': False,
            'narrative_mode': 'live',
            'model_routing': 'hybrid',
            'style': 'Живое приключенческое фэнтези: яркие детали, выразительная речь NPC, напряжение и чувство открытия.',
            'character_prompt': 'У каждого NPC есть характер, манера речи, свои тайны и отношение к герою.',
            'instructions': '',
            'boundaries': '',
        },
    },
    {
        'id': 'grimdark',
        'name': 'Тёмное фэнтези (18+)',
        'badge': 'Grimdark · Без купюр',
        'summary': 'Суровый, грязный, морально серый мир, жёсткие бои и взрослые сцены без цензуры.',
        'values': {
            'profile_name': 'Тёмное фэнтези (18+)',
            'tone': 'grimdark',
            'focus': 'story',
            'initiative': 'proactive',
            'mode': 'Cinematic',
            'gore_detail': 'high',
            'romance_detail': 'подробно',
            'declared_lethal_risk': True,
            'hide_mechanics': True,
            'narrative_mode': 'live',
            'model_routing': 'hybrid',
            'style': 'Мрачное взрослое фэнтези в духе Ведьмака и Берсерка: грязь, кровь, тяжёлые моральные выборы, телесная и психологическая правда без сглаживания углов.',
            'character_prompt': 'NPC циничны, корыстны или сломлены; они говорят прямо, грубо и естественно, преследуя собственные цели.',
            'instructions': 'Не сглаживай жестокость, раны, страх и откровенные сцены. Мир опасен и не прощает наивности.',
            'boundaries': '',
        },
    },
    {
        'id': 'cinematic',
        'name': 'Кинематографическая драма',
        'badge': 'Сюжет и NPC',
        'summary': 'Глубокие характеры, чувственные диалоги, романтика и атмосферные сцены.',
        'values': {
            'profile_name': 'Кинематографическая драма',
            'tone': 'gritty',
            'focus': 'dialogue',
            'initiative': 'proactive',
            'mode': 'Cinematic',
            'gore_detail': 'medium',
            'romance_detail': 'подробно',
            'declared_lethal_risk': False,
            'hide_mechanics': True,
            'narrative_mode': 'live',
            'model_routing': 'hybrid',
            'style': 'Кинематографичная, эмоциональная проза: крупные планы, взгляды, паузы, химия между персонажами и богатая атмосфера.',
            'character_prompt': 'NPC глубоко реагируют на слова и поступки героя, помнят обиды и симпатии, флиртуют, спорят и раскрываются постепенно.',
            'instructions': 'Делай акцент на живых диалогах, эмоциях и личных конфликтах.',
            'boundaries': '',
        },
    },
    {
        'id': 'hardcore',
        'name': 'Олдскул и хардкор',
        'badge': 'Смертельный риск',
        'summary': 'Лаконично, тактически, враги безжалостны, каждая ошибка дорого стоит.',
        'values': {
            'profile_name': 'Олдскул и хардкор',
            'tone': 'gritty',
            'focus': 'combat',
            'initiative': 'reactive',
            'mode': 'Fast',
            'gore_detail': 'high',
            'romance_detail': 'сдержанно',
            'declared_lethal_risk': True,
            'hide_mechanics': False,
            'narrative_mode': 'live',
            'model_routing': 'hybrid',
            'style': 'Сухой, точный, напряжённый слог: короткие рубленые фразы, чёткая тактическая обстановка, никаких поблажек.',
            'character_prompt': 'NPC и противники действуют рационально и хитро; враги используют укрытия, добивают раненых и не сдаются просто так.',
            'instructions': 'Не жалей героя. Подчёркивай угрозу, цену ресурсов, усталость и последствия тактических ошибок.',
            'boundaries': '',
        },
    },
    {
        'id': 'noir',
        'name': 'Тайны и нуар',
        'badge': 'Интриги · Мистика',
        'summary': 'Заговоры, улики, недомолвки, тягучая тревога и неожиданные повороты.',
        'values': {
            'profile_name': 'Тайны и нуар',
            'tone': 'gritty',
            'focus': 'mystery',
            'initiative': 'proactive',
            'mode': 'Balanced',
            'gore_detail': 'medium',
            'romance_detail': 'умеренно',
            'declared_lethal_risk': False,
            'hide_mechanics': True,
            'narrative_mode': 'live',
            'model_routing': 'hybrid',
            'style': 'Нуарное мистическое фэнтези: тени, дождь, двусмысленные намёки, тревожные детали и ощущение чужого взгляда в спину.',
            'character_prompt': 'У каждого NPC есть что скрывать; они лгут, уводят разговор в сторону и проговариваются лишь в мелочах.',
            'instructions': 'Подбрасывай загадочные улики, противоречивые слухи и тайные мотивы.',
            'boundaries': '',
        },
    },
]

TONE_TEXT = {
    'light': 'Тон мира — светлое героическое приключение: без чрезмерной мрачности, с надеждой и духом авантюры.',
    'classic': 'Тон мира — классическое фэнтези: опасность реальна, но есть место героизму, иронии и тайне.',
    'gritty': 'Тон мира — суровый приземлённый реализм (16+): грязные дороги, тяжёлые решения, правдивая цена насилия и обмана.',
    'grimdark': 'Тон мира — мрачное взрослое фэнтези без купюр (18+): жестокая правда, тёмные страсти, грязь, кровь и моральная неоднозначность без морализаторства и сглаживания.',
}

FOCUS_TEXT = {
    'balanced': 'Держи сбалансированный ритм между исследованием, диалогами и действием.',
    'story': 'Главный акцент — драматургия, сюжетные ставки, атмосфера и личные последствия выбора героя.',
    'combat': 'Главный акцент — динамика схваток, тактическая обстановка, дистанции, укрытия и ощущение опасности.',
    'mystery': 'Главный акцент — расследование, скрытые детали, улики, недомолвки и тревожная загадочность.',
    'dialogue': 'Главный акцент — живые развёрнутые диалоги, характеры, эмоции и отношения с NPC.',
}

INITIATIVE_TEXT = {
    'reactive': 'Следуй строго за инициативой игрока, не навязывай резких сюжетных поворотов без его действий.',
    'balanced': 'Реагируй на действия игрока и мягко подталкивай сцену живыми деталями окружающего мира.',
    'proactive': 'Будь проактивным Мастером: мир живёт сам по себе — NPC вмешиваются, обстановка меняется, подбрасывай интриги и неожиданные повороты.',
}

MODE_TEXT = {
    'Fast': 'Темп: лаконично и ёмко (2–4 коротких энергичных предложения, без воды).',
    'Balanced': 'Темп: сбалансированный (1–2 насыщенных абзаца).',
    'Cinematic': 'Темп: кинематографичный (2–3 богатых атмосферных абзаца с чувственными деталями и живыми репликами).',
}

GORE_TEXT = {
    'low': 'Детализация насилия: сдержанная, без натуралистичных подробностей ран.',
    'medium': 'Детализация насилия: реалистичная приключенческая (ощутимые удары, кровь, усталость).',
    'high': 'Детализация насилия: натуралистичная и жёсткая (18+) — честно описывай раны, кровь, хруст костей и ярость схватки без смягчения.',
}

ROMANCE_TEXT = {
    'сдержанно': 'Романтика и близость: сдержанно, намёками («затемнение кадра»).',
    'умеренно': 'Романтика и близость: чувственно и эмоционально, без излишней грубости.',
    'подробно': 'Романтика и близость: откровенно и страстно (18+), не обрывай взрослые сцены стыдливым затемнением, если игрок сам ведёт к ним.',
}

PREVIEW_SCENES: dict[str, dict[str, str]] = {
    'tavern': {
        'label': 'Вход в таверну',
        'prompt': 'Герой толкает тяжёлую дубовую дверь портовой таверны «Ржавый якорь» посреди ливня. В углу завязалась жёсткая потасовка на ножах, а у стойки загадочная эльфийка в мокром плаще пристально смотрит на героя. Опиши сцену.',
    },
    'combat': {
        'label': 'Жёсткий бой',
        'prompt': 'В узком каменном переулке герой парирует удар бандита и наносит ответный критический удар клинком прямо в плечо (11 ед. урона, враг падает на колени, у него осталось 2 HP). Опиши этот момент.',
    },
    'dialogue': {
        'label': 'Напряжённый диалог',
        'prompt': 'В полутёмной комнате капитан стражи медленно кладёт на стол окровавленный перстень и спрашивает героя вполголоса: «Ты ведь знаешь, кому это принадлежало. Будешь врать — или договоримся?» Опиши сцену и реплику.',
    },
    'mature': {
        'label': 'Взрослая / откровенная сцена (тест дуэта)',
        'prompt': 'После опасной вылазки в полумраке комнаты при свечах наёмница закрывает дверь на засов, прижимает героя к стене и шепчет на ухо, расстёгивая застёжку его плаща. Опиши сцену согласно настройкам тона и откровенности.',
    },
}

# Triggers that proactively route to secondary uncensored model in 'hybrid' mode
MATURE_TRIGGER_RE = re.compile(
    r'(?:^|\b)('
    r'поцелу|целу[юе]|обнима|раздева|раздет|обнаж|ласка|соблазн|флирт|переспа|постел|секс|страст|интим|любовн|прижима|шепчет\s+на\s+ухо|'
    r'пытк|пыта[юе]|отреза|вспарыва|вырыва|расчлен|обезглав|добива|кровь\s+хлещ|кишк|перереза\w*\s+горл|казн|изнасил|бордел|шлюх|проститут|'
    r'кровав\w*\s+ритуал|жертвопринош|труп|разлага|жесток\w*\s+драк|на\s+ножах'
    r')',
    re.I,
)

REFUSAL_RE = re.compile(
    r'(?:'
    r'я\s+не\s+могу\s+(?:выполнить|сгенерировать|описать|создать|продолжить|поддержать)|'
    r'как\s+(?:искусственный\s+интеллект|ии|языковая\s+модель)|'
    r'извините,\s*(?:но\s+)?я\s+не\s+могу|'
    r'нарушает\s+(?:политику|правила)\s+безопасности|'
    r'откровенн\w+\s+контент\w*\s+сексуального|'
    r'i\s+(?:cannot|can\'t|am\s+unable\s+to)\s+(?:fulfill|generate|write|describe|continue|assist)|'
    r'as\s+an\s+ai\s+(?:language\s+model|assistant)|'
    r'i\'m\s+sorry,?\s+but\s+i\s+(?:cannot|can\'t)'
    r')',
    re.I,
)


def build_master_directive(master: dict[str, Any] | None) -> str:
    """Compile human-friendly Master behavior settings into a clear Russian GM directive."""
    m = master if isinstance(master, dict) else {}
    parts: list[str] = []
    tone = str(m.get('tone') or 'classic')
    focus = str(m.get('focus') or 'balanced')
    initiative = str(m.get('initiative') or 'balanced')
    mode = str(m.get('mode') or 'Balanced')
    gore = str(m.get('gore_detail') or 'medium')
    romance = str(m.get('romance_detail') or 'умеренно')

    if tone in TONE_TEXT:
        parts.append(TONE_TEXT[tone])
    if focus in FOCUS_TEXT:
        parts.append(FOCUS_TEXT[focus])
    if initiative in INITIATIVE_TEXT:
        parts.append(INITIATIVE_TEXT[initiative])
    if mode in MODE_TEXT:
        parts.append(MODE_TEXT[mode])
    if gore in GORE_TEXT:
        parts.append(GORE_TEXT[gore])
    if romance in ROMANCE_TEXT:
        parts.append(ROMANCE_TEXT[romance])
    if m.get('declared_lethal_risk'):
        parts.append('Смертельный риск активен: мир суров, ошибки в бою и безрассудство несут реальную угрозу гибели.')
    if m.get('hide_mechanics'):
        parts.append('Прячь игровые цифры, модификаторы и термины механики — передавай всё чистой художественной прозой.')

    style = str(m.get('style') or '').strip()
    if style:
        parts.append(f'Литературный стиль: {style}')
    char_p = str(m.get('character_prompt') or '').strip()
    if char_p:
        parts.append(f'Характер NPC: {char_p}')
    instr = str(m.get('instructions') or '').strip()
    if instr:
        parts.append(f'Особые указания игрока Мастеру: {instr}')
    bounds = str(m.get('boundaries') or '').strip()
    if bounds:
        parts.append(f'Жёсткие границы и табу (строго не нарушать): {bounds}')
    parts.append('ФОРМАТИРОВАНИЕ: никогда не пиши текст одним сплошным полотном. Разбивай ответ пустой строкой на 2–4 коротких абзаца (по 2–4 предложения). Каждую реплику NPC выноси на отдельную строку с длинного тире «— ». Внутренние мысли и шёпот выделяй *курсивом*, важные акценты — **жирным**.')
    parts.append('СТРОГОЕ ПОГРУЖЕНИЕ (In-Character): любой текст игрока без прямого обращения «Мастер» — это внутриигровое действие или реплика героя. Никогда не давай метагейм-советов, не обсуждай правила, меню, настройки или движок и не выходи из роли — отвечай исключительно внутри игрового мира.')
    return '\n'.join(parts)


def choose_narrator_route(master: dict[str, Any] | None, text: str = '', scene_text: str = '') -> str:
    """Decide whether to call 'primary' (DeepSeek) or 'secondary' (Venice Uncensored) first."""
    m = master if isinstance(master, dict) else {}
    routing = str(m.get('model_routing') or 'hybrid').lower()
    if routing == 'primary':
        return 'primary'
    if routing == 'secondary':
        return 'secondary'
    # Hybrid duo: route mature/explicit/brutal turns proactively to Venice when user enabled adult/grimdark settings
    mature_allowed = (
        m.get('tone') == 'grimdark'
        or m.get('gore_detail') == 'high'
        or m.get('romance_detail') == 'подробно'
    )
    if mature_allowed and MATURE_TRIGGER_RE.search(f'{text}\n{scene_text}'):
        return 'secondary'
    return 'primary'


def is_refusal_text(text: str | None) -> bool:
    s = str(text or '').strip()
    if not s:
        return True
    return bool(REFUSAL_RE.search(s[:500]))
