/* ── Solo Realms AI v2 · Foundry VTT Canvas + Argon/BG3 Combat HUD (r325) ─── */
(() => {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const CELL_PX = 52;
  const ASSET_VER = 'r326';

  const COND_RU = {
    prone: 'Сбит с ног', grappled: 'В захвате', restrained: 'Опутан',
    poisoned: 'Отравлен', frightened: 'Испуган', charmed: 'Очарован',
    blinded: 'Ослеплён', deafened: 'Оглушён', stunned: 'Ошеломлён',
    paralyzed: 'Парализован', unconscious: 'Без сознания', incapacitated: 'Недееспособен',
    invisible: 'Невидим', dodging: 'Уклонение', raging: 'Ярость',
    blessed: 'Благословение', concentrating: 'Концентрация', bloodied: 'Окровавлен',
  };

  const MONSTER_RU = {
    cultist: 'Культист', 'cultist fanatic': 'Фанатик культа',
    'kobold warrior': 'Кобольд-воин', kobold: 'Кобольд',
    'goblin warrior': 'Гоблин-воин', goblin: 'Гоблин',
    bandit: 'Разбойник', 'bandit captain': 'Главарь разбойников',
    wolf: 'Волк', 'dire wolf': 'Лютый волк',
    skeleton: 'Скелет', zombie: 'Зомби', ghoul: 'Упырь',
    guard: 'Стражник', ogre: 'Огр', orc: 'Орк',
    'giant spider': 'Гигантский паук', 'giant wolf spider': 'Гигантский паук',
    'giant rat': 'Гигантская крыса', 'black bear': 'Чёрный медведь',
    'brown bear': 'Бурый медведь', 'bugbear stalker': 'Багбир',
  };

  const WEAPON_RU = {
    longsword: { name: 'Длинный меч', range: 5, icon: 'weapon' },
    shortsword: { name: 'Короткий меч', range: 5, icon: 'weapon' },
    greatsword: { name: 'Двуручный меч', range: 5, icon: 'weapon' },
    greataxe: { name: 'Секира', range: 5, icon: 'weapon' },
    handaxe: { name: 'Ручной топор', range: 5, icon: 'weapon' },
    dagger: { name: 'Кинжал', range: 5, icon: 'dagger' },
    rapier: { name: 'Рапира', range: 5, icon: 'weapon' },
    scimitar: { name: 'Скимитар', range: 5, icon: 'weapon' },
    mace: { name: 'Булава', range: 5, icon: 'weapon' },
    spear: { name: 'Копьё', range: 5, icon: 'weapon' },
    quarterstaff: { name: 'Боевой посох', range: 5, icon: 'staff' },
    shortbow: { name: 'Короткий лук', range: 80, icon: 'ranged' },
    longbow: { name: 'Длинный лук', range: 150, icon: 'ranged' },
    'light-crossbow': { name: 'Лёгкий арбалет', range: 80, icon: 'ranged' },
    'hand-crossbow': { name: 'Ручной арбалет', range: 30, icon: 'ranged' },
    javelin: { name: 'Метательное копьё', range: 30, icon: 'ranged' },
    sling: { name: 'Праща', range: 30, icon: 'ranged' },
    dart: { name: 'Дротик', range: 20, icon: 'ranged' },
  };
  const RANGED_WEAPON_IDS = new Set(['shortbow', 'longbow', 'light-crossbow', 'hand-crossbow', 'heavy-crossbow', 'javelin', 'sling', 'dart']);

  const TOKEN_SLUGS = [
    ['cultist', 'token_cultist'], ['kobold', 'token_kobold'], ['goblin', 'token_goblin'],
    ['bandit', 'token_bandit'], ['wolf', 'token_wolf'], ['skeleton', 'token_skeleton'],
    ['zombie', 'token_zombie'], ['ghoul', 'token_ghoul'], ['orc', 'token_orc'],
    ['bugbear', 'token_orc'], ['guard', 'token_guard'], ['spider', 'token_spider'],
    ['ogre', 'token_ogre'],
  ];
  const PAINTED_TOKENS = new Set([
    'token_cultist', 'token_kobold', 'token_goblin', 'token_bandit',
    'token_wolf', 'token_skeleton', 'token_zombie', 'token_ghoul',
    'token_orc', 'token_guard', 'token_spider', 'token_ogre',
  ]);
  const MAP_BIOMES = [
    [/таверн|трактир|зал|комнат|подвал|погреб/, 'map_tavern'],
    [/лес|дорог|троп|рощ|полян|лагер/, 'map_forest'],
    [/подземел|катакомб|канализац|коридор|темниц/, 'map_dungeon'],
    [/пещер|грот|шахт|логово/, 'map_cave'],
    [/деревн|улиц|площад|город|переулок|гринест/, 'map_village'],
    [/руин|развалин|башн|храм|святилищ/, 'map_ruins'],
    [/мост|рек|брод|берег|переправ/, 'map_bridge'],
    [/склеп|кладбищ|могил|гробниц/, 'map_crypt'],
  ];
  const BIOME_OPTIONS = [
    { id: 'map_tavern', title: 'Таверна' },
    { id: 'map_forest', title: 'Лес / дорога' },
    { id: 'map_dungeon', title: 'Подземелье' },
    { id: 'map_cave', title: 'Пещера' },
    { id: 'map_village', title: 'Деревня / улица' },
    { id: 'map_ruins', title: 'Руины / храм' },
    { id: 'map_bridge', title: 'Мост / река' },
    { id: 'map_crypt', title: 'Склеп / кладбище' },
    { id: 'map_courtyard', title: 'Двор / площадь' },
  ];
  const PAINTED_MAPS = new Set([
    'map_courtyard', 'map_tavern', 'map_forest', 'map_dungeon',
    'map_cave', 'map_village', 'map_ruins', 'map_bridge', 'map_crypt',
  ]);
  const ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI'];

  // Persistent UI state
  let selectedTargetId = null;
  let rightTab = 'map';
  let mobileTab = 'map';
  let camZoom = 1.15;
  let camPanX = 0;
  let camPanY = 0;
  let camInitializedFor = null;
  let hoverRangeFt = null; // Range Ring preview when hovering an action button
  let pendingDamages = []; // Floating damage popups [{ target, amount, miss, crit }]
  let lastRenderCtx = null;

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };
  const svgEl = (tag, attrs) => {
    const n = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) n.setAttribute(k, String(v));
      }
    }
    return n;
  };

  function cellKey(x, y) { return `${x},${y}`; }
  function distFt(aPos, bPos) {
    if (!aPos || !bPos) return null;
    const dx = Math.abs(Number(aPos[0] || 0) - Number(bPos[0] || 0));
    const dy = Math.abs(Number(aPos[1] || 0) - Number(bPos[1] || 0));
    return Math.max(dx, dy) * 5;
  }

  function hpTier(hp, maxHp) {
    const cur = Number(hp ?? 0);
    const max = Math.max(1, Number(maxHp ?? 1));
    if (cur <= 0) return { cls: 'is-down', label: 'Повержен', pct: 0 };
    const pct = Math.round((cur / max) * 100);
    if (pct <= 25) return { cls: 'is-crit', label: 'При смерти', pct };
    if (pct <= 50) return { cls: 'is-bloodied', label: 'Окровавлен', pct };
    if (pct < 100) return { cls: 'is-wounded', label: 'Ранен', pct };
    return { cls: 'is-full', label: 'Здоров', pct: 100 };
  }

  function resourceMap(snap) {
    const map = {};
    const list = (snap && snap.hero && Array.isArray(snap.hero.resources)) ? snap.hero.resources : [];
    for (const r of list) if (r && r.id) map[r.id] = r.current;
    return map;
  }

  function formatCond(c) {
    const key = typeof c === 'string' ? c : (c && (c.condition || c.id || c.name)) || '';
    return COND_RU[key.toLowerCase()] || key;
  }

  function translateEnemyBase(rawName) {
    const s = String(rawName || 'Противник').trim();
    return MONSTER_RU[s.toLowerCase()] || s;
  }

  function buildDisplayNames(actors) {
    const counts = {};
    const seen = {};
    const out = {};
    for (const a of actors || []) {
      if (a.team === 'hero') { out[a.id] = a.name || 'Герой'; continue; }
      const base = translateEnemyBase(a.name);
      counts[base] = (counts[base] || 0) + 1;
    }
    for (const a of actors || []) {
      if (a.team === 'hero') continue;
      const base = translateEnemyBase(a.name);
      if (counts[base] > 1) {
        const idx = seen[base] || 0;
        seen[base] = idx + 1;
        out[a.id] = `${base} ${ROMAN[idx] || (idx + 1)}`;
      } else {
        out[a.id] = base;
      }
    }
    return out;
  }

  function resolveEnemyToken(actor) {
    const blob = `${actor.id || ''} ${actor.name || ''}`.toLowerCase();
    for (const [kw, tok] of TOKEN_SLUGS) {
      if (blob.includes(kw) && PAINTED_TOKENS.has(tok)) {
        return { kind: 'img', url: `/static/assets/combat/${tok}.jpg?v=${ASSET_VER}` };
      }
    }
    let icon = 'weapon';
    if (/skeleton|zombie|ghoul|undead|скелет|зомби|упыр|нежит/.test(blob)) icon = 'book';
    else if (/wolf|bear|spider|rat|beast|волк|медвед|паук|крыс|звер/.test(blob)) icon = 'dagger';
    else if (/guard|knight|soldier|страж|рыцар/.test(blob)) icon = 'shield';
    else if (/mage|cultist|wizard|warlock|маг|культист|колдун/.test(blob)) icon = 'staff';
    return { kind: 'medallion', iconUrl: `/static/assets/icons/${icon}.svg?v=r312` };
  }

  function resolveBattlemapUrl(snap) {
    const loc = String((snap && snap.location) || (document.getElementById('campaign-label') && document.getElementById('campaign-label').textContent) || '').toLowerCase();
    for (const [re, name] of MAP_BIOMES) {
      if (re.test(loc) && PAINTED_MAPS.has(name)) {
        return `/static/assets/combat/${name}.jpg?v=${ASSET_VER}`;
      }
    }
    return `/static/assets/combat/map_courtyard.jpg?v=${ASSET_VER}`;
  }

  function weaponInfo(battle, heroObj) {
    const slug = String((battle && battle.hero_weapon) || '').toLowerCase();
    if (slug && WEAPON_RU[slug]) return WEAPON_RU[slug];
    const eq = (heroObj && heroObj.equipment) || [];
    for (const it of eq) {
      const k = String(typeof it === 'string' ? it : (it && (it.slug || it.id || ''))).toLowerCase();
      if (WEAPON_RU[k]) return WEAPON_RU[k];
    }
    return { name: 'Атака', range: 5, icon: 'weapon' };
  }

  function pickDefaultTarget(actors) {
    const enemies = (actors || []).filter((a) => a.team !== 'hero' && Number(a.hp ?? 1) > 0);
    if (!enemies.length) return null;
    if (selectedTargetId && enemies.some((e) => e.id === selectedTargetId)) return selectedTargetId;
    selectedTargetId = enemies[0].id;
    return selectedTargetId;
  }

  /* ── BFS Shortest Path & Reachable Zone (for Free Movement + Drag Ruler) ─ */
  function computePaths(startX, startY, W, H, obstacles, difficult, occupied, maxFt) {
    const dist = new Map();
    const prev = new Map();
    const startK = cellKey(startX, startY);
    dist.set(startK, 0);
    const queue = [[startX, startY, 0]];
    const dirs = [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [1, -1], [-1, 1], [1, 1]];

    while (queue.length) {
      queue.sort((a, b) => a[2] - b[2]);
      const [cx, cy, cd] = queue.shift();
      const ck = cellKey(cx, cy);
      if (cd > (dist.get(ck) ?? Infinity)) continue;
      for (const [dx, dy] of dirs) {
        const nx = cx + dx, ny = cy + dy;
        if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
        const nk = cellKey(nx, ny);
        if (obstacles.has(nk) || occupied.has(nk)) continue;
        const stepCost = difficult.has(nk) ? 10 : 5;
        const nd = cd + stepCost;
        if (nd <= maxFt && nd < (dist.get(nk) ?? Infinity)) {
          dist.set(nk, nd);
          prev.set(nk, [cx, cy]);
          queue.push([nx, ny, nd]);
        }
      }
    }
    const getPath = (tx, ty) => {
      const tk = cellKey(tx, ty);
      if (!dist.has(tk)) return null;
      const pts = [[tx, ty]];
      let cur = tk;
      while (prev.has(cur)) {
        const [px, py] = prev.get(cur);
        pts.push([px, py]);
        cur = cellKey(px, py);
      }
      pts.reverse();
      return { pts, cost: dist.get(tk) };
    };
    return { dist, getPath };
  }

  function triggerRollModal(rolls) {
    if (!Array.isArray(rolls) || !rolls.length || !window.soloD20 || !window.soloD20.openModal) return;
    const r = rolls[0];
    if (!r || r.d20 == null) return;
    const dmgNote = r.damage != null ? ` · урон ${r.damage}` : '';
    const acNote = r.target_ac != null ? ` (против КД ${r.target_ac})` : '';
    const verdict = r.crit ? 'Критический удар!' : (r.fumble ? 'Критический промах!' : (r.hit === true ? 'Попадание!' : (r.hit === false ? 'Промах' : '')));
    window.soloD20.openModal({
      title: r.label || 'Бросок в бою',
      die: Number(r.d20),
      modifier: Number(r.modifier || 0),
      total: Number(r.total ?? r.d20),
      dc: r.target_ac != null ? Number(r.target_ac) : null,
      success: r.hit,
      crit: Boolean(r.crit),
      detail: `${verdict}${acNote}${dmgNote}`.trim(),
    });
  }

  function showDamages(damages) {
    if (!Array.isArray(damages) || !damages.length) return;
    pendingDamages = damages.slice(0, 6);
    setTimeout(() => { pendingDamages = []; }, 2600);
  }

  function renderInitiativeStrip(initHost, battle, heroObj, names, onSelectTarget) {
    initHost.replaceChildren();
    const bar = el('div', 'vtt-init-bar');
    const roundBox = el('div', 'vtt-round-medallion');
    roundBox.innerHTML = `<span class="vtt-round-kicker">Раунд</span><strong>${Number(battle.round || 1)}</strong>`;
    bar.append(roundBox);

    const strip = el('div', 'vtt-init-strip');
    const sorted = [...(battle.actors || [])].sort((a, b) => Number(b.initiative || 0) - Number(a.initiative || 0));

    for (const actor of sorted) {
      const isHero = actor.team === 'hero';
      const isTurn = battle.current_actor === actor.id;
      const isSelected = !isHero && selectedTargetId === actor.id;
      const tier = hpTier(actor.hp, actor.max_hp);
      const dispName = names[actor.id] || actor.name || (isHero ? 'Герой' : 'Противник');

      const card = el('button', 'vtt-init-card' + (isHero ? ' is-hero' : ' is-enemy') + (isTurn ? ' is-turn' : '') + (isSelected ? ' is-selected' : '') + ' ' + tier.cls);
      card.type = 'button';

      const tok = el('div', 'vtt-init-token');
      if (isHero && window.soloPortraitMeta) {
        tok.innerHTML = `<img src="${esc(window.soloPortraitMeta.resolveUrl(heroObj || {}))}" alt="" /><span class="vtt-init-badge tabular-nums">${actor.initiative ?? '—'}</span>`;
      } else {
        const resTok = resolveEnemyToken(actor);
        if (resTok.kind === 'img') {
          tok.innerHTML = `<img src="${esc(resTok.url)}" alt="" /><span class="vtt-init-badge tabular-nums">${actor.initiative ?? '—'}</span>`;
        } else {
          tok.innerHTML = `<img class="vtt-medallion-svg" src="${esc(resTok.iconUrl)}" alt="" /><span class="vtt-init-badge tabular-nums">${actor.initiative ?? '—'}</span>`;
        }
      }

      const info = el('div', 'vtt-init-info');
      const top = el('div', 'vtt-init-top');
      top.append(el('strong', 'vtt-init-name', dispName));
      if (isTurn) top.append(el('span', 'vtt-turn-tag', 'ХОД'));

      const prog = document.createElement('progress');
      prog.className = 'vtt-hp-meter ' + (isHero ? 'is-hero' : 'is-enemy');
      prog.max = Math.max(1, Number(actor.max_hp ?? 1));
      prog.value = Math.max(0, Number(actor.hp ?? 0));

      const sub = el('div', 'vtt-init-sub tabular-nums');
      sub.append(el('span', 'vtt-hp-text', `${actor.hp ?? '—'}/${actor.max_hp ?? '—'}`));
      if (actor.ac != null) sub.append(el('span', 'vtt-ac-tag', `КД ${actor.ac}`));

      info.append(top, prog, sub);
      const conds = (actor.conditions || []).map(formatCond).filter(Boolean);
      if (conds.length) {
        const cRow = el('div', 'vtt-cond-row');
        for (const c of conds.slice(0, 2)) cRow.append(el('span', 'vtt-cond-pill', c));
        info.append(cRow);
      }

      card.append(tok, info);
      if (!isHero) card.addEventListener('click', () => onSelectTarget(actor.id));
      strip.append(card);
    }

    bar.append(strip);
    initHost.append(bar);
  }

  function renderTacticalGrid(stageEl, snap, battle, heroObj, names, cmds, busy, onExec, onSelectTarget) {
    stageEl.replaceChildren();
    const grid = battle.grid || { width: 16, height: 12, obstacles: [], difficult: [], cover: {} };
    const W = Math.max(6, Math.min(20, Number(grid.width || 16)));
    const H = Math.max(5, Math.min(16, Number(grid.height || 12)));
    const svgW = W * CELL_PX;
    const svgH = H * CELL_PX;

    const obstacles = new Set((grid.obstacles || []).map(String));
    const difficult = new Set((grid.difficult || []).map(String));
    const coverMap = grid.cover || {};

    const res = resourceMap(snap);
    const moveBudget = Number(res.movement_remaining ?? 30);
    const isHeroTurn = battle.current_actor === 'hero';

    const attackCmdByTarget = new Map();
    const explicitMoveByCell = new Map();
    for (const cmd of cmds || []) {
      const p = cmd && cmd.parameters;
      if (!p) continue;
      if (p.kind === 'attack' && p.target) attackCmdByTarget.set(p.target, cmd);
      else if (p.kind === 'move' && p.position) explicitMoveByCell.set(cellKey(p.position.x, p.position.y), cmd);
    }

    const actors = battle.actors || [];
    const heroActor = actors.find((a) => a.team === 'hero');
    const targetActor = actors.find((a) => a.id === selectedTargetId);
    const dist = (heroActor && targetActor) ? distFt(heroActor.position, targetActor.position) : null;
    const heroPos = (heroActor && heroActor.position) || [0, 0, 0];

    const enemyOccupied = new Set(
      actors.filter((a) => a.team !== 'hero' && Number(a.hp ?? 1) > 0)
        .map((a) => cellKey((a.position || [0, 0])[0], (a.position || [0, 0])[1]))
    );

    // Compute full BFS paths up to moveBudget + 30ft (for green normal move + amber Dash preview!)
    const { dist: pathDist, getPath } = computePaths(
      Number(heroPos[0] || 0), Number(heroPos[1] || 0),
      W, H, obstacles, difficult, enemyOccupied, Math.max(30, moveBudget + 30)
    );

    // Center camera on hero on first render of this battle
    const battleKey = `${W}x${H}:${battle.id || 'b'}`;
    if (camInitializedFor !== battleKey) {
      camInitializedFor = battleKey;
      camZoom = W >= 14 ? 1.25 : 1.0;
      const hx = (Number(heroPos[0] || 0) + 0.5) * CELL_PX;
      const hy = (Number(heroPos[1] || 0) + 0.5) * CELL_PX;
      camPanX = hx - svgW / 2;
      camPanY = hy - svgH / 2;
    }

    const frame = el('div', 'vtt-board-frame');

    // Header: Title + Target Card + Zoom/Center Controls
    const head = el('div', 'vtt-board-head');
    const titleWrap = el('div', 'vtt-board-title-wrap');
    titleWrap.append(el('span', 'vtt-board-title', `Поле ${W}×${H}`));
    if (targetActor && Number(targetActor.hp ?? 1) > 0) {
      const inReach = attackCmdByTarget.has(targetActor.id);
      const tgtPill = el('span', 'vtt-head-target' + (inReach ? ' is-in-range' : ' is-far'));
      tgtPill.textContent = `🎯 ${names[targetActor.id] || targetActor.name} · ${dist ?? '?'} фт · ${inReach ? 'в досягаемости' : 'нужно подойти'}`;
      titleWrap.append(tgtPill);
    }

    const camBar = el('div', 'vtt-cam-bar');
    const makeCamBtn = (txt, tip, fn) => {
      const b = el('button', 'vtt-cam-btn', txt);
      b.type = 'button'; b.title = tip;
      b.addEventListener('click', fn);
      return b;
    };
    const updateViewBox = (svgNode) => {
      const vw = svgW / camZoom;
      const vh = svgH / camZoom;
      const maxX = Math.max(0, svgW - vw);
      const maxY = Math.max(0, svgH - vh);
      const vx = Math.max(0, Math.min(maxX, (svgW - vw) / 2 + camPanX));
      const vy = Math.max(0, Math.min(maxY, (svgH - vh) / 2 + camPanY));
      camPanX = vx - (svgW - vw) / 2;
      camPanY = vy - (svgH - vh) / 2;
      svgNode.setAttribute('viewBox', `${vx.toFixed(1)} ${vy.toFixed(1)} ${vw.toFixed(1)} ${vh.toFixed(1)}`);
    };

    const svg = svgEl('svg', {
      class: 'vtt-grid-svg',
      role: 'img',
      'aria-label': 'Тактическая карта боя',
    });
    updateViewBox(svg);

    camBar.append(
      makeCamBtn('−', 'Отдалить (−)', () => { camZoom = Math.max(0.9, +(camZoom - 0.2).toFixed(2)); updateViewBox(svg); }),
      makeCamBtn('100%', 'Весь экран', () => { camZoom = 1.0; camPanX = 0; camPanY = 0; updateViewBox(svg); }),
      makeCamBtn('+', 'Приблизить (+)', () => { camZoom = Math.min(2.2, +(camZoom + 0.2).toFixed(2)); updateViewBox(svg); }),
      makeCamBtn('🎯', 'Центрировать на герое', () => {
        camZoom = W >= 14 ? 1.35 : 1.05;
        camPanX = (Number(heroPos[0] || 0) + 0.5) * CELL_PX - svgW / 2;
        camPanY = (Number(heroPos[1] || 0) + 0.5) * CELL_PX - svgH / 2;
        updateViewBox(svg);
      })
    );

    // r338: Tactical combat map switcher (custom assets + built-in biomes)
    const mapSelect = el('select', 'vtt-map-select');
    mapSelect.setAttribute('aria-label', 'Фон тактической карты');
    mapSelect.title = 'Переключить тактическую карту боя';
    const currentBgUrl = battle.active_map
      || ((Array.isArray(battle.custom_maps) && battle.custom_maps.length && battle.custom_maps[0].url) ? battle.custom_maps[0].url : '')
      || resolveBattlemapUrl(snap);

    const optAuto = document.createElement('option');
    optAuto.value = '';
    optAuto.textContent = 'Карта: авто';
    if (!battle.active_map) optAuto.selected = true;
    mapSelect.append(optAuto);

    if (Array.isArray(battle.custom_maps) && battle.custom_maps.length) {
      const grpCustom = document.createElement('optgroup');
      grpCustom.label = 'Материалы кампании';
      for (const cm of battle.custom_maps) {
        if (!cm || !cm.url) continue;
        const o = document.createElement('option');
        o.value = cm.url;
        o.textContent = `🗺 ${(cm.title || 'Карта').slice(0, 26)}`;
        if (battle.active_map === cm.url) o.selected = true;
        grpCustom.append(o);
      }
      mapSelect.append(grpCustom);
    }
    const grpBiomes = document.createElement('optgroup');
    grpBiomes.label = 'Встроенные биомы';
    for (const bm of BIOME_OPTIONS) {
      const url = `/static/assets/combat/${bm.id}.jpg?v=${ASSET_VER}`;
      const o = document.createElement('option');
      o.value = url;
      o.textContent = bm.title;
      if (battle.active_map === url) o.selected = true;
      grpBiomes.append(o);
    }
    mapSelect.append(grpBiomes);
    mapSelect.addEventListener('change', () => {
      const chosen = mapSelect.value;
      battle.active_map = chosen;
      const nextUrl = chosen
        || ((Array.isArray(battle.custom_maps) && battle.custom_maps.length && battle.custom_maps[0].url) ? battle.custom_maps[0].url : resolveBattlemapUrl(snap));
      const bgImg = svg.querySelector('.vtt-map-bg');
      if (bgImg) bgImg.setAttribute('href', nextUrl);
      if (lastRenderCtx && typeof lastRenderCtx.onSelectMap === 'function') {
        lastRenderCtx.onSelectMap(chosen);
      }
    });
    camBar.prepend(mapSelect);

    head.append(titleWrap, camBar);
    frame.append(head);

    // Wheel zoom & right-drag / shift-drag pan on SVG
    svg.addEventListener('wheel', (ev) => {
      ev.preventDefault();
      const delta = ev.deltaY < 0 ? 0.15 : -0.15;
      camZoom = Math.max(0.9, Math.min(2.2, +(camZoom + delta).toFixed(2)));
      updateViewBox(svg);
    }, { passive: false });

    let panning = false, panStartX = 0, panStartY = 0, panOrigX = 0, panOrigY = 0;
    svg.addEventListener('contextmenu', (ev) => ev.preventDefault());
    svg.addEventListener('mousedown', (ev) => {
      if (ev.button === 2 || ev.button === 1 || (ev.button === 0 && ev.shiftKey)) {
        panning = true; panStartX = ev.clientX; panStartY = ev.clientY;
        panOrigX = camPanX; panOrigY = camPanY;
        svg.classList.add('is-panning');
      }
    });
    window.addEventListener('mousemove', (ev) => {
      if (!panning) return;
      const rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      const scale = (svgW / camZoom) / rect.width;
      camPanX = panOrigX - (ev.clientX - panStartX) * scale;
      camPanY = panOrigY - (ev.clientY - panStartY) * scale;
      updateViewBox(svg);
    });
    window.addEventListener('mouseup', () => {
      if (panning) { panning = false; svg.classList.remove('is-panning'); }
    });

    const defs = svgEl('defs');
    svg.append(defs);

    svg.append(svgEl('image', {
      href: battle.active_map || ((Array.isArray(battle.custom_maps) && battle.custom_maps.length && battle.custom_maps[0].url) ? battle.custom_maps[0].url : resolveBattlemapUrl(snap)),
      x: 0, y: 0, width: svgW, height: svgH,
      preserveAspectRatio: 'xMidYMid slice',
      class: 'vtt-map-bg',
    }));
    svg.append(svgEl('rect', { x: 0, y: 0, width: svgW, height: svgH, class: 'vtt-map-scrim' }));

    // Drag Ruler overlay layer (drawn above cells, below tokens)
    const rulerLayer = svgEl('g', { class: 'vtt-ruler-layer' });

    const drawRuler = (tx, ty) => {
      rulerLayer.replaceChildren();
      if (!isHeroTurn || busy) return;
      const tk = cellKey(tx, ty);
      if (tk === cellKey(heroPos[0], heroPos[1])) return;
      const info = getPath(tx, ty);
      if (!info) return;
      const isNormal = info.cost <= moveBudget;
      const ptsStr = info.pts.map(([px, py]) => `${px * CELL_PX + CELL_PX / 2},${py * CELL_PX + CELL_PX / 2}`).join(' ');
      rulerLayer.append(svgEl('polyline', {
        points: ptsStr,
        class: 'vtt-ruler-line ' + (isNormal ? 'is-normal' : 'is-dash'),
      }));
      const ex = tx * CELL_PX + CELL_PX / 2;
      const ey = ty * CELL_PX + CELL_PX / 2;
      rulerLayer.append(svgEl('circle', { cx: ex, cy: ey, r: 6, class: 'vtt-ruler-dot ' + (isNormal ? 'is-normal' : 'is-dash') }));
      const label = isNormal ? `${info.cost} фт` : `${info.cost} фт · Рывок`;
      const bw = isNormal ? 46 : 86;
      rulerLayer.append(svgEl('rect', { x: ex - bw / 2, y: ey - 26, width: bw, height: 18, rx: 9, class: 'vtt-ruler-pill ' + (isNormal ? 'is-normal' : 'is-dash') }));
      const txt = svgEl('text', { x: ex, y: ey - 13, class: 'vtt-ruler-text', 'text-anchor': 'middle' });
      txt.textContent = label;
      rulerLayer.append(txt);
    };

    // Precompute reachable set so we can draw ONE clean, natural perimeter outline instead of harsh per-cell squares
    const reachableSet = new Set();
    const heroK = cellKey(heroPos[0], heroPos[1]);
    if (isHeroTurn && !busy) {
      for (let y = 0; y < H; y++) {
        for (let x = 0; x < W; x++) {
          const k = cellKey(x, y);
          if (k === heroK || obstacles.has(k) || enemyOccupied.has(k)) continue;
          const stepCost = pathDist.get(k);
          if ((stepCost != null && stepCost <= moveBudget) || explicitMoveByCell.has(k)) {
            reachableSet.add(k);
          }
        }
      }
    }

    // Draw subtle grid cells (natural map remains clearly visible)
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const k = cellKey(x, y);
        const isObs = obstacles.has(k);
        const isDiff = difficult.has(k);
        const hasCov = Boolean(coverMap[k]);
        const isHeroCell = k === heroK;
        const canMove = reachableSet.has(k);

        let cls = 'vtt-cell';
        if (isObs) cls += ' is-obstacle';
        else if (isDiff) cls += ' is-difficult';
        if (hasCov) cls += ' is-cover';
        if (canMove) cls += ' is-reachable';

        const rect = svgEl('rect', {
          x: x * CELL_PX, y: y * CELL_PX,
          width: CELL_PX, height: CELL_PX, class: cls,
        });
        if (canMove) {
          rect.addEventListener('mouseenter', () => drawRuler(x, y));
          rect.addEventListener('mouseleave', () => rulerLayer.replaceChildren());
          rect.addEventListener('click', () => {
            const cmd = explicitMoveByCell.get(k) || {
              kind: 'engine',
              label: `Перейти: ${x + 1}, ${y + 1}`,
              parameters: { kind: 'move', position: { x, y, z: 0 } },
            };
            onExec(cmd);
          });
        } else if (!isObs && !isHeroCell && pathDist.has(k)) {
          rect.addEventListener('mouseenter', () => drawRuler(x, y));
          rect.addEventListener('mouseleave', () => rulerLayer.replaceChildren());
        }
        svg.append(rect);

        if (isObs) {
          const cx = x * CELL_PX + CELL_PX / 2;
          const cy = y * CELL_PX + CELL_PX / 2;
          svg.append(svgEl('path', {
            d: `M${cx - 8} ${cy - 8} L${cx + 8} ${cy + 8} M${cx + 8} ${cy - 8} L${cx - 8} ${cy + 8}`,
            class: 'vtt-obs-mark',
          }));
        } else if (hasCov) {
          svg.append(svgEl('circle', {
            cx: x * CELL_PX + CELL_PX - 9, cy: y * CELL_PX + 9, r: 4,
            class: 'vtt-cover-dot',
          }));
        }
      }
    }

    // Draw single soft perimeter outline around hero's reachable movement area
    if (reachableSet.size > 0) {
      const inZone = (x, y) => {
        if (x < 0 || y < 0 || x >= W || y >= H) return false;
        const k = cellKey(x, y);
        return reachableSet.has(k) || k === heroK;
      };
      const segs = [];
      for (const k of reachableSet) {
        const [x, y] = k.split(',').map(Number);
        const x0 = x * CELL_PX, y0 = y * CELL_PX, x1 = x0 + CELL_PX, y1 = y0 + CELL_PX;
        if (!inZone(x, y - 1)) segs.push(`M${x0} ${y0} H${x1}`);
        if (!inZone(x + 1, y)) segs.push(`M${x1} ${y0} V${y1}`);
        if (!inZone(x, y + 1)) segs.push(`M${x0} ${y1} H${x1}`);
        if (!inZone(x - 1, y)) segs.push(`M${x0} ${y0} V${y1}`);
      }
      if (segs.length) {
        svg.append(svgEl('path', { d: segs.join(' '), class: 'vtt-move-boundary' }));
      }
    }

    // Range Ring overlay when hovering an action button (Stage 2!)
    const rangeLayer = svgEl('g', { class: 'vtt-range-layer' });
    if (hoverRangeFt != null && heroActor) {
      const hcx = (Number(heroPos[0] || 0) + 0.5) * CELL_PX;
      const hcy = (Number(heroPos[1] || 0) + 0.5) * CELL_PX;
      const radPx = ((hoverRangeFt / 5) + 0.5) * CELL_PX;
      rangeLayer.append(svgEl('circle', { cx: hcx, cy: hcy, r: radPx, class: 'vtt-range-ring' }));
    }
    // Project 3 (r361): draw interactive props & active spell zones on the 16x12 grid
    const propsLayer = svgEl('g', { class: 'vtt-props-layer' });
    const tacData = window.soloLastTactics || null;
    if (tacData) {
      for (const z of (tacData.spell_zones || [])) {
        const zcx = (Number(z.x || 0) + 0.5) * CELL_PX;
        const zcy = (Number(z.y || 0) + 0.5) * CELL_PX;
        const zRad = Math.max(0.7, (Number(z.radius_ft || 10) / 5)) * CELL_PX;
        propsLayer.append(svgEl('circle', {
          cx: zcx, cy: zcy, r: zRad,
          class: 'vtt-spell-zone is-' + String(z.color || 'web'),
        }));
      }
      const GLYPH = { pillar: '▪', barrel: '🛢', fire: '🔥', chest: '🧰', trap: '⚠', door: '🚪', difficult: '≈' };
      for (const pr of (tacData.props || [])) {
        if (pr.active === false) continue;
        const px = Number(pr.x || 0) * CELL_PX;
        const py = Number(pr.y || 0) * CELL_PX;
        propsLayer.append(svgEl('rect', {
          x: px + 4, y: py + 4, width: CELL_PX - 8, height: CELL_PX - 8, rx: 6,
          class: 'vtt-prop-box is-' + String(pr.kind || 'prop') + (pr.closed === false ? ' is-open' : ''),
        }));
        const lbl = svgEl('text', {
          x: px + CELL_PX / 2, y: py + CELL_PX / 2 + 5,
          'text-anchor': 'middle', class: 'vtt-prop-glyph',
        });
        lbl.textContent = GLYPH[pr.kind] || '•';
        const ttl = svgEl('title', {});
        ttl.textContent = String(pr.label || pr.kind || '');
        lbl.append(ttl);
        propsLayer.append(lbl);
      }
    }
    svg.append(propsLayer);
    svg.append(rangeLayer);
    svg.append(rulerLayer);

    // Group actors by cell to cleanly offset stacked tokens
    const cellGroups = new Map();
    for (const a of actors) {
      const pos = a.position || [0, 0, 0];
      const k = cellKey(pos[0] || 0, pos[1] || 0);
      if (!cellGroups.has(k)) cellGroups.set(k, []);
      cellGroups.get(k).push(a);
    }

    const tokenCenter = (actor) => {
      const pos = actor.position || [0, 0, 0];
      const ax = Math.max(0, Math.min(W - 1, Number(pos[0] || 0)));
      const ay = Math.max(0, Math.min(H - 1, Number(pos[1] || 0)));
      let cx = ax * CELL_PX + CELL_PX / 2;
      let cy = ay * CELL_PX + CELL_PX / 2;
      const grp = cellGroups.get(cellKey(pos[0] || 0, pos[1] || 0)) || [];
      if (grp.length > 1) {
        const idx = grp.indexOf(actor);
        const offsets = [[-11, -9], [11, 9], [11, -9], [-11, 9]];
        const [ox, oy] = offsets[idx % offsets.length];
        cx += ox; cy += oy;
      }
      return { cx, cy, stacked: grp.length > 1 };
    };

    // Sightline & distance pill between hero and selected target
    if (heroActor && targetActor && Number(targetActor.hp ?? 1) > 0) {
      const hc = tokenCenter(heroActor);
      const tc = tokenCenter(targetActor);
      svg.append(svgEl('line', { x1: hc.cx, y1: hc.cy, x2: tc.cx, y2: tc.cy, class: 'vtt-sightline' }));
      const mx = (hc.cx + tc.cx) / 2;
      const my = (hc.cy + tc.cy) / 2;
      svg.append(svgEl('rect', { x: mx - 22, y: my - 10, width: 44, height: 18, rx: 9, class: 'vtt-dist-pill' }));
      const dt = svgEl('text', { x: mx, y: my + 3, class: 'vtt-dist-text', 'text-anchor': 'middle' });
      dt.textContent = `${dist ?? 5} фт`;
      svg.append(dt);
    }

    // Draw circular portrait tokens + Foundry 4-Corner Target Reticle!
    actors.forEach((actor, idx) => {
      const { cx, cy, stacked } = tokenCenter(actor);
      const R = stacked ? 16 : 21;
      const isHero = actor.team === 'hero';
      const isTurn = battle.current_actor === actor.id;
      const isSel = !isHero && selectedTargetId === actor.id;
      const isDead = Number(actor.hp ?? 1) <= 0;
      const aDist = (!isHero && heroActor) ? distFt(heroActor.position, actor.position) : 0;
      const outOfHoverRange = Boolean(hoverRangeFt != null && !isHero && aDist > hoverRangeFt);
      const dispName = names[actor.id] || actor.name || 'Участник';

      const clipId = `vtt-clip-${idx}-${String(actor.id).replace(/[^a-zA-Z0-9]/g, '')}`;
      const cp = svgEl('clipPath', { id: clipId });
      cp.append(svgEl('circle', { cx, cy, r: R - 2 }));
      defs.append(cp);

      const g = svgEl('g', {
        class: 'vtt-token' + (isHero ? ' is-hero' : ' is-enemy') + (isTurn ? ' is-turn' : '') + (isSel ? ' is-selected' : '') + (isDead ? ' is-dead' : '') + (outOfHoverRange ? ' is-out-range' : ''),
      });

      if (isTurn) g.append(svgEl('circle', { cx, cy, r: R + 4, class: 'vtt-token-halo' }));
      g.append(svgEl('circle', { cx, cy, r: R, class: 'vtt-token-ring' }));

      if (isHero && window.soloPortraitMeta) {
        g.append(svgEl('image', {
          href: window.soloPortraitMeta.resolveUrl(heroObj || {}),
          x: cx - R + 2, y: cy - R + 2, width: (R - 2) * 2, height: (R - 2) * 2,
          preserveAspectRatio: 'xMidYMid slice', 'clip-path': `url(#${clipId})`,
        }));
      } else {
        const resTok = resolveEnemyToken(actor);
        if (resTok.kind === 'img') {
          g.append(svgEl('image', {
            href: resTok.url,
            x: cx - R + 2, y: cy - R + 2, width: (R - 2) * 2, height: (R - 2) * 2,
            preserveAspectRatio: 'xMidYMid slice', 'clip-path': `url(#${clipId})`,
          }));
        } else {
          g.append(svgEl('image', {
            href: resTok.iconUrl,
            x: cx - 10, y: cy - 10, width: 20, height: 20,
            class: 'vtt-svg-token-icon',
          }));
        }
      }
      g.append(svgEl('circle', { cx, cy, r: R - 1, class: 'vtt-token-rim' }));

      // Foundry VTT 4-Corner Animated Target Reticle on selected enemy!
      if (isSel && !isDead) {
        const b = R + 5;
        const arm = 8;
        const d =
          `M ${cx - b} ${cy - b + arm} L ${cx - b} ${cy - b} L ${cx - b + arm} ${cy - b} ` +
          `M ${cx + b - arm} ${cy - b} L ${cx + b} ${cy - b} L ${cx + b} ${cy - b + arm} ` +
          `M ${cx + b} ${cy + b - arm} L ${cx + b} ${cy + b} L ${cx + b - arm} ${cy + b} ` +
          `M ${cx - b + arm} ${cy + b} L ${cx - b} ${cy + b} L ${cx - b} ${cy + b - arm}`;
        g.append(svgEl('path', { d, class: 'vtt-target-reticle' }));
      }

      const romanMatch = dispName.match(/\b(I|II|III|IV|V|VI)$/);
      if (romanMatch) {
        g.append(svgEl('circle', { cx: cx + R - 4, cy: cy - R + 5, r: 8, class: 'vtt-num-badge' }));
        const nt = svgEl('text', { x: cx + R - 4, y: cy - R + 8, class: 'vtt-num-text', 'text-anchor': 'middle' });
        nt.textContent = romanMatch[1];
        g.append(nt);
      }

      const pct = hpTier(actor.hp, actor.max_hp).pct;
      const bw = R * 2 - 4;
      g.append(svgEl('rect', { x: cx - bw / 2, y: cy + R - 2, width: bw, height: 5, rx: 2.5, class: 'vtt-hp-bg' }));
      if (pct > 0) {
        g.append(svgEl('rect', { x: cx - bw / 2 + 1, y: cy + R - 1, width: Math.max(4, Math.round(((bw - 2) * pct) / 100)), height: 3, rx: 1.5, class: 'vtt-hp-fill' }));
      }

      const tip = svgEl('title');
      tip.textContent = `${dispName} · HP ${actor.hp ?? '?'}/${actor.max_hp ?? '?'}${aDist ? ` · ${aDist} фт` : ''}`;
      g.append(tip);

      if (!isHero && !isDead) {
        g.addEventListener('click', () => {
          if (selectedTargetId === actor.id && attackCmdByTarget.has(actor.id) && !busy) {
            onExec(attackCmdByTarget.get(actor.id));
          } else {
            onSelectTarget(actor.id);
          }
        });
      }
      svg.append(g);

      // Floating damage/miss popup over this token (Stage 4!)
      const dmgHit = pendingDamages.find((dm) => dm.target === actor.id);
      if (dmgHit) {
        const popText = dmgHit.miss ? 'ПРОМАХ' : `−${dmgHit.amount}`;
        const pop = svgEl('text', {
          x: cx, y: cy - R - 8,
          class: 'vtt-float-dmg ' + (dmgHit.miss ? 'is-miss' : 'is-hit'),
          'text-anchor': 'middle',
        });
        pop.textContent = popText;
        svg.append(pop);
      }
    });

    frame.append(svg);

    const legend = el('div', 'vtt-board-legend');
    legend.innerHTML =
      '<span><i class="vtt-dot is-move"></i> Клик — шаг</span>' +
      '<span><i class="vtt-dot is-enemy"></i> Клик — цель · 2-й — удар</span>' +
      '<span>Колесо — зум · ПКМ — сдвиг</span>' +
      '<span>Клавиши: <b>1–6</b> · <b>Tab</b> цель · <b>Space</b> ход</span>';
    frame.append(legend);
    stageEl.append(frame);
  }

  /* ── Stage 3: Argon Combat HUD / BG3 Action Economy Dock ───────────────── */
  function renderArgonHud(barEl, snap, battle, heroObj, names, cmds, busy, onExec, onCycleTarget, onHoverRange) {
    barEl.replaceChildren();
    const res = resourceMap(snap);
    const actAvail = Number(res.action_available ?? 1) > 0;
    const bonusAvail = Number(res.bonus_action_available ?? 1) > 0;
    const reactAvail = Number(res.reaction_available ?? 1) > 0;
    const moveLeft = res.movement_remaining != null ? Number(res.movement_remaining) : null;
    const wep = weaponInfo(battle, heroObj);

    // Compact Resource Gem Strip
    const econ = el('div', 'bg3-econ-strip');
    econ.append(
      el('span', 'bg3-gem is-action' + (actAvail ? ' is-ready' : ' is-spent'), '● Действие'),
      el('span', 'bg3-gem is-bonus' + (bonusAvail ? ' is-ready' : ' is-spent'), '▲ Бонусное'),
      el('span', 'bg3-gem is-react' + (reactAvail ? ' is-ready' : ' is-spent'), '◆ Реакция'),
    );
    if (moveLeft != null) {
      econ.append(el('span', 'bg3-gem is-move tabular-nums' + (moveLeft > 0 ? ' is-ready' : ' is-spent'), `👣 ${moveLeft} фт`));
    }
    const enemies = (battle.actors || []).filter((a) => a.team !== 'hero' && Number(a.hp ?? 1) > 0);
    const activeTarget = enemies.find((e) => e.id === selectedTargetId) || enemies[0];
    if (activeTarget) {
      const tgtBtn = el('button', 'bg3-target-pill', `🎯 ${names[activeTarget.id] || activeTarget.name}`);
      tgtBtn.type = 'button';
      tgtBtn.title = 'Переключить цель (Tab)';
      tgtBtn.addEventListener('click', onCycleTarget);
      econ.append(tgtBtn);
    }
    barEl.append(econ);

    // Partition commands by Argon Action Economy
    const attacksByTarget = new Map();
    const actionSpells = [];
    const bonusCmds = [];
    const actionTactics = [];
    const otherTactics = [];
    let endTurnCmd = null;
    let endCombatCmd = null;

    const seenKeys = new Set();
    for (const cmd of cmds || []) {
      const p = (cmd && cmd.parameters) || {};
      const k = p.kind;
      if (k === 'move') continue;
      if (k === 'attack') {
        if (p.target && !attacksByTarget.has(p.target)) attacksByTarget.set(p.target, cmd);
        continue;
      }
      const dedupKey = k === 'native_action' ? `native:${p.operation}:${p.feature_id || ''}` : `${k}:${cmd.label}`;
      if (seenKeys.has(dedupKey)) continue;
      seenKeys.add(dedupKey);

      if (k === 'cast_spell' || k === 'drop_concentration') actionSpells.push(cmd);
      else if (k === 'use_feature' || (k === 'native_action' && p.operation === 'use_feature')) bonusCmds.push(cmd);
      else if (k === 'end_turn') endTurnCmd = cmd;
      else if (k === 'end_combat') endCombatCmd = cmd;
      else if (k === 'dash' || (k === 'native_action' && ['dodge', 'disengage', 'help'].includes(p.operation))) actionTactics.push(cmd);
      else otherTactics.push(cmd);
    }

    const dock = el('div', 'argon-dock');
    let hotkeyNum = 1;
    const hotkeyMap = new Map();

    const makeSlot = ({ shortLabel, tooltip, cls, icon, cmd, rangeFt, disabled }) => {
      const hk = hotkeyNum <= 6 ? String(hotkeyNum++) : null;
      const b = el('button', 'bg3-slot ' + cls);
      b.type = 'button';
      b.disabled = Boolean(busy || disabled || !cmd);
      b.title = (tooltip || shortLabel) + (hk ? ` [${hk}]` : '');
      if (hk) b.append(el('span', 'bg3-hotkey', hk));
      const ic = el('span', 'bg3-slot-icon');
      if (icon) {
        const img = document.createElement('img');
        img.src = `/static/assets/icons/${icon}.svg?v=r312`;
        img.alt = '';
        ic.append(img);
      }
      b.append(ic, el('span', 'bg3-slot-label', shortLabel));
      if (cmd && !disabled) {
        b.addEventListener('click', () => onExec(cmd));
        if (hk) hotkeyMap.set(hk, cmd);
      }
      if (rangeFt != null) {
        b.addEventListener('mouseenter', () => onHoverRange(rangeFt));
        b.addEventListener('mouseleave', () => onHoverRange(null));
      }
      return b;
    };

    // Section 1: 🟢 ОСНОВНОЕ ДЕЙСТВИЕ
    const secAction = el('div', 'argon-section is-action' + (!actAvail ? ' is-spent' : ''));
    secAction.append(el('span', 'argon-sec-label', 'Действие'));
    const actRow = el('div', 'argon-sec-row');
    const primaryAttackCmd = (selectedTargetId && attacksByTarget.get(selectedTargetId))
      || (attacksByTarget.size ? attacksByTarget.values().next().value : null);
    if (primaryAttackCmd || actAvail) {
      const tid = primaryAttackCmd && primaryAttackCmd.parameters && primaryAttackCmd.parameters.target;
      const tName = (tid && names[tid]) || (activeTarget && names[activeTarget.id]) || 'цель';
      actRow.append(makeSlot({
        shortLabel: wep.name.split(' ')[0],
        tooltip: primaryAttackCmd ? `${wep.name} → ${tName} (${wep.range} фт)` : `${wep.name}: цель вне досягаемости (${wep.range} фт)`,
        cls: 'is-attack',
        icon: wep.icon,
        cmd: primaryAttackCmd,
        rangeFt: wep.range,
        disabled: !primaryAttackCmd,
      }));
    }
    const ownedWeapons = Array.isArray(battle.hero_weapons) ? battle.hero_weapons : [];
    const altRangedId = ownedWeapons.find((id) => RANGED_WEAPON_IDS.has(String(id).toLowerCase()) && String(id).toLowerCase() !== String(battle.hero_weapon || '').toLowerCase());
    if (altRangedId && activeTarget && actAvail) {
      const rInfo = WEAPON_RU[String(altRangedId).toLowerCase()] || { name: 'Выстрел', range: 80, icon: 'ranged' };
      const tName = names[activeTarget.id] || activeTarget.name || 'цель';
      const rangedCmd = {
        kind: 'engine',
        label: `${rInfo.name}: ${tName}`,
        parameters: { kind: 'native_action', operation: 'attack', target_id: activeTarget.id, weapon_id: altRangedId },
      };
      actRow.append(makeSlot({
        shortLabel: 'Выстрел',
        tooltip: `${rInfo.name} → ${tName} (${rInfo.range} фт)`,
        cls: 'is-attack',
        icon: rInfo.icon || 'ranged',
        cmd: rangedCmd,
        rangeFt: rInfo.range,
        disabled: !actAvail,
      }));
    }
    for (const cmd of actionSpells) {
      const lbl = (cmd.label || 'Магия').split(':')[0].trim();
      actRow.append(makeSlot({ shortLabel: lbl.slice(0, 10), tooltip: cmd.label || 'Заклинание', cls: 'is-spell', icon: 'staff', cmd, rangeFt: 60 }));
    }
    for (const cmd of actionTactics) {
      const p = cmd.parameters || {};
      const op = p.operation || p.kind || '';
      const icon = op === 'dash' ? 'boots' : (op === 'dodge' ? 'shield' : 'cloak');
      const short = op === 'dash' ? 'Рывок' : (op === 'dodge' ? 'Уклонение' : (op === 'disengage' ? 'Отход' : (cmd.label || 'Тактика').slice(0, 10)));
      actRow.append(makeSlot({ shortLabel: short, tooltip: cmd.label || short, cls: 'is-tactic', icon, cmd }));
    }
    secAction.append(actRow);
    dock.append(secAction);

    // Section 1.5: ✨ МАГИЯ (заговоры и боевые заклинания кастера, r337)
    const sc = battle.hero_spellcasting || null;
    if (sc && sc.is_caster && Array.isArray(sc.spells) && sc.spells.length) {
      const secSpell = el('div', 'argon-section is-spells');
      const spHead = el('span', 'argon-sec-label');
      spHead.append('Магия');
      const slotEntries = Object.entries(sc.slots || {}).sort((a, b) => Number(a[0]) - Number(b[0]));
      if (slotEntries.length) {
        const pips = el('span', 'argon-slot-pips');
        pips.textContent = slotEntries.map(([lvl, st]) => {
          const cur = Math.max(0, Number(st.current || 0));
          const mx = Math.max(cur, Number(st.max || 0));
          return `${lvl}у:${'●'.repeat(cur)}${'○'.repeat(Math.max(0, mx - cur))}`;
        }).join(' ');
        spHead.append(' ', pips);
      }
      secSpell.append(spHead);
      const spRow = el('div', 'argon-sec-row');
      for (const sp of sc.spells.slice(0, 7)) {
        const isSelf = sp.target_type === 'self';
        const tgtId = isSelf ? 'hero' : (activeTarget ? activeTarget.id : null);
        const tgtLabel = isSelf ? 'на себя' : (activeTarget ? (names[activeTarget.id] || activeTarget.name || 'цель') : 'ближайший враг');
        const lvlNote = sp.level > 0 ? `${sp.level} ур.` : 'Заговор';
        const metaParts = [lvlNote, sp.dice, sp.damage_type, sp.range_ft ? `${sp.range_ft} фт` : ''].filter(Boolean).join(' · ');
        const spCmd = {
          kind: 'combat_spell',
          label: sp.name,
          parameters: { spell_id: sp.id, target: tgtId },
        };
        const shortName = sp.name.length > 11 ? sp.name.slice(0, 10) + '…' : sp.name;
        const slotBtn = makeSlot({
          shortLabel: shortName,
          tooltip: `${sp.name}${sp.name_en ? ' [' + sp.name_en + ']' : ''} → ${tgtLabel} (${metaParts})${sp.description ? '\n' + String(sp.description).slice(0, 260) : ''}`,
          cls: 'is-spell' + (sp.level > 0 ? ' is-leveled-spell' : ''),
          icon: sp.mode === 'heal' ? 'potion' : (sp.mode === 'buff_ac' ? 'shield' : 'staff'),
          cmd: spCmd,
          rangeFt: (!isSelf && sp.range_ft > 0) ? sp.range_ft : null,
          disabled: !isHeroTurn || !sp.available || (!isSelf && !aliveEnemies.length),
        });
        if (sp.level > 0) {
          slotBtn.append(el('span', 'bg3-spell-lvl', String(sp.level)));
        }
        spRow.append(slotBtn);
      }
      secSpell.append(spRow);
      dock.append(secSpell);
    }

    // Section 2: 🟠 БОНУСНОЕ ДЕЙСТВИЕ (умения + зелья лечения из инвентаря)
    const potCount = Number(battle.hero_potions || 0);
    if (bonusCmds.length || potCount > 0) {
      const secBonus = el('div', 'argon-section is-bonus' + (!bonusAvail ? ' is-spent' : ''));
      secBonus.append(el('span', 'argon-sec-label', 'Бонусное'));
      const bRow = el('div', 'argon-sec-row');
      for (const cmd of bonusCmds) {
        const short = /второе дыхание/i.test(cmd.label || '') ? 'Дыхание' : (cmd.label || 'Умение').slice(0, 10);
        bRow.append(makeSlot({ shortLabel: short, tooltip: `${cmd.label || 'Умение'} (бонусное)`, cls: 'is-feature', icon: 'potion', cmd }));
      }
      if (potCount > 0) {
        const potCmd = { kind: 'combat_potion', label: 'Зелье лечения', parameters: {} };
        bRow.append(makeSlot({
          shortLabel: `Зелье ×${potCount}`,
          tooltip: `Выпить зелье лечения (2d4 + 2 HP · осталось ${potCount})`,
          cls: 'is-feature',
          icon: 'potion',
          cmd: potCmd,
          disabled: !isHeroTurn,
        }));
      }
      secBonus.append(bRow);
      dock.append(secBonus);
    }

    // Section 3: 🔵 ПРОЧЕЕ + КОНЕЦ ХОДА
    const secEnd = el('div', 'argon-section is-end');
    secEnd.append(el('span', 'argon-sec-label', 'Ход'));
    const eRow = el('div', 'argon-sec-row');
    for (const cmd of otherTactics) {
      const short = (cmd.label || 'Действие').slice(0, 10);
      eRow.append(makeSlot({ shortLabel: short, tooltip: cmd.label || short, cls: 'is-tactic', icon: 'hands', cmd }));
    }
    if (endTurnCmd) {
      const endBtn = el('button', 'bg3-end-turn-btn');
      endBtn.type = 'button';
      endBtn.disabled = busy;
      endBtn.title = 'Завершить ход [Space]';
      endBtn.innerHTML = '<strong>Конец хода</strong><small>Space</small>';
      endBtn.addEventListener('click', () => onExec(endTurnCmd));
      eRow.append(endBtn);
      hotkeyMap.set('Space', endTurnCmd);
    }
    if (endCombatCmd) {
      const finBtn = el('button', 'bg3-end-combat-btn', 'Выйти');
      finBtn.type = 'button';
      finBtn.disabled = busy;
      finBtn.title = 'Завершить бой';
      finBtn.addEventListener('click', () => onExec(endCombatCmd));
      eRow.append(finBtn);
    }
    secEnd.append(eRow);
    dock.append(secEnd);

    barEl.append(dock);
    return hotkeyMap;
  }

  let activeHotkeys = new Map();
  let activeCycleTarget = null;
  let activeInCombat = false;

  document.addEventListener('keydown', (ev) => {
    if (!activeInCombat) return;
    const tag = (ev.target && ev.target.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || (ev.target && ev.target.isContentEditable)) return;
    if (ev.key === 'Tab' && activeCycleTarget) {
      ev.preventDefault();
      activeCycleTarget();
    } else if (ev.code === 'Space' && activeHotkeys.has('Space') && lastRenderCtx) {
      ev.preventDefault();
      lastRenderCtx.onExec(activeHotkeys.get('Space'));
    } else if (activeHotkeys.has(ev.key) && lastRenderCtx) {
      ev.preventDefault();
      lastRenderCtx.onExec(activeHotkeys.get(ev.key));
    }
  });

  function render(ctx) {
    lastRenderCtx = ctx;
    const { layoutEl, initEl, rightTabsEl, combatPaneEl, sheetContentEl, mobileTabsEl, stageEl, barEl, screen, hero, busy, onExec } = ctx;
    const snap = screen && screen.snapshot;
    const battle = snap && snap.combat;
    const cmds = (screen && screen.commands) || [];
    const inCombat = Boolean(battle && battle.active);
    activeInCombat = inCombat;

    if (!inCombat) {
      if (layoutEl) layoutEl.classList.remove('is-combat', 'mobile-show-map');
      if (initEl) { initEl.hidden = true; initEl.replaceChildren(); }
      const peaceTabsHide = document.getElementById('peace-right-tabs');
    const journalHide = document.getElementById('scene-journal-content');
    if (peaceTabsHide) peaceTabsHide.hidden = true;
    if (journalHide) journalHide.hidden = true;
    if (rightTabsEl) { rightTabsEl.hidden = true; rightTabsEl.replaceChildren(); }
      if (mobileTabsEl) { mobileTabsEl.hidden = true; mobileTabsEl.replaceChildren(); }
      if (combatPaneEl) combatPaneEl.hidden = true;
      const peaceTabsEl = document.getElementById('peace-right-tabs');
      const journalEl = document.getElementById('scene-journal-content');
      if (peaceTabsEl) peaceTabsEl.hidden = false;
      const activePtab = peaceTabsEl && peaceTabsEl.querySelector('.peace-tab-btn.is-active');
      const isJournal = activePtab && activePtab.dataset.ptab === 'journal';
      if (sheetContentEl) sheetContentEl.hidden = Boolean(isJournal);
      if (journalEl) journalEl.hidden = !isJournal;
      if (stageEl) stageEl.replaceChildren();
      if (barEl) barEl.replaceChildren();
      selectedTargetId = null;
      hoverRangeFt = null;
      activeHotkeys = new Map();
      return;
    }

    const names = buildDisplayNames(battle.actors);
    pickDefaultTarget(battle.actors);

    const redraw = () => render(ctx);
    const onSelectTarget = (id) => { selectedTargetId = id; redraw(); };
    const onCycleTarget = () => {
      const enemies = (battle.actors || []).filter((a) => a.team !== 'hero' && Number(a.hp ?? 1) > 0);
      if (enemies.length < 2) return;
      const idx = enemies.findIndex((e) => e.id === selectedTargetId);
      selectedTargetId = enemies[(idx + 1) % enemies.length].id;
      redraw();
    };
    activeCycleTarget = onCycleTarget;

    const onHoverRange = (ft) => {
      if (hoverRangeFt === ft) return;
      hoverRangeFt = ft;
      if (stageEl && rightTab === 'map') {
        renderTacticalGrid(stageEl, snap, battle, hero, names, cmds, busy, onExec, onSelectTarget);
      }
    };

    if (layoutEl) {
      layoutEl.classList.add('is-combat');
      layoutEl.classList.remove('scene-sheet-hidden');
      layoutEl.classList.toggle('mobile-show-map', mobileTab === 'map');
    }

    if (initEl) {
      initEl.hidden = false;
      renderInitiativeStrip(initEl, battle, hero, names, onSelectTarget);
    }

    if (rightTabsEl) {
      rightTabsEl.hidden = false;
      rightTabsEl.replaceChildren();
      const bMap = el('button', 'vtt-rtab' + (rightTab === 'map' ? ' is-active' : ''), '🗺️ Карта боя');
      bMap.type = 'button';
      bMap.addEventListener('click', () => { rightTab = 'map'; redraw(); });
      const bSheet = el('button', 'vtt-rtab' + (rightTab === 'sheet' ? ' is-active' : ''), '📜 Лист героя');
      bSheet.type = 'button';
      bSheet.addEventListener('click', () => { rightTab = 'sheet'; redraw(); });
      rightTabsEl.append(bMap, bSheet);
    }

    if (mobileTabsEl) {
      mobileTabsEl.hidden = false;
      mobileTabsEl.replaceChildren();
      const mChat = el('button', 'vtt-rtab' + (mobileTab === 'chat' ? ' is-active' : ''), '💬 Диалог');
      mChat.type = 'button';
      mChat.addEventListener('click', () => { mobileTab = 'chat'; redraw(); });
      const mMap = el('button', 'vtt-rtab' + (mobileTab === 'map' ? ' is-active' : ''), '🗺️ Карта и бой');
      mMap.type = 'button';
      mMap.addEventListener('click', () => { mobileTab = 'map'; rightTab = 'map'; redraw(); });
      mobileTabsEl.append(mChat, mMap);
    }

    if (combatPaneEl) combatPaneEl.hidden = (rightTab !== 'map');
    if (sheetContentEl) sheetContentEl.hidden = (rightTab === 'map');

    if (rightTab === 'map') {
      if (stageEl) renderTacticalGrid(stageEl, snap, battle, hero, names, cmds, busy, onExec, onSelectTarget);
      if (barEl) activeHotkeys = renderArgonHud(barEl, snap, battle, hero, names, cmds, busy, onExec, onCycleTarget, onHoverRange);
    }
  }

  window.soloCombatUI = { render, triggerRollModal, showDamages, getSelectedTargetId: () => selectedTargetId };
})();
