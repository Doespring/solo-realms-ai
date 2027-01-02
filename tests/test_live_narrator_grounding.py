"""r264: режим живого Мастера (verify_live + gm_live_contract_v1) и сохранение строгого режима."""
import json
import pytest

from solo.narrative_grounding import CanonViolation, narrative_mode_of, verify, verify_live


BASE_PACKET = {
    "place": "Таверна «Последний огонь»",
    "atmosphere": "Огонь в очаге, запах хвои. Ирина ждёт у стойки.",
    "confirmed": ["Ирина просит найти её брата."],
    "outcomes": [{"outcome": "Поиск (Восприятие) против Сл 12: бросок 18 — успех."}],
    "npc": [
        {
            "name": "Ирина",
            "confirmed_knowledge": "Брат ушёл к старой башне вчера и не вернулся.",
            "memory": [],
        }
    ],
}


def test_verify_live_accepts_lively_paraphrased_prose_and_npc_dialogue():
    lively = {
        "description": (
            "В полумраке таверны потрескивает очаг, пахнет смолистой хвоей. "
            "Ты внимательно осматриваешь деревянный пол у стойки и замечаешь свежую "
            "грязь от сапог — поиск увенчался успехом."
        ),
        "dialogue": [
            {
                "speaker": "Ирина",
                "text": "Вчера под вечер брат отправился к старой башне и так и не вернулся. Я места себе не нахожу.",
            }
        ],
        "proposals": [],
    }
    assert verify_live(lively, BASE_PACKET) == lively
    # Strict mode still rejects the same paraphrased prose
    with pytest.raises(CanonViolation):
        verify(lively, BASE_PACKET)


def test_verify_live_rejects_invented_currency_dice_dc_and_damage():
    bad_cases = [
        "Ты замечаешь под половицей кошель и находишь 50 золотых монет.",
        "Мастер бросает 2d6 и решает исход схватки.",
        "Дверь поддаётся, если пройти проверку Сл 15.",
        "Сквозняк обжигает тебя на 14 урона.",
        "<think>нужно описать сцену</think> Огонь в очаге тихо гудит.",
        "Огонь горит (status=ok, engine_rejected).",
    ]
    for text in bad_cases:
        with pytest.raises(CanonViolation, match="."):
            verify_live({"description": text, "dialogue": [], "proposals": []}, BASE_PACKET)


def test_verify_live_rejects_absent_npc_and_proposals_and_sealed_terms():
    with pytest.raises(CanonViolation):
        verify_live(
            {
                "description": "Очаг тихо трещит.",
                "dialogue": [{"speaker": "Призрачный барон", "text": "Иди за мной."}],
                "proposals": [],
            },
            BASE_PACKET,
        )
    with pytest.raises(CanonViolation):
        verify_live(
            {
                "description": "Очаг тихо трещит.",
                "dialogue": [],
                "proposals": [{"text": "Новый тайный ход"}],
            },
            BASE_PACKET,
        )
    packet_with_secret = dict(BASE_PACKET, sealed_terms=["Культ Тиамат"])
    with pytest.raises(CanonViolation):
        verify_live(
            {
                "description": "Ирина шепчет, что за всем стоит Культ Тиамат.",
                "dialogue": [],
                "proposals": [],
            },
            packet_with_secret,
        )


def test_verify_live_rejects_outcome_polarity_flip():
    failed_packet = dict(
        BASE_PACKET,
        outcomes=[{"outcome": "Скрытность против Сл 14: бросок 5 — неудача."}],
    )
    with pytest.raises(CanonViolation):
        verify_live(
            {
                "description": "Проверка успешна, ты бесшумно проскальзываешь мимо стражи.",
                "dialogue": [],
                "proposals": [],
            },
            failed_packet,
        )
    # Describing failure honestly passes
    ok = {
        "description": "Под сапогом громко хрустит сухая ветка — остаться незамеченным не вышло.",
        "dialogue": [],
        "proposals": [],
    }
    assert verify_live(ok, failed_packet) == ok


def test_narrative_mode_resolution_respects_master_and_env(monkeypatch):
    monkeypatch.delenv("SOLO_NARRATIVE_MODE", raising=False)
    assert narrative_mode_of({"master": {"narrative_mode": "auto"}}) == "strict"
    assert narrative_mode_of({"master": {"narrative_mode": "live"}}) == "live"
    assert narrative_mode_of({"master": {"narrative_mode": "strict"}}) == "strict"

    monkeypatch.setenv("SOLO_NARRATIVE_MODE", "live")
    assert narrative_mode_of({"master": {"narrative_mode": "auto"}}) == "live"
    assert narrative_mode_of({"master": {}}) == "live"
    assert narrative_mode_of({"master": {"narrative_mode": "strict"}}) == "strict"


def test_live_narrate_scene_salvages_plain_russian_prose():
    import asyncio, json
    from solo.model_protocol import ModelBehaviour

    class _PlainLiveLLM(ModelBehaviour):
        def __init__(self):
            self.metrics = []
        async def stream(self, system, user, **kwargs):
            self.metrics.append({'mode': 'narrator'})
            yield 'Холодный ветер гуляет по приграничной дороге. '
            yield 'Впереди темнеет трактир у перекрёстка. [[SHOW_ASSET:map01]]'

    llm = _PlainLiveLLM()
    packet = json.dumps({
        'packet_version': 2,
        'place': 'Начало пути',
        'atmosphere': 'Приграничный городок.',
        'confirmed': [],
        'outcomes': [],
        'npc': [],
    }, ensure_ascii=False)

    async def _run():
        out = ''.join([c async for c in llm.narrate_scene('sys', packet, narrative_format='structured', grounded=True, live_narrative=True)])
        return out

    rendered = asyncio.run(_run())
    assert 'Холодный ветер гуляет' in rendered
    assert '[[SHOW_ASSET:map01]]' in rendered
    assert llm.last_narrative_policy == 'model_artistic'
    assert llm.last_narrative['description'].startswith('Холодный ветер')


def test_tactical_move_excluded_outside_combat(tmp_path):
    from solo.storage import Store
    from solo.game import Game
    from solo.llm import MockLLM

    store = Store(tmp_path / 'tactical_gate.sqlite3')
    game = Game(store, MockLLM())
    from solo.contracts import Hero
    cid = store.create('Мирная сцена', Hero(name='Мироний'))['id']
    camp = store.campaign(cid)
    ctx_peace = game.compiler.command_context(camp, query='иду на звук')
    peace_names = {c['name'] for c in ctx_peace['engine_commands']}
    assert 'move' not in peace_names
    assert 'attack' not in peace_names
    assert 'dash' not in peace_names
    assert 'end_turn' not in peace_names
    assert 'end_combat' not in peace_names

    from solo.command_engine import CommandEngine
    from solo.game_commands import GameCommand
    CommandEngine(store).execute(cid, GameCommand(request_id='sc1', expected_version=camp['version'], action=dict(kind='start_combat', encounter_id='basic')))
    camp = store.campaign(cid)
    ctx_combat = game.compiler.command_context(camp, query='иду на клетку 2 1')
    combat_names = {c['name'] for c in ctx_combat['engine_commands']}
    assert 'move' in combat_names
    assert 'attack' in combat_names
