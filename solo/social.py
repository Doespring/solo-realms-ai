"""PHB 2024 social interaction as host state, not as prose in a journal line.

Book grounding (`rules_data/v2/evidence/phb-008-033.txt`, PHB 2024 RU,
`sha256 40a8ea02…` of the owner's book):

* p.15 (pdf 16) — действие «Влияние»: «проверка Харизмы (Выступление,
  Запугивание, Обман или Убеждение) или Мудрости (Уход за животными),
  чтобы изменить отношение существа»;
* p.16 (pdf 17) — «Отношение НИПов … может быть Дружелюбным, Равнодушным
  или Враждебным»; «Мастер, основываясь на характере НИПов, а также на
  действиях и намерениях вашего персонажа, определяет их реакцию»;
  «элемент случайности остаётся, если Мастер решит, что реакцию НИПа
  должны определить кости»;
* p.18 (pdf 19) — пример: «У вас есть Преимущество, потому что он
  Дружелюбен».

Что здесь напечатано книгой, а что — правило хоста (честно, без выдачи
одного за другое):

* три отношения (Дружелюбное/Равнодушное/Враждебное) и преимущество за
  дружелюбие — книга;
* шаг на одну ступень за исход проверки — правило хоста: книга говорит,
  что Влияние «меняет отношение», но не печатает ни числа ступеней, ни
  того, что провал ухудшает отношение. Ступень названа здесь, чтобы
  переход был проверяемым, а не «на словах»;
* Сл проверки — не книжное число: книга оставляет его Мастеру (стр. 16),
  поэтому хост называет источник Сл (`scene` — запись сцены, `registry` —
  значение хоста) и не выдаёт 15 за напечатанное в книге.

Карточка r179 называла пять ступеней (`hostile/wary/neutral/friendly/
helpful`); книга печатает три, поэтому состоянием стали три, а старые
имена сцены читаются через `ALIASES` вместо нового выдуманного состояния.
"""
ATTITUDES = ("hostile", "indifferent", "friendly")
LABELS = {"hostile": "Враждебное", "indifferent": "Равнодушное",
          "friendly": "Дружелюбное"}
#: Имена, которыми отношение называли раньше (карточка r179, старые сцены).
#: Читаются, но новых состояний не создают: пять ступеней книга не печатает.
ALIASES = {"neutral": "indifferent", "wary": "hostile", "helpful": "friendly",
           "враждебное": "hostile", "равнодушное": "indifferent",
           "дружелюбное": "friendly"}
DEFAULT = "indifferent"
#: Реакция, уже определённая Мастером: проверка не нужна (стр. 16).
RECORDED = ("agrees", "refuses")
REACTION_LABELS = {"agrees": "согласие подтверждено",
                   "refuses": "отказ подтверждён"}


def normalise(value) -> str | None:
    """Ступень отношения из записи сцены; незнакомое — `None`, не догадка."""
    text = str(value or "").strip().casefold()
    if text in ATTITUDES:
        return text
    return ALIASES.get(text)


def attitude_of(npc) -> str:
    """Отношение НИПа как состояние; сцена его не задала — Равнодушное.

    Источник ровно один — `npc['attitude']` (для НИПов Директора без явного
    `attitude` учитывается текущее числовое отношение `relation`).
    """
    explicit = normalise((npc or {}).get("attitude"))
    if explicit:
        return explicit
    rel = (npc or {}).get("relation")
    if isinstance(rel, (int, float)):
        if rel >= 25:
            return "friendly"
        if rel <= -25:
            return "hostile"
    return DEFAULT


_RU_LAT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'e',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
}


def _ru_to_lat(text: str) -> str:
    out = []
    for ch in str(text or '').casefold():
        if ch in _RU_LAT:
            out.append(_RU_LAT[ch])
        elif ch.isalnum():
            out.append(ch)
        else:
            out.append(' ')
    return ' '.join(''.join(out).split())


def _norm_token(text: str) -> str:
    # Normalize both Russian & Latin variants (including silent trailing 'e' like madame -> madam)
    lat = _ru_to_lat(text)
    words = []
    for w in lat.split():
        if len(w) >= 5 and w.endswith('e') and not w.endswith('ee'):
            w = w[:-1]
        words.append(w)
    return ' '.join(words)


def _npc_matches_query(npc: dict, query: str) -> bool:
    q = str(query or '').strip()
    if not q:
        return False
    q_cf = q.casefold()
    nid = str(npc.get('id') or '').strip().casefold()
    name = str(npc.get('name') or '').strip().casefold()
    if q_cf and (q_cf == nid or q_cf == name):
        return True
    qn = _norm_token(q)
    if not qn:
        return False
    for cand in (nid, name):
        cn = _norm_token(cand)
        if not cn:
            continue
        if qn == cn or qn.replace(' ', '') == cn.replace(' ', ''):
            return True
        # Match distinctive surname/first-name tokens (>= 4 chars)
        q_parts = [p for p in qn.split() if len(p) >= 4]
        c_parts = [p for p in cn.split() if len(p) >= 4]
        if q_parts and c_parts and any(qp in c_parts or any(qp in cp or cp in qp for cp in c_parts) for qp in q_parts):
            return True
    return False


def position(attitude) -> int:
    return ATTITUDES.index(normalise(attitude) or DEFAULT)


def shifted(attitude, delta) -> str:
    """Ступень отношения, сдвинутая на `delta` и упёртая в край диапазона."""
    return ATTITUDES[max(0, min(len(ATTITUDES) - 1, position(attitude) + delta))]


def advantage(attitude) -> bool:
    """Преимущество на Влияние за дружелюбие — напечатано книгой, стр. 18."""
    return normalise(attitude) == "friendly"


def present(state) -> list:
    """НИПы текущего места, которые стоят в сцене (present по умолчанию)."""
    # r368-director-npcs-in-present
    st = state or {}
    loc_name = str(st.get("location") or "").strip()
    place = next((row for row in st.get("locations") or []
                  if row.get("name") == loc_name), None)
    actors = [npc for npc in (place or {}).get("npc") or [] if npc.get("present", True)]
    seen = {_norm_token(npc.get("name") or npc.get("id") or "") for npc in actors}

    director = st.get("director") if isinstance(st.get("director"), dict) else {}
    dir_npcs = director.get("npcs") if isinstance(director.get("npcs"), dict) else {}
    dir_loc = str((director.get("scene") or {}).get("location") or loc_name).strip().casefold()
    loc_cf = loc_name.casefold()
    for key, npc in dir_npcs.items():
        if not isinstance(npc, dict):
            continue
        status = str(npc.get("status") or "жив").strip().casefold()
        if any(dead in status for dead in ("мёртв", "мертв", "погиб", "dead")):
            continue
        nloc = str(npc.get("location") or "").strip().casefold()
        if nloc and loc_cf and nloc != loc_cf and (not dir_loc or nloc != dir_loc):
            continue
        if not npc.get("id"):
            npc["id"] = str(key)
        tok = _norm_token(npc.get("name") or npc.get("id") or "")
        if tok and tok in seen:
            continue
        if tok:
            seen.add(tok)
        actors.append(npc)
    return actors


def select(state, npc_id=None) -> dict:
    """НИП, к которому обращено действие; неоднозначность — отказ, не догадка.

    Действие Влияние адресуется существу, а не сцене. Один НИП в сцене —
    он и есть цель; несколько — нужен `npc_id` из кнопки/команды, иначе
    хост спрашивает имя вместо того, чтобы повлиять на случайного.
    """
    actors = present(state)
    if npc_id:
        by_id = [npc for npc in actors if npc.get("id") == npc_id]
        found = by_id or [npc for npc in actors if npc.get("name") == npc_id]
        if not found:
            found = [npc for npc in actors if _npc_matches_query(npc, str(npc_id))]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            # Одноимённые НИПы без id: выбрать первого значило бы повлиять не
            # на того. Честнее отказать, чем угадать.
            raise ValueError("В сцене несколько НИПов с именем «%s»: их нельзя "
                             "различить, назовите другого." % npc_id)
        raise ValueError("В сцене нет НИПа «%s»." % npc_id)
    if not actors:
        raise ValueError("В сцене нет НИПа, на которого можно повлиять. "
                         "Объявите, к кому обращается герой.")
    if len(actors) > 1:
        raise ValueError("В сцене несколько НИПов (%s): назовите, к кому "
                         "обращается герой." % ", ".join(npc.get("name", "?") for npc in actors))
    return actors[0]


def recorded_reaction(npc) -> str | None:
    """Реакция, уже подтверждённая сценой/Мастером, если она записана."""
    text = str((npc or {}).get("reaction") or "").strip().casefold()
    return text if text in RECORDED else None


def check_needed(npc) -> dict:
    """Нужна ли проверка Влияния — решает хост, а не модель (стр. 16).

    Кость бросается только когда реакция НИПа не определена: Мастер уже
    назвал согласие или отказ — проверка была бы вторым ответом на тот же
    вопрос. Возвращается решение с причиной, чтобы журнал объяснил отказ.
    """
    reaction = recorded_reaction(npc)
    if reaction:
        return dict(needed=False, reaction=reaction,
                    reason="реакция НИПа уже определена Мастером (%s), проверка не нужна"
                           % REACTION_LABELS[reaction])
    return dict(needed=True, reaction=None,
                reason="реакция НИПа не определена: Мастер решил, что её определяют кости")


def attitude_change(npc, success) -> dict:
    """Сдвиг отношения по исходу проверки: успех к дружелюбию, провал от него.

    Пишет новое отношение в запись НИПа (состояние кампании) и возвращает
    пару «было/стало», чтобы журнал и память назвали переход, а не «стало
    иначе». Исход `None` (у проверки нет Сл) отношения не двигает.
    """
    before = attitude_of(npc)
    if success is None:
        return dict(before=before, after=before, changed=False, moved=0)
    after = shifted(before, 1 if success else -1)
    if after != before:
        npc["attitude"] = after
    # r368-sync-director-relation
    if isinstance(npc.get("relation"), (int, float)):
        delta = 12 if success else -10
        npc["relation"] = max(-100, min(100, int(npc["relation"]) + delta))
    return dict(before=before, after=after, changed=after != before,
                moved=position(after) - position(before))


def describe(name: str, change: dict) -> str:
    """Строка журнала: имя НИПа и переход отношения по-русски."""
    if change["changed"]:
        return "Отношение НИПа «%s»: %s → %s." % (
            name, LABELS[change["before"]], LABELS[change["after"]])
    return "Отношение НИПа «%s» не изменилось: %s." % (
        name, LABELS[change["before"]])

#: Что хост отвечает, когда намерение не попало в каталог действий: книга
#: (стр. 15) прямо говорит, что герой может придумать действие, которого нет
#: в правилах, и тогда Мастер сообщает, возможно ли оно и какой Тест к20
#: нужен. Отказ модели такой ход проглотить не должен.
DECLARE = ("Если задумано действие вне каталога, объявите одной фразой, что именно "
           "делает герой: Мастер скажет, возможно ли оно и нужна ли проверка.")


def declaration_prompt(message: str) -> str:
    """Отказ + просьба объявить намерение; повторно строку не приписывает."""
    text = str(message or "").strip()
    if "что именно делает герой" in text:
        return text
    return (text + " " if text else "") + DECLARE
