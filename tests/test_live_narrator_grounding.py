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
