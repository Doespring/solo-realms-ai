"""Evidence-only presentation: unverified prose never reaches the player.

This intentionally limits paraphrasing. It is a literal verifier, not a claim
that a semantic hallucination detector can prove arbitrary prose true.
"""
import json,re
from .check_text import check_text

UNKNOWN='Не знаю.'
class CanonViolation(ValueError):pass
def sentences(text):
    if not isinstance(text,str):return []
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+',text) if s.strip()]

def sources(packet):
    description=[]
    dynamic=[word[:4].casefold() for obj in packet.get('object_states',[]) for word in obj.get('name','').split() if len(word)>=4]
    for text in [packet.get('atmosphere',''),*packet.get('confirmed',[])]:
        description.extend(s for s in sentences(text) if len(s)<=700 and not any(stem in s.casefold() for stem in dynamic))
    outcomes=[]
    for item in packet.get('outcomes',[]):
        value=item.get('outcome','')
        # A bare outcome word is an old record (the roll was not kept). The one
        # formatter turns it into the single fallback phrase; a line that already
        # carries numbers reaches the player exactly as the engine wrote it.
        if value in ('успех','неудача'):value=check_text(dict(success=value=='успех'))
        outcomes.extend(s for s in sentences(value) if len(s)<=700)
    # With no scenery, name the place rather than asking a meta question: the
    # question is scaffolding and the name is the answer to 'where am I'.
    place=packet.get('place')
    description=list(dict.fromkeys([*outcomes,*description]))[:16] or [place or 'Что вы делаете?']
    dialogue={}
    for npc in packet.get('npc',[]):
        known=npc.get('confirmed_knowledge','')
        texts=[s for s in sentences(known) if len(s)<=700] if isinstance(known,str) else []
        shared=[m for m in packet.get('memory',[]) if npc.get('id') and npc['id'] in m.get('known_by',[])]
        for memory in [*shared,*npc.get('memory',[])]:
            if memory.get('truth')=='fact' and memory.get('kind') not in ('conversation','promise','intent'):
                texts.extend(s for s in sentences(memory.get('content','')) if len(s)<=700)
        dialogue[npc['name']]=list(dict.fromkeys(texts))[:8] or [UNKNOWN]
    return dict(description_sources=description,dialogue_sources=dialogue,
                player_words=packet.get('player_words',[]),outcomes_present=bool(outcomes),
                observation=bool(packet.get('observation')))

def wire_packet(packet):return sources(packet)

OBSERVATION='Нового ничего не заметно.'
META_PROMPT=re.compile(r'что\s+(?:вы|ты)\s+дела|что\s+делать|как\s+поступить', re.IGNORECASE)
# Words a sentence does not end on: a source that stops here was cut off.
FRAGMENT_TAIL=re.compile(r'\b(?:и|а|но|или|по|на|в|с|у|к|от|до|за|под|над|о|об|из|что|как|когда|лениво|медленно|тихо)\s*$', re.IGNORECASE)

def fallback(packet):
    allowed=sources(packet)
    # An observation that produced no outcome has nothing new to say. Replaying
    # the whole scene made every look-around store the same paragraph, so the
    # transcript read as if the hero kept re-arriving. Say plainly that nothing
    # new was noticed instead of repeating the description.
    if allowed.get('observation') and not allowed['outcomes_present']:
        # Keep the place in the sentence: a look-around answers 'ГДЕ я и что
        # вижу', and dropping the name left the table without an answer.
        # The first source can be a fragment ('... по дороге, лениво'): take the
        # first COMPLETE sentence, or the place name alone if none is complete.
        where=''
        for candidate in allowed['description_sources']:
            text=str(candidate or '').strip()
            # A bare place name ('Кузница') carries no full stop and is exactly
            # what the player needs; a long fragment with no stop is a cut-off.
            # A bare place name has no verb ending and is short; a cut-off
            # fragment ends on a word that asks for more ('... по дороге,
            # лениво'). Length alone let a 53-character fragment through.
            complete=bool(re.search(r'[.!?…]$', text)) or (len(text)<=40 and not FRAGMENT_TAIL.search(text))
            whole=text if text and not META_PROMPT.search(text) and complete else ''
            # '…' is a terminal mark too; leaving it out dropped whole sentences.
            pieces=[s.strip() for s in re.findall(r'[^.!?…]*[.!?…]+', text) if not META_PROMPT.search(s)]
            where=pieces[0] if pieces else whole
            if where:
                break
        # 'Кузница Нового ничего не заметно' runs two sentences together;
        # the dash separates the place from the verdict without declining it.
        description=where.rstrip('.…!?')+' — '+OBSERVATION if where else OBSERVATION
    else:
        description=' '.join(allowed['description_sources'][:2])
    dialogue=[]
    if packet.get('player_words'):
        for words in packet['player_words']:
            who=words.get('to')
            if not who and len(allowed['dialogue_sources'])==1:who=next(iter(allowed['dialogue_sources']))
            if who in allowed['dialogue_sources'] and not any(x['speaker']==who for x in dialogue):dialogue.append(dict(speaker=who,text=allowed['dialogue_sources'][who][0]))
    return dict(description=description,dialogue=dialogue[:3],proposals=[])

def render(value):return '\n\n'.join([*([value['description']] if value['description'] else []),*[x['speaker']+': «'+x['text']+'»' for x in value['dialogue']]])

# Ending marks are prose, not content: 'Кузница открыта!' and 'Кузница открыта.'
# say the same thing, and the host used to reject the lively version while
# accepting the flat one. The model_artistic policy exists precisely so the
# narrator may choose its own delivery; what it may not do is say something the
# sources do not say.
_TERMINAL=re.compile(r'[\s.!?…,;:—–"«»\'’]+$')

def _content(text):
    """A sentence reduced to what it claims, with delivery marks dropped."""
    value=re.sub(r'\s+',' ',str(text or '')).strip()
    return _TERMINAL.sub('',value).casefold()

def _known(sentence,pool):
    """True when the sentence restates a source sentence and adds no claim."""
    claim=_content(sentence)
    return bool(claim) and any(claim==_content(known) for known in pool)

def verify(value,packet):
    allowed=sources(packet)
    if value.get('proposals'):raise CanonViolation('Narrator cannot introduce unverified proposals')
    for sentence in sentences(value.get('description','')):
        # Content equality, never a word-overlap ratio: a sentence either
        # restates a confirmed source or it states something new, and a new
        # claim from the narrator is exactly what must not pass.
        if not _known(sentence,allowed['description_sources']):raise CanonViolation('Unconfirmed description or hero action')
    if value.get('description','').strip() and not sentences(value['description']):raise CanonViolation('Unverifiable description')
    for segment in value.get('dialogue',[]):
        parts=sentences(segment['text']);known=allowed['dialogue_sources'].get(segment['speaker'],[])
        if not parts or any(not _known(s,known) for s in parts):raise CanonViolation('Unconfirmed NPC knowledge')
    return value

def plain_value(text,packet):
    dialogue=[]
    def take(match):
        dialogue.append(dict(speaker=match.group(1).strip(),text=match.group(2)));return ''
    description=re.sub(r'([^\n:]{1,120}):\s*«([^»]*)»',take,text).strip()
    return dict(description=description,dialogue=dialogue,proposals=[])

_THINK_TAG = re.compile(r'</?think\b|<\|thought\|>', re.IGNORECASE)
_ENGINE_LEAK = re.compile(
    r'\b(?:status\s*=|engine_rejected|engine_fallback|attacks_remaining|request_id|expected_version)\b'
    r'|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
    re.IGNORECASE,
)
_CURRENCY_CLAIM = re.compile(
    r'\b(\d+)\s*(?:зм|см|мм|эм|пм|золот\w*|серебр\w*|медн\w*|монет\w*)\b',
    re.IGNORECASE,
)
_DICE_CLAIM = re.compile(r'\b(\d+\s*[dкд]\s*(?:4|6|8|10|12|20|100))\b', re.IGNORECASE)
_DC_CLAIM = re.compile(r'\b(?:кс|сл|dc)\s*[:=]?\s*(\d+)\b', re.IGNORECASE)
_HP_DAMAGE_CLAIM = re.compile(
    r'(?:\b(\d+)\s*(?:хит\w*|хп|hp|урон\w*|поврежден\w*)\b'
    r'|\b(?:получа\w*|нанос\w*|теря\w*|восстанавлива\w*|исцел\w*)\s+(\d+)\s*(?:хит\w*|хп|hp|урон\w*)\b)',
    re.IGNORECASE,
)
_EXPLICIT_SUCCESS = re.compile(
    r'\b(?:проверка\s+успешн\w*|бросок\s+успеш\w*|успешн\w+\s+попадан\w*|ты\s+попал\b|вы\s+попали\b)',
    re.IGNORECASE,
)
_EXPLICIT_FAILURE = re.compile(
    r'\b(?:проверка\s+провален\w*|бросок\s+провален\w*|ты\s+промахнул\w*|вы\s+промахнул\w*)',
    re.IGNORECASE,
)


def narrative_mode_of(campaign=None):
    """Resolve effective narration verification mode: 'live' or 'strict'."""
    import os
    mode = None
    if isinstance(campaign, dict):
        master = campaign.get('master') or {}
        if isinstance(master, dict):
            mode = master.get('narrative_mode')
    if mode in ('live', 'strict'):
        return mode
    env = os.environ.get('SOLO_NARRATIVE_MODE', '').strip().lower()
    return 'live' if env == 'live' else 'strict'


def _allowed_corpus_text(packet, allowed):
    parts = list(allowed.get('description_sources') or [])
    for lines in (allowed.get('dialogue_sources') or {}).values():
        parts.extend(lines)
    for item in packet.get('outcomes') or []:
        parts.append(str(item.get('outcome') or ''))
    return ' '.join(str(x) for x in parts)


def verify_live(value, packet):
    """Invariant-based verifier for lively literary GM prose (mode='live').

    Allows free paraphrasing, atmosphere and natural Russian dialogue while
    blocking unverified state proposals, absent NPC speakers, invented currency,
    dice/DC/HP/damage numbers, outcome polarity flips, sealed terms and engine leaks.
    """
    if not isinstance(value, dict):
        raise CanonViolation('Malformed narrator payload')
    if value.get('proposals'):
        raise CanonViolation('Narrator cannot introduce unverified proposals')

    allowed = sources(packet)
    desc = str(value.get('description') or '').strip()
    dialogue = value.get('dialogue') or []
    if not desc and not dialogue:
        raise CanonViolation('Empty narrator response')

    all_chunks = [desc] if desc else []
    for segment in dialogue:
        if not isinstance(segment, dict):
            raise CanonViolation('Malformed dialogue segment')
        speaker = str(segment.get('speaker') or '').strip()
        reply_text = str(segment.get('text') or '').strip()
        if speaker not in allowed['dialogue_sources']:
            raise CanonViolation('Unconfirmed NPC speaker')
        if not reply_text:
            raise CanonViolation('Empty NPC reply')
        all_chunks.append(reply_text)

    combined = '\n'.join(all_chunks)
    if _THINK_TAG.search(combined) or _ENGINE_LEAK.search(combined):
        raise CanonViolation('Narrator leaked internal reasoning or engine tokens')

    corpus = _allowed_corpus_text(packet, allowed)
    corpus_lower = corpus.casefold()
    allowed_numbers = set(re.findall(r'\d+', corpus))

    for match in _CURRENCY_CLAIM.finditer(combined):
        if match.group(1) not in allowed_numbers:
            raise CanonViolation('Narrator invented currency amount')

    for match in _DICE_CLAIM.finditer(combined):
        formula = re.sub(r'\s+', '', match.group(1)).casefold()
        if formula not in re.sub(r'\s+', '', corpus_lower):
            raise CanonViolation('Narrator invented dice formula')

    for match in _DC_CLAIM.finditer(combined):
        if match.group(1) not in allowed_numbers:
            raise CanonViolation('Narrator invented difficulty class')

    for match in _HP_DAMAGE_CLAIM.finditer(combined):
        num = match.group(1) or match.group(2)
        if num and num not in allowed_numbers:
            raise CanonViolation('Narrator invented HP or damage number')

    # Outcome polarity check when engine outcomes are unambiguous
    outcomes_text = ' '.join(str(item.get('outcome') or '') for item in (packet.get('outcomes') or [])).casefold()
    if outcomes_text:
        has_fail = any(tok in outcomes_text for tok in ('неудача', 'провал', 'мимо', 'промах'))
        has_win = any(tok in outcomes_text for tok in ('успех', 'попал', 'попадание', 'критический'))
        if has_fail and not has_win and _EXPLICIT_SUCCESS.search(combined):
            raise CanonViolation('Narrator flipped failed outcome into success')
        if has_win and not has_fail and _EXPLICIT_FAILURE.search(combined):
            raise CanonViolation('Narrator flipped successful outcome into failure')

    # Optional sealed/forbidden terms guard
    for term in (packet.get('forbidden_terms') or packet.get('sealed_terms') or []):
        needle = str(term or '').strip().casefold()
        if len(needle) >= 4 and needle in combined.casefold():
            raise CanonViolation('Narrator leaked sealed secret')

    return value

