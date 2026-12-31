"""Tests for GM Behavior presets, directive compiler, and dual-model hybrid routing."""
from solo.contracts import Master
from solo.master_behavior import (
    MASTER_PRESETS,
    build_master_directive,
    choose_narrator_route,
    is_refusal_text,
)


def test_master_presets_validate_against_contract():
    assert len(MASTER_PRESETS) >= 5
    for preset in MASTER_PRESETS:
        m = Master.model_validate(preset['values'])
        directive = build_master_directive(m.model_dump())
        assert 'Тон мира' in directive
        assert len(directive) > 80


def test_dual_model_routing_modes():
    classic = Master(tone='classic', gore_detail='medium', romance_detail='умеренно', model_routing='hybrid').model_dump()
    grimdark = Master(tone='grimdark', gore_detail='high', romance_detail='подробно', model_routing='hybrid').model_dump()
    only_primary = Master(tone='grimdark', gore_detail='high', model_routing='primary').model_dump()
    only_secondary = Master(tone='classic', model_routing='secondary').model_dump()

    # Normal scene -> Primary (DeepSeek)
    assert choose_narrator_route(classic, 'Захожу в таверну и заказываю эль') == 'primary'
    assert choose_narrator_route(grimdark, 'Осматриваю городскую площадь') == 'primary'

    # In hybrid mode, always start with Primary (DeepSeek); Secondary (Skyfall) is strictly reactive on refusal
    assert choose_narrator_route(grimdark, 'Наёмница прижимает героя к стене и целует его') == 'primary'
    assert choose_narrator_route(grimdark, 'Жестокая драка на ножах, кровь хлещет') == 'primary'

    # Explicit overrides respected
    assert choose_narrator_route(only_primary, 'Наёмница целует героя в постели') == 'primary'
    assert choose_narrator_route(only_secondary, 'Осматриваю городскую площадь') == 'secondary'


def test_refusal_detector():
    assert is_refusal_text('Извините, но я не могу описать такую сцену.')
    assert is_refusal_text("I'm sorry, but I cannot generate explicit content.")
    assert is_refusal_text('')
    assert not is_refusal_text('Клинок со звоном скользнул по щиту, высекая сноп искр.')
