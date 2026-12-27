"""Inventory and trade endpoints; precise text shares the same service."""
import re,json,time
from .inventory import CATALOG,InventoryEngine
from .inventory_service import InventoryService,InventoryCommand,MerchantSetup,TradeDraft,TradeApproval

ALIASES={'club':['дубинку','дубинки'],'longsword':['меч','длинный меч'],'shortbow':['лук','короткий лук'],'arrows':['стрела','стрелу','стрел','стрелы'],'leather':['кожаную броню','кожаная броня'],'chain_mail':['кольчуга','кольчугу'],'shield':['щит'],'healing_potion':['зелье','лечебное зелье','зелье лечения'],'rations':['паек','пайки','пайка','рацион'],'rope':['веревка','веревку','веревки','веревку 50 футов']}
def normal(value):return value.lower().replace('ё','е').strip(' «»"')
def names(name):
    name=normal(name)
    result={normal(name)}
    if name.endswith('а'):result.update(normal(name[:-1]+tail) for tail in ('ы','е','у','ой','ою'))
    elif name.endswith('я'):result.update(normal(name[:-1]+tail) for tail in ('и','е','ю','ей'))
    return result

def text_command(text,state,request_id):
    normalized=text.lower().strip().rstrip('.! ')
    grant=re.fullmatch(r'подтверждаю получение:\s*(.+?);\s*количество:\s*(\d{1,4});\s*источник:\s*(.+)',text,re.I)
    if grant:
        catalogs=[id for id,d in CATALOG.items() if grant[1].lower().strip() in (id,d['name'].lower())]
        if len(catalogs)!=1:raise ValueError('Укажите зарегистрированный предмет из каталога')
        return InventoryCommand(request_id=request_id,kind='grant',catalog=catalogs[0],quantity=int(grant[2]),source=grant[3].strip(),confirm=True)
    wallet=re.fullmatch(r'подтверждаю кошел[её]к:\s*(\d{1,10})\s*cp;\s*источник:\s*(.+)',text,re.I)
    if wallet:return InventoryCommand(request_id=request_id,kind='wallet',wallet_cp=int(wallet[1]),source=wallet[2].strip(),confirm=True)
    merchant=re.fullmatch(r'подтверждаю торговца:\s*(\{.*\})',text,re.I|re.S)
    if merchant:return MerchantSetup.model_validate({**json.loads(merchant[1]),'request_id':request_id,'confirm':True})
    approval=re.fullmatch(r'подтверждаю\s+сделку\s+([a-z0-9-]{36})',normalized)
    if approval:return TradeApproval(request_id=request_id,offer=approval[1],confirm=True)
    if re.search(r'[;]|\b(?:затем|потом|после этого|независимо|в любом случае)\b',text,re.I):return None
    public=InventoryEngine(state).public()
    barter=re.fullmatch(r'предлагаю обмен:\s*(\{.*\})',text,re.I|re.S)
    if barter:
        value=json.loads(barter[1]);matches=[m for m in public['merchants'] if str(value.get('merchant','')).lower() in (m['id'].lower(),m['name'].lower())]
        if len(matches)!=1:raise ValueError('Укажите присутствующего торговца')
        return TradeDraft.model_validate({**value,'request_id':request_id,'kind':'barter','merchant':matches[0]['id']})
    def find(name,items):
        name=normal(name)
        found=[i for i in items if name in {normal(i['name']),normal(i['id']),*[normal(n) for n in ALIASES.get(i['catalog'],[])]}]
        if len(found)>1 and found[0]['catalog'] and len({(i['catalog'],i['condition']) for i in found})==1:return found[0]
        if len(found)!=1:raise ValueError('Укажите один доступный предмет точно по названию или ID')
        return found[0]
    potion=re.fullmatch(r'(?:выпиваю|пью)\s+(?:лечебное\s+)?зелье',normalized)
    if potion:
        candidates=[i for i in public['items'] if i['catalog']=='healing_potion']
        if not candidates:raise ValueError('В инвентаре нет лечебного зелья')
        return InventoryCommand(request_id=request_id,kind='use',item=candidates[0]['id'])
    equip=re.fullmatch(r'(экипирую|использую|выбрасываю|надеваю|беру в руки)\s+(.+)',normalized)
    if equip:
        item=find(equip[2],public['items']);kind={'экипирую':'equip','надеваю':'equip','беру в руки':'equip','использую':'use','выбрасываю':'discard'}[equip[1]]
        slot='shield' if item['catalog']=='shield' else 'armor' if item['type']=='armor' else 'weapon'
        return InventoryCommand(request_id=request_id,kind=kind,item=item['id'],slot=slot)
    unequip=re.fullmatch(r'снимаю\s+(оружие|броню|щит)',normalized)
    if unequip:return InventoryCommand(request_id=request_id,kind='unequip',slot={'оружие':'weapon','броню':'armor','щит':'shield'}[unequip[1]])
    give=re.fullmatch(r'передаю\s+(.+?)\s+персонажу\s+(.+)',normalized)
    if give:
        npc=[n for p in state['locations'] if p['name']==state['location'] for n in p['npc'] if n.get('present',True) and normal(give[2]) in names(n['name'])]
        if len(npc)!=1:raise ValueError('Укажите присутствующего получателя')
        number=re.fullmatch(r'(\d{1,5})\s+(.+)',give[1]);quantity=int(number[1]) if number else 1
        return InventoryCommand(request_id=request_id,kind='give',item=find(number[2] if number else give[1],public['items'])['id'],recipient=npc[0]['name'],quantity=quantity)
    trade=re.fullmatch(r'(покупаю|продаю)\s+(.+?)\s+(?:у|торговцу)\s+(.+)',normalized)
    if trade:
        merchants=[m for m in public['merchants'] if normal(trade[3]) in names(m['name'])|{normal(m['id'])}]
        if len(merchants)!=1:raise ValueError('Укажите присутствующего торговца')
        merchant=merchants[0];buy=trade[1]=='покупаю';number=re.fullmatch(r'(\d{1,5})\s+(.+)',trade[2]);quantity=int(number[1]) if number else 1
        item=find(number[2] if number else trade[2],merchant['stock'] if buy else public['items'])
        return TradeDraft(request_id=request_id,merchant=merchant['id'],kind='buy' if buy else 'sell',**{'take' if buy else 'give':[dict(item=item['id'],quantity=quantity)]})
    return None


_DMG_TYPE_RU = {
    'slashing': 'рубящий', 'piercing': 'колющий', 'bludgeoning': 'дробящий',
    'fire': 'огонь', 'cold': 'холод', 'lightning': 'электричество',
    'poison': 'яд', 'acid': 'кислота', 'necrotic': 'некротический',
    'radiant': 'излучение', 'psychic': 'психический', 'thunder': 'звук', 'force': 'силовой',
}

_ITEM_DESC_RU = {
    'dagger': 'Лёгкий фехтовальный кинжал; удобен в ближнем бою и для метания (20/60 фт).',
    'quarterstaff': 'Крепкий деревянный боевой посох (универсальное: 1d6/1d8 дробящего урона).',
    'staff': 'Магический или дорожный посох, подходящий как фокус заклинателя и оружие.',
    'longsword': 'Классический длинный меч (универсальное: 1d8/1d10 рубящего урона).',
    'shortsword': 'Лёгкий фехтовальный короткий меч (1d6 колющего урона).',
    'greatsword': 'Тяжёлый двуручный меч (2d6 рубящего урона).',
    'greataxe': 'Тяжёлая двуручная секира (1d12 рубящего урона).',
    'shortbow': 'Лёгкий короткий лук для стрельбы на средней дистанции (80/320 фт).',
    'longbow': 'Дальнобойный длинный лук (150/600 фт, 1d8 колющего урона).',
    'robe': 'Просторная мантия учёного или заклинателя.',
    'clothes-travelers': 'Прочная дорожная одежда с плащом, сапогами и поясом.',
    'leather-armor': 'Лёгкий кожаный доспех (КД 11 + мод. ЛОВ).',
    'studded-leather-armor': 'Проклёпанный кожаный доспех (КД 12 + мод. ЛОВ).',
    'chain-mail': 'Тяжёлая кольчуга (КД 16, требуется Сила 13).',
    'chain-shirt': 'Средняя кольчужная рубаха (КД 13 + мод. ЛОВ, макс. +2).',
    'scale-mail': 'Средний чешуйчатый доспех (КД 14 + мод. ЛОВ, макс. +2).',
    'shield': 'Щит для второй руки (+2 к классу доспеха).',
    'pouch': 'Поясной кожаный кошель для монет и мелочей.',
    'scholars-pack': 'Набор учёного: рюкзак, книга знаний, чернила, перо, 10 листов пергамента и фонарь.',
    'explorers-pack': 'Набор исследователя: рюкзак, спальник, котелок, факелы, пайки, бурдюк и верёвка 50 фт.',
    'dungeoneers-pack': 'Набор исследователя подземелий: лом, молоток, шлямбуры, факелы, пайки и верёвка.',
    'priests-pack': 'Набор священника: рюкзак, одеяло, свечи, трутница, благовония, пайки и бурдюк.',
    'entertainers-pack': 'Набор артиста: рюкзак, спальник, 2 костюма, свечи, пайки, бурдюк и грим.',
    'burglars-pack': 'Набор взломщика: рюкзак, шарики, леска, колокольчик, лом, молоток, фонарь и пайки.',
    'healers-kit': 'Набор целителя (10 применений): позволяет стабилизировать умирающее существо без проверки.',
    'herbalism-kit': 'Набор травника для сбора растений и изготовления зелий лечения.',
    'thieves-tools': 'Отмычки и тонкие инструменты для вскрытия замков и обезвреживания ловушек.',
    'book': 'Переплетённая книга или гримуар для записей и заклинаний.',
    'parchment': 'Лист плотного пергамента для писем, карт и свитков.',
    'calligraphers-supplies': 'Чернила, перья и бумага для аккуратных записей и карт.',
    'healing_potion': 'Восстанавливает 2d4 + 2 хита при выпивании.',
    'potion-of-healing': 'Восстанавливает 2d4 + 2 хита при выпивании.',
}


def _preferred_slot(item_type: str, norm_slug: str) -> str:
    if item_type == 'shield' or 'shield' in norm_slug:
        return 'shield'
    if item_type == 'weapon':
        if any(k in norm_slug for k in ('bow', 'crossbow', 'sling', 'dart')):
            return 'ranged'
        return 'weapon'
    if item_type == 'armor' or any(k in norm_slug for k in ('robe', 'clothes', 'armor', 'mail', 'plate')):
        return 'armor'
    if any(k in norm_slug for k in ('helm', 'hat', 'circlet', 'crown', 'hood')):
        return 'head'
    if any(k in norm_slug for k in ('cloak', 'cape', 'mantle')):
        return 'cloak'
    if any(k in norm_slug for k in ('glove', 'gauntlet', 'bracer')):
        return 'hands'
    if any(k in norm_slug for k in ('boot', 'shoe', 'slipper')):
        return 'feet'
    if any(k in norm_slug for k in ('amulet', 'necklace', 'periapt', 'pendant', 'medallion', 'holy-symbol')):
        return 'neck'
    if 'ring' in norm_slug:
        return 'ring1'
    return ''


def _enrich_item_meta(row, loader=None):
    """Добавляет русское название, вес, цену, редкость, слот и боевые параметры из Nat20/ru_glossary."""
    from .ru_glossary import ru_label
    out = dict(row)
    raw_slug = str(out.get('catalog') or out.get('slug') or out.get('id') or '').strip()
    norm_slug = raw_slug.replace('_', '-').lower()
    cat_def = CATALOG.get(raw_slug) or CATALOG.get(norm_slug.replace('-', '_'))
    ru_name = ru_label(norm_slug, str(out.get('name') or raw_slug), category='item')
    if cat_def and cat_def.get('name'):
        out['display_name'] = cat_def['name']
    else:
        out['display_name'] = ru_name

    doc = None
    if loader is not None and norm_slug:
        try:
            doc = loader.get_item(norm_slug)
        except Exception:
            doc = None

    weight_lb = round(float(out.get('weight_centilb') or 0) / 100.0, 2)
    cost_gp = round(float(out.get('value_cp') or 0) / 100.0, 2)
    rarity = 'common'
    damage_text = ''
    ac_text = ''
    item_type = str(out.get('type') or (cat_def.get('type') if cat_def else 'gear') or 'gear')

    if doc is not None:
        if not weight_lb and getattr(doc, 'weight', None) is not None:
            weight_lb = round(float(doc.weight), 2)
        if not cost_gp and getattr(doc, 'cost_gp', None) is not None:
            cost_gp = round(float(doc.cost_gp), 2)
        rarity = str(getattr(doc, 'rarity', None) or 'common')
        ik = str(getattr(doc, 'item_kind', None) or '').lower()
        if ik in ('weapon', 'armor', 'consumable', 'ammunition', 'tool', 'equipment'):
            item_type = 'gear' if ik == 'equipment' else ik
        dmg_parts = getattr(doc, 'damage_parts', None) or []
        if dmg_parts:
            parts_ru = []
            for dp in dmg_parts:
                dt = str(getattr(dp, 'damage_type', '') or '').lower()
                parts_ru.append(f"{getattr(dp, 'dice', '')} {_DMG_TYPE_RU.get(dt, dt)}".strip())
            damage_text = ' + '.join(parts_ru)
        ac_base = getattr(doc, 'base_ac', None) or getattr(doc, 'ac', None)
        if ac_base:
            ac_text = f"КД {ac_base}"

    if norm_slug == 'shield' or raw_slug == 'shield':
        item_type = 'shield'
        ac_text = ac_text or '+2 к КД'
    elif norm_slug in ('staff', 'quarterstaff', 'dagger', 'longsword', 'shortsword', 'greatsword', 'greataxe', 'shortbow', 'longbow', 'mace', 'spear', 'rapier', 'scimitar'):
        item_type = 'weapon'
    elif any(k in norm_slug for k in ('armor', 'mail', 'plate', 'robe', 'clothes-')):
        item_type = 'armor'

    if cat_def:
        params = cat_def.get('parameters') or {}
        if params.get('base_ac') and not ac_text:
            ac_text = f"КД {params['base_ac']}"
        if params.get('ac_bonus') and not ac_text:
            ac_text = f"+{params['ac_bonus']} к КД"

    # Всегда чистое русское описание (не пропускаем сырой английский текст SRD)
    desc = _ITEM_DESC_RU.get(norm_slug) or _ITEM_DESC_RU.get(raw_slug) or ''
    if not desc and cat_def and cat_def.get('description'):
        desc = str(cat_def['description'])
    if not desc:
        raw_desc = str(out.get('description') or '').strip()
        if raw_desc and re.search(r'[А-Яа-яЁё]', raw_desc):
            desc = raw_desc
    if not desc:
        cat_desc = {
            'weapon': 'Оружие героя, готовое к экипировке в руку.',
            'armor': 'Защитное снаряжение или одежда героя.',
            'shield': 'Щит для второй руки (+2 к КД).',
            'consumable': 'Расходуемый предмет или зелье.',
            'ammunition': 'Боеприпасы для дальнобойного оружия.',
            'tool': 'Профессиональные инструменты для проверок мастерства.',
        }
        desc = cat_desc.get(item_type, 'Предмет снаряжения героя.')

    pref_slot = _preferred_slot(item_type, norm_slug)
    out['type'] = item_type
    out['weight_lb'] = weight_lb
    out['cost_gp'] = cost_gp
    out['rarity'] = rarity
    out['damage_text'] = damage_text
    out['ac_text'] = ac_text
    out['description_text'] = desc
    out['preferred_slot'] = pref_slot
    out['equippable'] = bool(pref_slot) and not out.get('readonly')
    out['usable'] = bool(raw_slug in ('healing_potion', 'rations') and not out.get('readonly'))
    return out


def _hydrate_nat20_economy(store, campaign_id: str, state: dict, loader=None) -> dict:
    """Однократно переносит стартовое снаряжение Nat20 в state['economy'], чтобы все предметы были интерактивными."""
    econ = state.get('economy') or {}
    if econ.get('items'):
        return state
    nat = state.get('nat20') or {}
    eq_list = list(((nat.get('definition') or {}).get('build') or {}).get('equipment') or [])
    if not eq_list:
        eq_list = list((state.get('hero') or {}).get('inventory') or [])
    if not eq_list:
        return state

    from .inventory import Economy, Item
    from .ru_glossary import ru_label
    from .storage import dump

    counts = {}
    order = []
    for entry in eq_list:
        slug = entry.get('slug') if isinstance(entry, dict) else str(entry)
        cnt = int(entry.get('count', 1)) if isinstance(entry, dict) else 1
        if not slug:
            continue
        if slug not in counts:
            counts[slug] = 0
            order.append(slug)
        counts[slug] += cnt

    new_items = []
    for idx, slug in enumerate(order):
        norm = slug.replace('_', '-').lower()
        cat_key = slug if slug in CATALOG else (norm.replace('-', '_') if norm.replace('-', '_') in CATALOG else slug)
        cat_def = CATALOG.get(cat_key)
        doc = None
        if loader is not None:
            try:
                doc = loader.get_item(norm)
            except Exception:
                doc = None
        w_centi = int(cat_def['weight_centilb']) if cat_def else int(round(float(getattr(doc, 'weight', 0) or 0) * 100))
        v_cp = int(cat_def['value_cp']) if cat_def else int(round(float(getattr(doc, 'cost_gp', 0) or 0) * 100))
        itype = str(cat_def['type']) if cat_def else str(getattr(doc, 'item_kind', 'gear') or 'gear').lower()
        if itype == 'equipment':
            itype = 'gear'
        if norm == 'shield':
            itype = 'armor'
        elif norm in ('staff', 'quarterstaff', 'dagger', 'longsword', 'shortsword', 'greatsword', 'greataxe', 'shortbow', 'longbow', 'mace', 'spear', 'rapier', 'scimitar'):
            itype = 'weapon'
        elif any(k in norm for k in ('armor', 'mail', 'plate', 'robe', 'clothes-')):
            itype = 'armor'
        if itype not in ('weapon', 'armor', 'consumable', 'ammunition', 'gear'):
            itype = 'gear'
        ru_name = cat_def['name'] if cat_def else ru_label(norm, slug, category='item')
        new_items.append(Item(
            id=f'start-{idx+1}-{norm[:24]}',
            catalog=cat_key,
            name=ru_name,
            type=itype,
            quantity=counts[slug],
            weight_centilb=max(0, w_centi),
            value_cp=max(0, v_cp),
            owner='hero',
            source='Стартовое снаряжение',
        ))

    wallet_cp = int(econ.get('wallet_cp') or 0)
    if wallet_cp == 0:
        gold_gp = int((state.get('hero') or {}).get('gold_gp') or 15)
        wallet_cp = max(0, gold_gp) * 100

    econ_obj = Economy.model_validate({
        **econ,
        'items': [i.model_dump() for i in new_items],
        'wallet_cp': wallet_cp,
    })
    state['economy'] = econ_obj.model_dump()
    try:
        with store.connection(True) as c:
            c.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(state), campaign_id))
    except Exception:
        pass
    return state


def _public_enriched_inventory(store, campaign_id: str, state: dict):
    loader = None
    try:
        from .nat20_canonical import PhbSubclassLoader
        loader = PhbSubclassLoader()
    except Exception:
        loader = None
    state = _hydrate_nat20_economy(store, campaign_id, state, loader)
    pub = InventoryEngine(state).public()
    items = [_enrich_item_meta(i, loader) for i in (pub.get('items') or [])]
    pub['items'] = items
    for m in (pub.get('merchants') or []):
        m['stock'] = [_enrich_item_meta(s, loader) for s in (m.get('stock') or [])]
    total_lb = round(float(pub.get('weight_centilb') or 0) / 100.0, 2)
    pub['weight_lb'] = total_lb
    pub['capacity_lb'] = round(float(pub.get('capacity_centilb') or 15000) / 100.0, 1)
    attuned = list((((state.get('nat20') or {}).get('definition') or {}).get('build') or {}).get('attuned_items') or [])
    pub['attuned_count'] = len(attuned)
    pub['attuned_max'] = 3
    return pub


def register_inventory_api(app,store,game):
    service=InventoryService(store)
    @app.get('/api/items/catalog')
    def catalog():return [dict(id=id,**value) for id,value in CATALOG.items()]
    @app.get('/api/campaigns/{campaign}/inventory')
    def inventory(campaign:str):return _public_enriched_inventory(store, campaign, store.campaign(campaign)['state'])
    @app.post('/api/campaigns/{campaign}/inventory/command')
    async def command(campaign:str,body:InventoryCommand):
        async with game.operation:return game.public_event(service.execute(campaign,body))
    @app.post('/api/campaigns/{campaign}/merchants')
    async def merchant(campaign:str,body:MerchantSetup):
        async with game.operation:return game.public_event(service.merchant(campaign,body))
    @app.post('/api/campaigns/{campaign}/trade/quote')
    async def quote(campaign:str,body:TradeDraft):
        async with game.operation:return service.quote(campaign,body)
    @app.get('/api/campaigns/{campaign}/trade/offers')
    def offers(campaign:str):
        current=store.campaign(campaign);result=[]
        with store.connection() as c:
            for row in c.execute('SELECT * FROM trade_offers WHERE campaign=? ORDER BY created DESC LIMIT 30',(campaign,)):
                payload=json.loads(row['payload']);status=row['status']
                if status in ('ready','counter'):
                    if row['expires']<time.time():status='expired'
                    elif payload['base_version']!=current['version']:status='stale'
                result.append({**payload['public'],'status':status})
        return result
    @app.post('/api/campaigns/{campaign}/trade/apply')
    async def apply(campaign:str,body:TradeApproval):
        async with game.operation:return game.public_event(service.apply(campaign,body))
