/* Solo Realms AI v2 — Красивый интерактивный инвентарь и нарративная торговля (CSP-clean) */
(() => {
  const CAT_LABELS = {
    all: 'Все',
    weapon: 'Оружие',
    armor: 'Броня',
    shield: 'Щиты',
    consumable: 'Расходники',
    ammunition: 'Боеприпасы',
    tool: 'Инструменты',
    gear: 'Снаряжение',
  };

  const RARITY_RU = {
    common: 'Обычный',
    uncommon: 'Необычный',
    rare: 'Редкий',
    'very rare': 'Очень редкий',
    very_rare: 'Очень редкий',
    legendary: 'Легендарный',
    artifact: 'Артефакт',
  };

  function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function formatCoins(cp) {
    const total = Math.max(0, Math.round(Number(cp || 0)));
    const gp = Math.floor(total / 100);
    const sp = Math.floor((total % 100) / 10);
    const rem = total % 10;
    const parts = [];
    if (gp || (!sp && !rem)) parts.push(`${gp} зм`);
    if (sp) parts.push(`${sp} см`);
    if (rem) parts.push(`${rem} мм`);
    return parts.join(' ');
  }

  function iconName(type, slug) {
    const s = String(slug || '').toLowerCase();
    if (type === 'head' || s.includes('helm') || s.includes('hat') || s.includes('crown')) return 'head';
    if (type === 'cloak' || s.includes('cloak') || s.includes('cape')) return 'cloak';
    if (type === 'hands' || s.includes('glove') || s.includes('gauntlet')) return 'hands';
    if (type === 'feet' || s.includes('boot') || s.includes('shoe')) return 'feet';
    if (type === 'neck' || s.includes('amulet') || s.includes('necklace') || s.includes('pendant')) return 'neck';
    if (type === 'ring1' || type === 'ring2' || s.includes('ring')) return 'ring';
    if (type === 'ranged' || s.includes('bow') || s.includes('crossbow')) return 'ranged';
    if (type === 'shield' || s.includes('shield')) return 'shield';
    if (s.includes('robe') || s.includes('clothes')) return 'robe';
    if (type === 'armor' || s.includes('armor') || s.includes('mail') || s.includes('plate') || s.includes('leather')) return 'armor';
    if (s.includes('dagger') || s.includes('knife')) return 'dagger';
    if (s.includes('staff') || s.includes('wand') || s.includes('rod')) return 'staff';
    if (type === 'weapon' || s.includes('sword') || s.includes('axe') || s.includes('mace') || s.includes('spear') || s.includes('rapier') || s.includes('scimitar')) return 'weapon';
    if (type === 'consumable' || s.includes('potion') || s.includes('healer') || s.includes('herbal')) return 'potion';
    if (type === 'ammunition' || s.includes('arrow') || s.includes('bolt') || s.includes('quiver')) return 'arrows';
    if (s.includes('scroll') || s.includes('parchment')) return 'scroll';
    if (s.includes('book') || s.includes('tome')) return 'book';
    if (s.includes('pouch') || s.includes('coin')) return 'pouch';
    if (type === 'tool' || s.includes('tools') || s.includes('supplies') || s.includes('kit')) return 'tools';
    return 'bag';
  }

  function iconSvg(type, slug) {
    const name = iconName(type, slug);
    return `<img class="inv-img" src="/static/assets/icons/${name}.svg?v=r308" alt="" loading="lazy" />`;
  }

  function filterMatch(item, filter) {
    if (filter === 'all') return true;
    if (filter === 'armor') return item.type === 'armor' || item.type === 'shield';
    if (filter === 'consumable') return item.type === 'consumable' || item.type === 'ammunition';
    if (filter === 'gear') return !['weapon', 'armor', 'shield', 'consumable', 'ammunition'].includes(item.type);
    return item.type === filter;
  }

  async function apiJson(url, body) {
    const opts = { credentials: 'same-origin' };
    if (body !== undefined) {
      opts.method = 'POST';
      opts.headers = { 'Content-Type': 'application/json' };
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(url, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const msg = typeof data.detail === 'string' ? data.detail : (data.message || 'Действие не выполнено.');
      throw new Error(msg);
    }
    return data;
  }

  function renderInventoryPane(pane, cid, fallbackItems, fallbackGold) {
    const ui = {
      data: null,
      filter: 'all',
      mode: 'bag', // 'bag' | 'trade'
      selectedId: null,
      merchantIdx: 0,
      statusMsg: '',
      busy: false,
    };

    async function load() {
      if (!cid) {
        ui.data = { items: fallbackItems || [], wallet_cp: Math.round(Number(fallbackGold || 0) * 100), equipment: {}, weight_lb: 0, capacity_lb: 150, merchants: [] };
        draw();
        return;
      }
      try {
        ui.data = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/inventory');
      } catch (e) {
        ui.data = { items: fallbackItems || [], wallet_cp: Math.round(Number(fallbackGold || 0) * 100), equipment: {}, weight_lb: 0, capacity_lb: 150, merchants: [] };
      }
      draw();
    }

    async function runCmd(payload, okText) {
      if (!cid || ui.busy) return;
      ui.busy = true;
      ui.statusMsg = 'Выполняю…';
      draw();
      try {
        await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/inventory/command', Object.assign({ request_id: crypto.randomUUID() }, payload));
        ui.statusMsg = okText || 'Готово.';
        window.dispatchEvent(new CustomEvent('solo:refresh'));
        await load();
      } catch (e) {
        ui.statusMsg = String(e.message || e);
      } finally {
        ui.busy = false;
        draw();
      }
    }

    async function runTrade(merchantId, kind, itemObj) {
      if (!cid || ui.busy) return;
      ui.busy = true;
      ui.statusMsg = kind === 'buy' ? 'Согласую покупку…' : 'Согласую продажу…';
      draw();
      try {
        const draft = {
          request_id: crypto.randomUUID(),
          merchant: merchantId,
          kind,
          take: kind === 'buy' ? [{ item: itemObj.id, quantity: 1 }] : [],
          give: kind === 'sell' ? [{ item: itemObj.id, quantity: 1 }] : [],
        };
        const quote = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/trade/quote', draft);
        const offerId = quote.id || quote.offer_id || (quote.offer && quote.offer.id);
        if (!offerId) throw new Error('Торговец не смог оформить предложение.');
        await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/trade/apply', {
          request_id: crypto.randomUUID(),
          offer: offerId,
          confirm: true,
        });
        ui.statusMsg = kind === 'buy'
          ? `Куплено: ${itemObj.display_name || itemObj.name}.`
          : `Продано: ${itemObj.display_name || itemObj.name}.`;
        window.dispatchEvent(new CustomEvent('solo:refresh'));
        await load();
      } catch (e) {
        ui.statusMsg = String(e.message || e);
      } finally {
        ui.busy = false;
        draw();
      }
    }

    function draw() {
      const inv = ui.data || { items: [], wallet_cp: 0, equipment: {}, weight_lb: 0, capacity_lb: 150, merchants: [] };
      const items = inv.items || [];
      const eq = inv.equipment || {};
      const equippedIds = new Set(Object.values(eq).filter(Boolean));
      const merchants = inv.merchants || [];
      if (!merchants.length && ui.mode === 'trade') ui.mode = 'bag';

      const findById = (id) => items.find((x) => x.id === id) || null;
      if (ui.selectedId && !findById(ui.selectedId)) ui.selectedId = null;
      if (!ui.selectedId && items.length) ui.selectedId = items[0].id;

      pane.replaceChildren();

      /* 1. Шапка: кошелёк + вес + (если есть торговец в сцене) переключатель Торговли */
      const top = document.createElement('div');
      top.className = 'inv-topbar';
      const stats = document.createElement('div');
      stats.className = 'inv-stats';
      stats.innerHTML =
        `<span class="inv-pill is-gold"><strong>Кошелёк:</strong> ${esc(formatCoins(inv.wallet_cp))}</span>` +
        `<span class="inv-pill"><strong>Вес:</strong> ${esc(inv.weight_lb ?? 0)} / ${esc(inv.capacity_lb ?? 150)} фт</span>` +
        `<span class="inv-pill"><strong>Настройка:</strong> ${esc(inv.attuned_count ?? 0)} / ${esc(inv.attuned_max ?? 3)}</span>`;
      top.append(stats);

      if (merchants.length) {
        const switcher = document.createElement('div');
        switcher.className = 'inv-mode-switch';
        const bagBtn = document.createElement('button');
        bagBtn.type = 'button';
        bagBtn.className = 'inv-mode-btn' + (ui.mode === 'bag' ? ' is-active' : '');
        bagBtn.textContent = 'Рюкзак';
        bagBtn.addEventListener('click', () => { ui.mode = 'bag'; draw(); });

        const trBtn = document.createElement('button');
        trBtn.type = 'button';
        trBtn.className = 'inv-mode-btn' + (ui.mode === 'trade' ? ' is-active' : '');
        trBtn.textContent = `Торговля (${merchants[0].name})`;
        trBtn.addEventListener('click', () => { ui.mode = 'trade'; draw(); });

        switcher.append(bagBtn, trBtn);
        top.append(switcher);
      }
      pane.append(top);

      if (ui.statusMsg) {
        const notice = document.createElement('p');
        notice.className = 'inv-status-msg';
        notice.textContent = ui.statusMsg;
        pane.append(notice);
      }

      /* 2. Режим ТОРГОВЛЯ (только если торговец реально в сцене!) */
      if (ui.mode === 'trade' && merchants.length) {
        const m = merchants[ui.merchantIdx] || merchants[0];
        const tradeWrap = document.createElement('div');
        tradeWrap.className = 'inv-trade-grid';

        const shopCol = document.createElement('div');
        shopCol.className = 'inv-trade-col';
        shopCol.innerHTML = `<h4 class="inv-subhead">Лавка: ${esc(m.name)}</h4>`;
        const shopList = document.createElement('div');
        shopList.className = 'inv-trade-list';
        for (const st of m.stock || []) {
          const row = document.createElement('div');
          row.className = 'inv-trade-row';
          row.innerHTML = `<span class="inv-icon-box">${iconSvg(st.type, st.catalog || st.slug)}</span>` +
            `<div class="inv-trade-info"><strong>${esc(st.display_name || st.name)}</strong><small>${esc(formatCoins(st.price_cp || Math.round((st.cost_gp || 0) * 100)))}${st.quantity > 1 ? ` · в наличии ${st.quantity}` : ''}</small></div>`;
          const buyBtn = document.createElement('button');
          buyBtn.type = 'button';
          buyBtn.className = 'hero-action-btn is-primary';
          buyBtn.disabled = ui.busy;
          buyBtn.textContent = 'Купить';
          buyBtn.addEventListener('click', () => runTrade(m.id, 'buy', st));
          row.append(buyBtn);
          shopList.append(row);
        }
        if (!(m.stock || []).length) shopList.innerHTML = '<p class="hero-identity-meta">У торговца сейчас нет товаров.</p>';
        shopCol.append(shopList);

        const bagCol = document.createElement('div');
        bagCol.className = 'inv-trade-col';
        bagCol.innerHTML = '<h4 class="inv-subhead">Продать из рюкзака</h4>';
        const sellList = document.createElement('div');
        sellList.className = 'inv-trade-list';
        const sellable = items.filter((it) => !it.readonly);
        for (const it of sellable) {
          const row = document.createElement('div');
          row.className = 'inv-trade-row';
          row.innerHTML = `<span class="inv-icon-box">${iconSvg(it.type, it.catalog || it.slug)}</span>` +
            `<div class="inv-trade-info"><strong>${esc(it.display_name || it.name)}${it.quantity > 1 ? ` ×${it.quantity}` : ''}</strong><small>Оценка ~${esc(formatCoins(Math.floor((it.value_cp || Math.round((it.cost_gp || 0) * 100)) * 0.5)))}</small></div>`;
          const sellBtn = document.createElement('button');
          sellBtn.type = 'button';
          sellBtn.className = 'hero-action-btn';
          sellBtn.disabled = ui.busy;
          sellBtn.textContent = 'Продать';
          sellBtn.addEventListener('click', () => runTrade(m.id, 'sell', it));
          row.append(sellBtn);
          sellList.append(row);
        }
        if (!sellable.length) sellList.innerHTML = '<p class="hero-identity-meta">Нет предметов для продажи.</p>';
        bagCol.append(sellList);

        tradeWrap.append(shopCol, bagCol);
        pane.append(tradeWrap);
        return;
      }

      /* 3. Все 11 слотов экипировки в стиле BG3 */
      const slotsRow = document.createElement('div');
      slotsRow.className = 'inv-slots inv-slots-bg3';
      const slotDefs = [
        ['weapon', 'Осн. рука'],
        ['shield', 'Вторая рука'],
        ['ranged', 'Дальний бой'],
        ['armor', 'Доспех'],
        ['head', 'Голова'],
        ['cloak', 'Плащ'],
        ['hands', 'Перчатки'],
        ['feet', 'Сапоги'],
        ['neck', 'Амулет'],
        ['ring1', 'Кольцо I'],
        ['ring2', 'Кольцо II'],
      ];
      for (const [slotKey, slotLabel] of slotDefs) {
        const it = eq[slotKey] ? findById(eq[slotKey]) : null;
        const card = document.createElement('div');
        card.className = 'inv-slot-card' + (it ? ' is-filled' : '');
        card.innerHTML = `<span class="inv-icon-box">${iconSvg(slotKey, it && (it.catalog || it.slug))}</span>` +
          `<div class="inv-slot-meta"><small>${slotLabel}</small><strong>${esc(it ? (it.display_name || it.name) : 'Пусто')}</strong></div>`;
        if (it) {
          const rm = document.createElement('button');
          rm.type = 'button';
          rm.className = 'inv-slot-unequip';
          rm.textContent = 'Снять';
          rm.disabled = ui.busy;
          rm.addEventListener('click', (ev) => {
            ev.stopPropagation();
            runCmd({ kind: 'unequip', slot: slotKey }, `Снято: ${it.display_name || it.name}.`);
          });
          card.append(rm);
          card.addEventListener('click', () => { ui.selectedId = it.id; draw(); });
        }
        slotsRow.append(card);
      }
      pane.append(slotsRow);

      /* 4. Фильтры категорий */
      const filters = document.createElement('div');
      filters.className = 'inv-filters';
      for (const key of ['all', 'weapon', 'armor', 'consumable', 'gear']) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'inv-filter-btn' + (ui.filter === key ? ' is-active' : '');
        btn.textContent = CAT_LABELS[key];
        btn.addEventListener('click', () => { ui.filter = key; draw(); });
        filters.append(btn);
      }
      pane.append(filters);

      /* 5. Основная область: сетка предметов + карточка-инспектор */
      const visible = items.filter((it) => filterMatch(it, ui.filter));
      if (!visible.length) {
        const empty = document.createElement('p');
        empty.className = 'hero-identity-meta';
        empty.textContent = items.length ? 'В этой категории предметов нет.' : 'Инвентарь пока пуст.';
        pane.append(empty);
        return;
      }

      const layout = document.createElement('div');
      layout.className = 'inv-body-grid';

      const grid = document.createElement('div');
      grid.className = 'inv-items-grid';
      for (const it of visible) {
        const isSel = it.id === ui.selectedId;
        const isEq = equippedIds.has(it.id);
        const rarityClass = 'rarity-' + String(it.rarity || 'common').toLowerCase().replace(/\s+/g, '_');
        const tile = document.createElement('button');
        tile.type = 'button';
        tile.className = `inv-item-tile ${rarityClass}${isSel ? ' is-selected' : ''}${isEq ? ' is-equipped' : ''}`;
        tile.innerHTML =
          `<span class="inv-icon-box">${iconSvg(it.type, it.catalog || it.slug)}</span>` +
          `<span class="inv-tile-name">${esc(it.display_name || it.name)}</span>` +
          (it.quantity > 1 ? `<span class="inv-qty">×${it.quantity}</span>` : '') +
          (isEq ? '<span class="inv-eq-dot" title="Надето">✓</span>' : '');
        tile.addEventListener('click', () => { ui.selectedId = it.id; draw(); });
        grid.append(tile);
      }

      const sel = findById(ui.selectedId) || visible[0];
      const insp = document.createElement('aside');
      insp.className = 'inv-inspector';
      if (sel) {
        const isEq = equippedIds.has(sel.id);
        const catName = CAT_LABELS[sel.type] || 'Снаряжение';
        const rarName = RARITY_RU[String(sel.rarity || 'common').toLowerCase()] || 'Обычный';
        const metaPills = [];
        if (sel.damage_text) metaPills.push(`Урон: ${sel.damage_text}`);
        if (sel.ac_text) metaPills.push(sel.ac_text);
        if (sel.weight_lb) metaPills.push(`${sel.weight_lb} фт`);
        if (sel.cost_gp) metaPills.push(`${sel.cost_gp} зм`);

        insp.innerHTML =
          `<div class="inv-insp-head"><span class="inv-icon-box is-lg">${iconSvg(sel.type, sel.catalog || sel.slug)}</span>` +
          `<div><h4>${esc(sel.display_name || sel.name)}${sel.quantity > 1 ? ` ×${sel.quantity}` : ''}</h4>` +
          `<small>${esc(catName)} · ${esc(rarName)}${isEq ? ' · Надето' : ''}</small></div></div>` +
          (metaPills.length ? `<div class="inv-insp-pills">${metaPills.map((m) => `<span>${esc(m)}</span>`).join('')}</div>` : '') +
          `<p class="inv-insp-desc">${esc(sel.description_text || 'Предмет снаряжения героя.')}</p>`;

        const actions = document.createElement('div');
        actions.className = 'inv-insp-actions';
        if (sel.equippable) {
          let slot = sel.preferred_slot || (sel.type === 'shield' ? 'shield' : (sel.type === 'armor' ? 'armor' : 'weapon'));
          if (slot === 'ring1' && eq.ring1 && eq.ring1 !== sel.id && !eq.ring2) slot = 'ring2';
          const equippedSlot = Object.keys(eq).find((k) => eq[k] === sel.id) || slot;
          const eqBtn = document.createElement('button');
          eqBtn.type = 'button';
          eqBtn.className = 'hero-action-btn is-primary';
          eqBtn.disabled = ui.busy;
          eqBtn.textContent = isEq ? 'Снять' : 'Надеть';
          eqBtn.addEventListener('click', () => {
            if (isEq) runCmd({ kind: 'unequip', slot: equippedSlot }, `Снято: ${sel.display_name || sel.name}.`);
            else runCmd({ kind: 'equip', item: sel.id, slot }, `Надето: ${sel.display_name || sel.name}.`);
          });
          actions.append(eqBtn);
        }
        if (sel.usable) {
          const useBtn = document.createElement('button');
          useBtn.type = 'button';
          useBtn.className = 'hero-action-btn is-primary';
          useBtn.disabled = ui.busy;
          useBtn.textContent = 'Использовать';
          useBtn.addEventListener('click', () => runCmd({ kind: 'use', item: sel.id }, `Использовано: ${sel.display_name || sel.name}.`));
          actions.append(useBtn);
        }
        if (merchants.length && !sel.readonly) {
          const sellBtn = document.createElement('button');
          sellBtn.type = 'button';
          sellBtn.className = 'hero-action-btn';
          sellBtn.disabled = ui.busy;
          sellBtn.textContent = `Продать (${merchants[0].name})`;
          sellBtn.addEventListener('click', () => runTrade(merchants[0].id, 'sell', sel));
          actions.append(sellBtn);
        }
        if (!sel.readonly) {
          const dropBtn = document.createElement('button');
          dropBtn.type = 'button';
          dropBtn.className = 'hero-action-btn';
          dropBtn.disabled = ui.busy;
          dropBtn.textContent = 'Выбросить';
          dropBtn.addEventListener('click', () => {
            if (window.confirm(`Выбросить «${sel.display_name || sel.name}»?`)) {
              runCmd({ kind: 'discard', item: sel.id }, `Выброшено: ${sel.display_name || sel.name}.`);
            }
          });
          actions.append(dropBtn);
        }
        if (actions.children.length) insp.append(actions);
      }

      layout.append(grid, insp);
      pane.append(layout);
    }

    load();
  }

  window.soloInventoryUI = { render: renderInventoryPane };
})();
