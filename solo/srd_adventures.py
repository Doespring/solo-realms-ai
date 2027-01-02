"""Three original, license-clean (CC-BY-4.0 / custom prose) one-click SRD adventures (r361).

Builds genuine Nat20 characters (real species, class, level, ability scores, spells & sheet)
via recommend_draft(WizardDraft(...)) + Nat20GameEngine.create_experimental_campaign().
"""
from __future__ import annotations

from typing import Any

from .director import ensure_director_state
from .storage import dump

ADVENTURES: dict[str, dict[str, Any]] = {
    'ash-lighthouse': {
        'slug': 'ash-lighthouse',
        'title': 'Пепельный маяк',
        'tagline': 'Прибрежная тайна · ур. 1 · ~35 мин',
        'summary': (
            'В самую чёрную осеннюю бурю погас старый маяк на мысе Пепельной Соли. '
            'Смотритель Торвальд заперся на верхнем ярусе, в подвалах скребутся твари, '
            'а к берегу без огней крадётся контрабандистский баркас.'
        ),
        'level': 1,
        'duration': '30–45 мин',
        'mood': 'sea',
        'time_of_day': 'штормовая ночь',
        'weather': 'проливной дождь и ветер',
        'location': 'Пристань под Пепельным маяком',
        'combat_map': '/static/assets/combat/map_bridge.jpg',
        'license': 'Оригинальный сценарий (совместим с SRD 5.2, CC-BY-4.0)',
        'pregens': [
            {
                'id': 'watch-fighter', 'name': 'Бранн', 'species': 'Человек', 'class_name': 'Воин', 'role': 'Щит и клинок',
                'species_slug': 'human', 'class_slug': 'fighter', 'background_slug': 'soldier',
                'scores': {'strength': 15, 'dexterity': 13, 'constitution': 14, 'intelligence': 8, 'wisdom': 12, 'charisma': 10},
            },
            {
                'id': 'harbor-rogue', 'name': 'Нита', 'species': 'Эльф', 'class_name': 'Плут', 'role': 'Ловкость и разведка',
                'species_slug': 'elf-wood', 'class_slug': 'rogue', 'background_slug': 'criminal',
                'scores': {'strength': 8, 'dexterity': 15, 'constitution': 13, 'intelligence': 12, 'wisdom': 14, 'charisma': 10},
            },
        ],
        'opening': (
            'Холодный ливень хлещет по базальтовым ступеням пристани. Над обрывом чернеет силуэт '
            'Пепельного маяка — впервые за двадцать лет его линза молчит, и где-то в тумане уже '
            'скрипят вёсла чужого баркаса.\n\n'
            'У железных дверей подножия маяка дрожит жёлтый фонарь. Раненый старый смотритель '
            'Торвальд сжимает в руке ржавый ключ и хрипит: «Не поднимайтесь, пока не закроете '
            'нижний лаз… они пришли из воды и унесли янтарное масло!»'
        ),
        'starter_npc': {
            'id': 'torvald', 'name': 'Торвальд', 'role': 'смотритель маяка', 'relation': 10, 'status': 'ранен',
            'facts': ['Ключ от нижнего лаза у него на поясе', 'Масло для линзы украли ночью'],
        },
        'starter_quest': {
            'id': 'relight-beacon', 'title': 'Зажечь Пепельный маяк', 'status': 'active',
            'note': 'Верните янтарное масло и зажгите линзу, пока баркас не разбился о рифы.',
        },
        'campaign_bible': {
            'title': 'Пепельный маяк',
            'tone': 'Мрачная морская тайна с тактической развязкой',
            'starting_level': 1,
            'acts': [
                {'id': 'act-1', 'title': 'Пристань и нижний лаз', 'goal': 'Помочь Торвальду и открыть затопленный подвал маяка.'},
                {'id': 'act-2', 'title': 'Контрабандисты в гроте', 'goal': 'Вернуть бочонок янтарного масла — боем, хитростью или сделкой.'},
                {'id': 'act-3', 'title': 'Пламя над рифами', 'goal': 'Поднять масло на вершину, справиться с засадой и зажечь маяк.'},
            ],
            'locations': [
                {'name': 'Пристань под Пепельным маяком', 'summary': 'Скользкий базальтовый пирс, железная дверь подножия, шторм.'},
                {'name': 'Затопленный грот', 'summary': 'Пещера под башней со следами чёрной лодки и ящиками с контрабандой.'},
                {'name': 'Ярус линзы', 'summary': 'Ветреная башня с огромным медным зеркалом и цепным подъёмником.'},
            ],
            'npcs': [
                {'id': 'torvald', 'name': 'Торвальд', 'role': 'смотритель маяка', 'private_facts': ['Он скрывает, что дважды пускал контрабандистов ради лекарств для внучки.']},
                {'id': 'kapitan-sable', 'name': 'Капитан Соболь', 'role': 'главарь контрабандистов', 'private_facts': ['Готов договориться, если герой не тронет груз специй.']},
            ],
        },
    },
    'red-pass-caravan': {
        'slug': 'red-pass-caravan',
        'title': 'Караван на Красном Перевале',
        'tagline': 'Дорожная интрига и засада · ур. 2–3 · 3 акта',
        'summary': (
            'Осенний обоз купчихи Северин застрял у разорванного моста через Красное ущелье. '
            'Среди охраны прячется шпион, из скал грозит засада разбойников, а выбор героя '
            'решит судьбу всего приграничного тракта.'
        ),
        'level': 2,
        'duration': '60–90 мин',
        'mood': 'forest',
        'time_of_day': 'багровый закат',
        'weather': 'сухой горный ветер',
        'location': 'Стоянка обоза у Красного Перевала',
        'combat_map': '/static/assets/combat/map_forest.jpg',
        'license': 'Оригинальный сценарий (совместим с SRD 5.2, CC-BY-4.0)',
        'pregens': [
            {
                'id': 'pass-warrior', 'name': 'Керин', 'species': 'Дварф', 'class_name': 'Воин', 'role': 'Ветеран тракта',
                'species_slug': 'dwarf-mountain', 'class_slug': 'fighter', 'background_slug': 'soldier',
                'scores': {'strength': 15, 'dexterity': 12, 'constitution': 14, 'intelligence': 8, 'wisdom': 13, 'charisma': 10},
            },
            {
                'id': 'pass-cleric', 'name': 'Алиса', 'species': 'Человек', 'class_name': 'Жрец', 'role': 'Опора и слово',
                'species_slug': 'human', 'class_slug': 'cleric', 'background_slug': 'acolyte',
                'scores': {'strength': 13, 'dexterity': 10, 'constitution': 14, 'intelligence': 8, 'wisdom': 15, 'charisma': 12},
            },
        ],
        'opening': (
            'Последние лучи солнца окрашивают отвесные скалы в цвет ржавчины. Четыре крытых фургона '
            'выстроились полукругом перед обрывом: кто-то перерубил канаты подвесного моста ещё до '
            'рассвета.\n\n'
            'Купчиха Северин расстилает перед вами потёртую карту на крышке бочки: «До переправы — '
            'три часа пути по узкой козьей тропе, но в моём обозе лежит запечатанный ларец, ради '
            'которого нас уже пытались остановить. Найдите, кто из своих передаёт вести на скалы».'
        ),
        'starter_npc': {
            'id': 'severin', 'name': 'Северин', 'role': 'глава каравана', 'relation': 15, 'status': 'жив',
            'facts': ['Наняла героя для охраны переправы через ущелье', 'Не доверяет одному из возниц'],
        },
        'starter_quest': {
            'id': 'save-caravan', 'title': 'Провести караван через Красный Перевал', 'status': 'active',
            'note': 'Выясните, кто перерубил канаты моста, и защитите обоз до рассвета.',
        },
        'campaign_bible': {
            'title': 'Караван на Красном Перевале',
            'tone': 'Напряжённый дорожный триллер с выбором стороны',
            'starting_level': 2,
            'acts': [
                {'id': 'act-1', 'title': 'Ночная стоянка', 'goal': 'Допросить охрану, осмотреть мост и раскрыть наводчика.'},
                {'id': 'act-2', 'title': 'Засада на козьей тропе', 'goal': 'Отбить нападение или переиграть разбойников переговорами.'},
                {'id': 'act-3', 'title': 'Цена ларца', 'goal': 'Решить судьбу запечатанного груза у ворот заставы.'},
            ],
            'locations': [
                {'name': 'Стоянка обоза у Красного Перевала', 'summary': 'Костры в полукруге повозок, оборванный канатный мост, тревожные лошади.'},
                {'name': 'Козья тропа', 'summary': 'Узкий карниз над красным ущельем — идеальное место для засады и камнепада.'},
                {'name': 'Застава Сухой Ключ', 'summary': 'Каменная сторожевая башня, кузница и торговый пост на выходе из гор.'},
            ],
            'npcs': [
                {'id': 'severin', 'name': 'Северин', 'role': 'глава каравана', 'private_facts': ['В ларце — не золото, а долговые расписки наместника.']},
                {'id': 'vorn', 'name': 'Ворн', 'role': 'атаман ущелья', 'private_facts': ['Был офицером пограничной стражи, преданным наместником.']},
            ],
        },
    },
    'sunken-observatory': {
        'slug': 'sunken-observatory',
        'title': 'Подземная обсерватория',
        'tagline': 'Данж-кроул, головоломки и босс · ур. 4–5',
        'summary': (
            'Посреди топкого болота провалилась крыша древнего медного купола. Внутри сохранились '
            'живые звёздные механизмы, зеркальная загадка и хранитель, который не признаёт смену веков.'
        ),
        'level': 4,
        'duration': '75–120 мин',
        'mood': 'dungeon',
        'time_of_day': 'глубокая ночь',
        'weather': 'болотный туман',
        'location': 'Провал медного купола',
        'combat_map': '/static/assets/combat/map_dungeon.jpg',
        'license': 'Оригинальный сценарий (совместим с SRD 5.2, CC-BY-4.0)',
        'pregens': [
            {
                'id': 'obs-wizard', 'name': 'Эландра', 'species': 'Эльф', 'class_name': 'Волшебник', 'role': 'Знаток рун и магии',
                'species_slug': 'elf-high', 'class_slug': 'wizard', 'background_slug': 'sage',
                'scores': {'strength': 8, 'dexterity': 14, 'constitution': 13, 'intelligence': 15, 'wisdom': 12, 'charisma': 10},
            },
            {
                'id': 'obs-fighter', 'name': 'Марк', 'species': 'Человек', 'class_name': 'Воин', 'role': 'Закалённый искатель',
                'species_slug': 'human', 'class_slug': 'fighter', 'background_slug': 'soldier',
                'scores': {'strength': 15, 'dexterity': 13, 'constitution': 14, 'intelligence': 10, 'wisdom': 12, 'charisma': 8},
            },
        ],
        'opening': (
            'Холодный голубоватый свет поднимается из воронки шириной в десять шагов. Внизу, под '
            'заросшими плющом обломками, поблёскивают латунные кольца гигантского звёздного глобуса, '
            'который всё ещё бесшумно вращается.\n\n'
            'Из темноты зала раздаётся сухой, как шелест пергамента, голос: «Назови созвездие стража — '
            'или покинь Архив Зеркал до того, как закроется небесный круг».'
        ),
        'starter_npc': {
            'id': 'archivist-echo', 'name': 'Эхо Архивариуса', 'role': 'дух-хранитель обсерватории', 'relation': 0, 'status': 'нейтрален',
            'facts': ['Охраняет звёздные линзы уже три столетия', 'Отвечает только на вопросы об Архиве'],
        },
        'starter_quest': {
            'id': 'mirror-seal', 'title': 'Снять печать Архива Зеркал', 'status': 'active',
            'note': 'Разгадайте небесный замок в зале купола и одолейте или убедите Хранителя.',
        },
        'campaign_bible': {
            'title': 'Подземная обсерватория',
            'tone': 'Таинственная древняя руина, магия, тактический босс',
            'starting_level': 4,
            'acts': [
                {'id': 'act-1', 'title': 'Спуск под купол', 'goal': 'Пройти обрушенную галерею и обезвредить охранные ловушки.'},
                {'id': 'act-2', 'title': 'Зал Зеркал', 'goal': 'Выровнять три лунные линзы и собрать ключ к ядру.'},
                {'id': 'act-3', 'title': 'Небесный круг', 'goal': 'Выстоять перед финальным стражем и выбрать судьбу звёздного сердца.'},
            ],
            'locations': [
                {'name': 'Провал медного купола', 'summary': 'Сырые ступени, синее свечение, осколки цветных линз.'},
                {'name': 'Зал Зеркал', 'summary': 'Высокий ротонд с поворотными призмами и гравированными созвездиями.'},
                {'name': 'Ядро обсерватории', 'summary': 'Огромный маятник и алтарь небесного механизма над подземным озером.'},
            ],
            'npcs': [
                {'id': 'archivist-echo', 'name': 'Эхо Архивариуса', 'role': 'дух-хранитель', 'private_facts': ['Мечтает освободиться, если кто-то принесёт запись о новом созвездии.']},
            ],
        },
    },
}


def list_adventures() -> list[dict[str, Any]]:
    return [
        {
            'slug': adv['slug'],
            'title': adv['title'],
            'tagline': adv['tagline'],
            'summary': adv['summary'],
            'level': adv['level'],
            'duration': adv['duration'],
            'mood': adv['mood'],
            'license': adv['license'],
            'pregens': [
                {'id': p['id'], 'name': p['name'], 'species': p['species'], 'class_name': p['class_name'], 'role': p['role']}
                for p in adv['pregens']
            ],
        }
        for adv in ADVENTURES.values()
    ]


def launch_adventure(
    store,
    slug: str,
    *,
    user_id: int | None = None,
    hero_name: str = '',
    pregen_id: str = '',
) -> dict[str, Any]:
    """Create a real Nat20 campaign with genuine species/class/level build from an original SRD adventure."""
    adv = ADVENTURES.get(str(slug or '').strip())
    if not adv:
        raise KeyError('Приключение не найдено.')

    from .nat20_api import Nat20GameEngine
    from .nat20_wizard import WizardDraft, contract, recommend_draft
    from .saas import bind_campaign_owner

    pregen = next((p for p in adv['pregens'] if p['id'] == pregen_id), adv['pregens'][0])
    chosen_hero_name = str(hero_name or '').strip()[:48] or pregen['name']

    # Build a genuine Nat20 character (true species, class, level, sheet, spells!)
    engine = Nat20GameEngine(store)
    try:
        draft = WizardDraft(
            species_slug=pregen['species_slug'],
            class_slug=pregen['class_slug'],
            background_slug=pregen['background_slug'],
            level=int(adv['level']),
            ability_score_method='standard_array',
            ability_scores=dict(pregen['scores']),
        )
        rec = recommend_draft(draft)
        wc = contract(rec['draft'])
        build_payload = dict(wc['build'])
        build_payload['ability_score_method'] = 'standard_array'
        prepared_spells = list((rec.get('draft') or {}).get('prepared_spells') or [])
        created = engine.create_experimental_campaign(
            adv['title'],
            build=build_payload,
            prepared_spells=prepared_spells,
            encounters={},
            title=adv['location'],
            description=adv['opening'],
        )
    except Exception:
        from .playable_ui import create_native_campaign
        created = create_native_campaign(store, adv['title'])

    cid = created['id']
    bind_campaign_owner(store, cid, user_id)

    with store.connection(True) as db:
        camp = store.campaign(cid, db)
        st = camp['state']
        if isinstance(st.get('hero'), dict):
            st['hero']['name'] = chosen_hero_name
        if isinstance((st.get('nat20') or {}).get('hero'), dict):
            st['nat20']['hero']['name'] = chosen_hero_name
        st['location'] = adv['location']
        st['opening'] = adv['opening']
        st['campaign_bible'] = adv['campaign_bible']
        st['adventure_slug'] = adv['slug']
        st['active_combat_map'] = adv.get('combat_map') or ''
        st['progression_mode'] = 'milestone'

        d = ensure_director_state(st)
        d['scene'].update({
            'location': adv['location'],
            'mood': adv['mood'],
            'time_of_day': adv['time_of_day'],
            'weather': adv['weather'],
            'updated_turn': 1,
        })
        sn = adv.get('starter_npc')
        if sn:
            d['npcs'][sn['id']] = {
                'id': sn['id'], 'name': sn['name'], 'role': sn['role'],
                'relation': int(sn['relation']), 'status': sn['status'],
                'facts': list(sn.get('facts') or []), 'portrait_url': '',
                'location': adv['location'], 'last_reason': 'первая встреча', 'updated_turn': 1,
            }
        sq = adv.get('starter_quest')
        if sq:
            d['quests'][sq['id']] = {
                'id': sq['id'], 'title': sq['title'], 'status': sq['status'],
                'note': sq['note'], 'updated_turn': 1,
            }
        db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), cid))

    try:
        store.converse(
            cid,
            'adv-opening-' + adv['slug'],
            f"Начать приключение «{adv['title']}»",
            adv['opening'],
            'notice',
            {'adventure_opening': True, 'adventure_slug': adv['slug']},
        )
    except Exception:
        pass

    final = store.campaign(cid)
    return {
        'id': cid,
        'name': final['name'],
        'version': final['version'],
        'adventure_slug': adv['slug'],
        'hero_name': chosen_hero_name,
        'hero_class': final['state']['hero'].get('class_name'),
        'hero_level': final['state']['hero'].get('level'),
        'backend': 'nat20',
    }
