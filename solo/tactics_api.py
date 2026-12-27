"""HTTP API routes for Project 3 (Tactics 2.0, Reactions, Peaceful Combat Exit, Auto-Loot & Shop)."""
from __future__ import annotations

from fastapi import HTTPException

from .combat_tactics import (
    activate_reaction,
    claim_combat_loot,
    compute_cover_between,
    ensure_tactics_state,
    generate_biome_props,
    generate_combat_loot,
    get_tactics_snapshot,
    haggle_shop,
    interact_prop,
    place_spell_zone,
    resolve_peaceful_combat_exit,
    shop_buy_item,
    shop_sell_item,
)
from .storage import dump


def register_tactics_api(app, store) -> None:
    @app.get('/api/campaigns/{campaign}/tactics')
    def api_get_tactics(campaign: str):
        try:
            return get_tactics_snapshot(store, campaign)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/tactics/init-props')
    def api_init_props(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            with store.connection(True) as db:
                camp = store.campaign(campaign, db)
                st = camp['state']
                tac = ensure_tactics_state(st)
                tac['props'] = generate_biome_props(str(b.get('map_url') or st.get('active_combat_map') or ''))
                db.execute('UPDATE campaigns SET state=? WHERE id=?', (dump(st), campaign))
            return {'props': tac['props']}
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/tactics/interact')
    def api_interact_prop(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return interact_prop(store, campaign, str(b.get('prop_id') or ''), str(b.get('action') or 'use'))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/tactics/cover')
    def api_check_cover(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            snap = get_tactics_snapshot(store, campaign)
            a = (int(b.get('x1', 0)), int(b.get('y1', 0)))
            c = (int(b.get('x2', 0)), int(b.get('y2', 0)))
            return compute_cover_between(snap['props'], a, c)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/tactics/zone')
    def api_place_zone(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return place_spell_zone(store, campaign, str(b.get('spell_id') or ''), int(b.get('x', 8)), int(b.get('y', 6)))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/tactics/reaction')
    def api_trigger_reaction(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return activate_reaction(store, campaign, str(b.get('reaction_id') or ''))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/combat/peaceful-exit')
    def api_peaceful_exit(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return resolve_peaceful_combat_exit(store, campaign, str(b.get('method') or ''), bribe_gp=int(b.get('bribe_gp') or 25))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/loot/roll')
    def api_roll_loot(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return {'loot': generate_combat_loot(store, campaign, int(b.get('enemies_count') or 1))}
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/loot/claim')
    def api_claim_loot(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return claim_combat_loot(store, campaign, loot_id=str(b.get('loot_id') or ''), claim_all=bool(b.get('all', False)))
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc

    @app.post('/api/campaigns/{campaign}/shop/haggle')
    def api_shop_haggle(campaign: str):
        try:
            return haggle_shop(store, campaign)
        except KeyError as exc:
            raise HTTPException(404, 'Кампания не найдена.') from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/shop/buy')
    def api_shop_buy(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return shop_buy_item(store, campaign, str(b.get('item_id') or ''), int(b.get('qty') or 1))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post('/api/campaigns/{campaign}/shop/sell')
    def api_shop_sell(campaign: str, body: dict):
        b = body if isinstance(body, dict) else {}
        try:
            return shop_sell_item(store, campaign, str(b.get('item_id') or ''), int(b.get('qty') or 1))
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
