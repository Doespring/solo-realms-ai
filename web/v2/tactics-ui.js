/* Solo Realms AI — Project 3 Tactics 2.0 UI (r363).
   - No permanent shop button anywhere: trading ONLY appears when a real merchant is present in the scene.
   - Panel stays completely hidden outside combat unless there is pending loot or an active scene merchant.
*/
(function () {
  'use strict';

  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function toast(msg) {
    if (typeof window.soloShowToast === 'function') window.soloShowToast(msg);
  }

  async function apiJson(url, method, body) {
    const opts = { method: method || 'GET', credentials: 'same-origin', headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(url, opts);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      const msg = (d && d.detail && (d.detail.message || d.detail)) || d.message || ('Ошибка HTTP ' + r.status);
      throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
    }
    return d;
  }

  function curCid() {
    return localStorage.getItem('solo-campaign') || '';
  }

  function ensureShopDialog() {
    let dlg = document.getElementById('shop-dlg');
    if (dlg) return dlg;
    dlg = document.createElement('dialog');
    dlg.id = 'shop-dlg';
    dlg.className = 'shop-dlg';
    dlg.innerHTML =
      '<div class="dir-dlg-head">' +
        '<div><span class="menu-caption">Торговля в сцене</span><h3 id="shop-dlg-title" class="font-book dir-dlg-title">Торговец</h3></div>' +
        '<button type="button" class="icon-button" data-close-shop aria-label="Закрыть">✕</button>' +
      '</div>' +
      '<div id="shop-dlg-body"></div>';
    document.body.appendChild(dlg);
    dlg.querySelector('[data-close-shop]').addEventListener('click', () => dlg.close());
    return dlg;
  }

  async function openShop() {
    const cid = curCid();
    if (!cid) return;
    const dlg = ensureShopDialog();
    const titleEl = dlg.querySelector('#shop-dlg-title');
    const body = dlg.querySelector('#shop-dlg-body');
    body.innerHTML = '<p class="muted">Открываем прилавок…</p>';
    if (!dlg.open && typeof dlg.showModal === 'function') dlg.showModal();
    try {
      const data = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/tactics', 'GET');
      if (!data.shop_available) {
        body.innerHTML = '<p class="muted">Сейчас рядом нет торговца. Чтобы торговать, найдите лавку или обратитесь к купцу в сцене.</p>';
        return;
      }
      const shop = data.shop || {};
      if (titleEl) titleEl.textContent = shop.merchant_name || 'Торговец';
      const disc = Number(shop.discount_pct || 0);
      body.innerHTML =
        `<div class="tac-head">` +
          `<span>Кошелёк: <strong class="tabular-nums">${esc(data.gold_gp || 0)} зм</strong>${disc ? ' · скидка ' + esc(disc) + '%' : ''}</span>` +
          `<button type="button" id="shop-haggle-btn" class="tac-chip is-gold"${shop.haggled ? ' disabled' : ''}>${shop.haggled ? 'Торг проведён' : 'Поторговаться (−15%)'}</button>` +
        `</div>` +
        `<div class="shop-list">` +
          (shop.stock || []).map((it) => {
            const p = Math.max(0.5, Math.round(Number(it.price_gp || 1) * (1 - disc / 100) * 100) / 100);
            return (
              `<div class="shop-item">` +
                `<div class="shop-item-meta"><strong>${esc(it.name)}</strong><span>${esc(it.desc || '')}</span></div>` +
                `<span class="shop-price tabular-nums">${esc(p)} зм</span>` +
                `<button type="button" class="btn-secondary dir-mini-btn shop-buy-btn" data-item-id="${esc(it.id)}">Купить</button>` +
              `</div>`
            );
          }).join('') +
        `</div>`;
      const hag = body.querySelector('#shop-haggle-btn');
      if (hag && !shop.haggled) {
        hag.addEventListener('click', async () => {
          try {
            const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/shop/haggle', 'POST', {});
            toast(res.summary);
            openShop();
          } catch (e) { toast(e.message); }
        });
      }
      body.querySelectorAll('.shop-buy-btn').forEach((b) => {
        b.addEventListener('click', async () => {
          try {
            const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/shop/buy', 'POST', { item_id: b.dataset.itemId, qty: 1 });
            toast('Куплено: ' + res.bought + ' (осталось ' + res.gold_gp + ' зм)');
            openShop();
          } catch (e) { toast(e.message); }
        });
      });
    } catch (e) {
      body.innerHTML = `<p class="muted">${esc(e.message)}</p>`;
    }
  }

  async function refreshTacticsPanel(explicitCid) {
    const cid = explicitCid || curCid();
    const combatBar = document.getElementById('play-combat-bar');
    if (!cid || !combatBar) return;
    let data = null;
    try {
      data = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/tactics', 'GET');
      window.soloLastTactics = data;
    } catch (_e) { return; }

    let host = document.getElementById('tac-live-panel');
    if (!host) {
      host = document.createElement('div');
      host.id = 'tac-live-panel';
      host.className = 'tac-panel';
      combatBar.parentNode.insertBefore(host, combatBar.nextSibling);
    }

    const loot = data.pending_loot || [];
    const hasMerchant = Boolean(data.shop_available && !data.in_combat);

    // Hide panel completely if out of combat, no loot, and no narrative merchant present
    if (!data.in_combat && !loot.length && !hasMerchant) {
      host.hidden = true;
      host.innerHTML = '';
      return;
    }

    host.hidden = false;

    const morale = (data.morale_alerts || []).map((m) =>
      `<div class="tac-morale-alert">⚠ <strong>${esc(m.name)}</strong> (${esc(m.hp)}/${esc(m.max_hp)} HP): ${esc(m.hint)}</div>`
    ).join('');

    const props = data.in_combat
      ? (data.props || []).filter((p) => p.active !== false && ['barrel', 'chest', 'door', 'trap'].includes(p.kind))
      : [];
    const propsHtml = props.map((p) =>
      `<button type="button" class="tac-chip${p.kind === 'barrel' ? ' is-danger' : ''}" data-prop-id="${esc(p.id)}" data-prop-kind="${esc(p.kind)}">${esc(p.label)}</button>`
    ).join('');

    const reactHtml = data.in_combat
      ? (data.available_reactions || []).map((r) =>
          `<button type="button" class="tac-chip is-gold" data-react-id="${esc(r.id)}" title="${esc(r.desc)}">⚡ ${esc(r.name)}</button>`
        ).join('')
      : '';

    const lootHtml = loot.length
      ? `<div class="loot-banner"><div class="tac-head"><strong>Добыча после боя (${loot.length})</strong><button type="button" id="tac-loot-all" class="btn-primary dir-mini-btn">Забрать всё</button></div>` +
        `<div class="tac-row">${loot.map((l) => `<span class="tac-chip">${esc(l.name)}</span>`).join('')}</div></div>`
      : '';

    const exitHtml = data.in_combat
      ? `<div class="tac-row">` +
          `<button type="button" class="tac-chip" data-exit-m="flight">Бежать</button>` +
          `<button type="button" class="tac-chip" data-exit-m="parley">Переговоры</button>` +
          `<button type="button" class="tac-chip" data-exit-m="intimidate">Запугать</button>` +
          `<button type="button" class="tac-chip is-gold" data-exit-m="bribe">Подкуп (25 зм)</button>` +
          `<button type="button" class="tac-chip" data-exit-m="surrender">Принять сдачу</button>` +
        `</div>`
      : '';

    const merchantHtml = hasMerchant
      ? `<div class="tac-head"><span class="menu-caption">Торговец в сцене</span><button type="button" id="tac-open-shop" class="tac-chip is-gold">Торговать: ${esc((data.shop && data.shop.merchant_name) || 'Купец')} (${esc(data.gold_gp || 0)} зм)</button></div>`
      : '';

    host.innerHTML =
      morale +
      (data.in_combat ? `<div class="tac-head"><span class="menu-caption">Тактика и окружение</span></div>` : '') +
      merchantHtml +
      (reactHtml ? `<div class="tac-row">${reactHtml}</div>` : '') +
      (propsHtml ? `<div class="tac-row">${propsHtml}</div>` : '') +
      exitHtml +
      lootHtml;

    const shopBtn = host.querySelector('#tac-open-shop');
    if (shopBtn) shopBtn.addEventListener('click', openShop);

    host.querySelectorAll('[data-prop-id]').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/tactics/interact', 'POST', {
            prop_id: b.dataset.propId,
            action: b.dataset.propKind === 'barrel' ? 'detonate' : 'use',
          });
          toast(res.summary);
          refreshTacticsPanel(cid);
        } catch (e) { toast(e.message); }
      });
    });
    host.querySelectorAll('[data-react-id]').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/tactics/reaction', 'POST', { reaction_id: b.dataset.reactId });
          toast(res.summary);
          refreshTacticsPanel(cid);
        } catch (e) { toast(e.message); }
      });
    });
    host.querySelectorAll('[data-exit-m]').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/combat/peaceful-exit', 'POST', { method: b.dataset.exitM, bribe_gp: 25 });
          toast(res.summary);
          refreshTacticsPanel(cid);
          if (res.success && window.SoloDirectorUI) window.SoloDirectorUI.refresh(cid);
        } catch (e) { toast(e.message); }
      });
    });
    const lootAll = host.querySelector('#tac-loot-all');
    if (lootAll) {
      lootAll.addEventListener('click', async () => {
        try {
          const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/loot/claim', 'POST', { all: true });
          toast('Добыча забрана! Кошелёк: ' + res.gold_gp + ' зм');
          refreshTacticsPanel(cid);
        } catch (e) { toast(e.message); }
      });
    }
  }

  window.SoloTacticsUI = { refresh: refreshTacticsPanel, openShop };
})();
