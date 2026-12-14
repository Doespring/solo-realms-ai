/* r267 — 3D-SVG икосаэдр d20 (физика 5 отскоков), окно «Герой и журнал» с портретом
   и кнопка «↓ К последнему ходу». Все числа приходят из движка Nat20. */
(() => {
  'use strict';

  const NS = 'http://www.w3.org/2000/svg';
  const activeDice = new Set();
  let d20Sequence = 0;

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }

  function normalizeRoll(roll) {
    const dice = (roll.dice || []).filter((v) => typeof v === 'number' && Number.isFinite(v));
    const die = dice.length ? Math.round(dice[0]) : (Number.isFinite(Number(roll.total)) ? Math.max(1, Math.min(20, Math.round(Number(roll.total)))) : 10);
    const mod = Number.isFinite(Number(roll.modifier)) ? Math.round(Number(roll.modifier)) : 0;
    const total = Number.isFinite(Number(roll.total)) ? Math.round(Number(roll.total)) : die + mod;
    const dc = Number.isFinite(Number(roll.dc)) ? Math.round(Number(roll.dc)) : null;
    const success = roll.success === true ? true : roll.success === false ? false : null;
    const crit = success === true && dice.length === 1 && die === 20;
    return { label: roll.label || 'Бросок d20', die, dice, mod, total, dc, success, crit, raw: roll };
  }

  function d20OutcomeTitle(r) {
    if (r.crit) return 'Натуральная 20';
    if (r.success === true) return 'Успех';
    if (r.success === false) return r.die === 1 ? 'Натуральная 1' : 'Неудача';
    return 'Бросок выполнен';
  }

  function d20Detail(r) {
    if (r.crit) return 'Успех · критический результат d20';
    if (r.die === 1 && r.success === false) return 'Критический провал';
    if (r.dc !== null && r.success === true) return r.total === r.dc ? 'Сложность достигнута' : 'Запас до сложности: +' + (r.total - r.dc);
    if (r.dc !== null && r.success === false) return r.total < r.dc ? 'Не хватило: ' + (r.dc - r.total) : 'Проверка не пройдена';
    return 'Результат зафиксирован движком';
  }

  function buildCardNode(rawRoll, { showDetailsButton = true } = {}) {
    const r = normalizeRoll(rawRoll);
    const filterId = 'd20-shadow-' + (++d20Sequence);
    const outcome = r.crit ? 'critical' : r.success === true ? 'success' : r.success === false ? 'fail' : 'neutral';
    const sign = r.mod < 0 ? '−' : '+';
    const modAbs = Math.abs(r.mod);

    const card = document.createElement('aside');
    card.className = 'd20-card roll';
    card.dataset.d20 = '1';
    card.dataset.outcome = outcome;
    card.setAttribute('aria-label', `${r.label}: выпало ${r.die}, итог ${r.total}. ${d20OutcomeTitle(r)}`);

    card.innerHTML =
      `<div class="d20-header">` +
        `<div><p class="d20-kicker">Бросок d20 · движок</p><h3 class="d20-title">${escapeHtml(r.label)}</h3></div>` +
        (r.dc !== null ? `<div class="d20-difficulty">Сложность<b>${r.dc}</b></div>` : '') +
      `</div>` +
      `<div class="d20-stage">` +
        `<svg class="d20-scene" role="img" aria-label="d20: выпало ${r.die}">` +
          `<defs><filter id="${filterId}" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="2"/></filter></defs>` +
          `<ellipse class="cast-shadow" fill="var(--ink-950)" filter="url(#${filterId})"/>` +
          `<g class="dice-faces"></g>` +
        `</svg>` +
      `</div>` +
      `<div class="d20-verdict">` +
        `<div class="d20-calculation">` +
          `<span class="d20-terms">${r.die}${r.mod !== 0 ? ` <span>${sign} ${modAbs}</span>` : ''} <span>=</span></span>` +
          `<strong class="d20-total">${r.total}</strong>` +
        `</div>` +
        `<div class="d20-result">` +
          `<span class="d20-result-title">${escapeHtml(d20OutcomeTitle(r))}</span>` +
          `<span class="d20-margin">${escapeHtml(d20Detail(r))}</span>` +
        `</div>` +
      `</div>` +
      (showDetailsButton ? `<div class="d20-footer"><button type="button" class="d20-details-button">Крупный план d20</button></div>` : '');

    if (showDetailsButton) {
      const btn = card.querySelector('.d20-details-button');
      if (btn) btn.addEventListener('click', () => openModal(rawRoll));
    }
    return { card, normalized: r };
  }

  function mount(card, rawRoll, shouldAnimate = false) {
    const r = normalizeRoll(rawRoll);
    const svg = card.querySelector('svg');
    const group = card.querySelector('.dice-faces');
    if (!svg || !group) return null;

    const settings = { duration: 1.55, power: 1, value: r.die };
    let observer = null;
    let destroyed = false;

    const phi = (1 + Math.sqrt(5)) / 2;
    const sub = (a, b) => a.map((x, i) => x - b[i]);
    const dot = (a, b) => a.reduce((s, x, i) => s + x * b[i], 0);
    const cross = (a, b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
    const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };
    const vertices = [[-1,phi,0],[1,phi,0],[-1,-phi,0],[1,-phi,0],[0,-1,phi],[0,1,phi],[0,-1,-phi],[0,1,-phi],[phi,0,-1],[phi,0,1],[-phi,0,-1],[-phi,0,1]].map(norm);
    const faces = [[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]];
    const normal = (ids) => norm(cross(sub(vertices[ids[1]], vertices[ids[0]]), sub(vertices[ids[2]], vertices[ids[0]])));
    const faceNormals = faces.map(normal);
    const n = faceNormals[0];
    const xAxis = norm(sub(vertices[5], vertices[11]));
    const yAxis = cross(n, xAxis);
    const base = vertices.map((v) => [dot(v, xAxis), dot(v, yAxis), dot(v, n)]);

    group.replaceChildren();
    const nodes = faces.map(() => {
      const g = document.createElementNS(NS, 'g');
      const p = document.createElementNS(NS, 'polygon');
      const txt = document.createElementNS(NS, 'text');
      p.setAttribute('stroke', 'var(--die-edge)');
      p.setAttribute('stroke-width', '.55');
      p.setAttribute('stroke-linejoin', 'round');
      txt.setAttribute('fill', 'var(--die-glyph)');
      txt.setAttribute('text-anchor', 'middle');
      txt.setAttribute('dominant-baseline', 'central');
      txt.setAttribute('font-family', 'Book, EB Garamond, Georgia, serif');
      txt.setAttribute('font-size', '.43');
      txt.setAttribute('font-weight', '400');
      g.append(p, txt);
      group.append(g);
      return { g, p, txt };
    });

    let W = 560, H = 220, frame = 0, lastT = 1, start = 0;
    const impacts = [0.27, 0.53, 0.72, 0.85, 0.94];
    function rotate(v, ax, ay, az) {
      let [x, y, z] = v;
      [y, z] = [y * Math.cos(ax) - z * Math.sin(ax), y * Math.sin(ax) + z * Math.cos(ax)];
      [x, z] = [x * Math.cos(ay) + z * Math.sin(ay), -x * Math.sin(ay) + z * Math.cos(ay)];
      return [x * Math.cos(az) - y * Math.sin(az), x * Math.sin(az) + y * Math.cos(az), z];
    }
    const faceValues = (() => {
      const result = Array(20).fill(0), used = new Set();
      for (let i = 0; i < 20; i++) {
        if (result[i]) continue;
        const value = i === 0 ? settings.value : Array.from({ length: 20 }, (_, j) => j + 1).find((v) => !used.has(v) && !used.has(21 - v));
        const opposite = faceNormals.findIndex((m) => dot(m, faceNormals[i]) < -0.999);
        result[i] = value;
        if (opposite >= 0) result[opposite] = 21 - value;
        used.add(value); used.add(21 - value);
      }
      return result;
    })();

    function flight(t) {
      const stops = [0, ...impacts, 1], R = Math.min(48, W * 0.15);
      const xs = [R + 8, W * 0.38, W * 0.47, W * 0.495, W * 0.50, W * 0.50, W * 0.50];
      const heights = [40, 50, 22, 9, 3, 0];
      let i = stops.findIndex((v, j) => j < stops.length - 1 && t >= v && t <= stops[j + 1]);
      if (i < 0) i = stops.length - 2;
      const u = (t - stops[i]) / (stops[i + 1] - stops[i]);
      return { x: xs[i] + (xs[i + 1] - xs[i]) * u, h: ((i === 0 ? 30 * (1 - u) : 0) + heights[i] * 4 * u * (1 - u)) * settings.power, R };
    }

    function draw(t) {
      lastT = t;
      const { x, h, R } = flight(t), spin = (1 - t) ** 2;
      const settle = t > 0.84 ? Math.sin((t - 0.84) * 62) * 0.13 * (1 - t) / 0.16 : 0;
      const rotated = base.map((v) => rotate(v, -11 * spin + settle, 18 * spin, -9 * spin + settle));
      const local = rotated.map((v) => { const f = 5 / (5 - v[2]); return [v[0] * R * f, -v[1] * R * f, v[2]]; });
      const floor = H - 36, cy = floor - Math.max(...local.map((v) => v[1])) - h;
      const pts = local.map((v) => [x + v[0], cy + v[1], v[2]]);
      const ordered = faces.map((f, i) => ({ f, i, z: f.reduce((s, j) => s + rotated[j][2], 0) / 3 })).sort((a, b) => a.z - b.z);
      ordered.forEach(({ f, i }) => {
        const [a, b, c] = f.map((j) => pts[j]), [va, vb, vc] = f.map((j) => rotated[j]);
        const fn = norm(cross(sub(vb, va), sub(vc, va))), visible = dot(fn, [0, 0, 1]) > -0.06;
        const node = nodes[i];
        node.g.setAttribute('visibility', visible ? 'visible' : 'hidden');
        if (!visible) return;
        node.p.setAttribute('points', [a, b, c].map((p) => p.slice(0, 2).join(',')).join(' '));
        const lighting = Math.max(0, Math.min(1, (dot(fn, norm([-0.6, 0.8, 1.4])) + 1) / 2));
        node.p.setAttribute('fill', 'color-mix(in srgb, var(--die-light) ' + (35 + lighting * 48).toFixed(1) + '%, var(--die-dark))');
        const center = a.map((v, j) => (v + b[j] + c[j]) / 3), ux = sub(c, b), uy = sub(a, center);
        const uLen = Math.hypot(...sub(vertices[f[2]], vertices[f[1]])), unitHeight = Math.sqrt(3) * uLen / 3;
        node.txt.setAttribute('transform', 'matrix(' + [ux[0]/uLen, ux[1]/uLen, -uy[0]/unitHeight, -uy[1]/unitHeight, center[0], center[1]].join(' ') + ')');
        node.txt.textContent = String(faceValues[i]);
        const focal = i === 0 && t >= 0.94;
        node.txt.setAttribute('fill', focal ? 'var(--die-result)' : 'var(--die-glyph)');
        node.txt.setAttribute('font-size', focal ? '.53' : '.43');
        node.p.setAttribute('stroke-width', focal ? '.8' : '.55');
        node.txt.setAttribute('opacity', Math.max(0, (fn[2] - 0.05) * 1.5));
        group.append(node.g);
      });
      const shadow = card.querySelector('.cast-shadow');
      if (shadow) { shadow.setAttribute('cx', x + h * 0.08); shadow.setAttribute('cy', floor + 2); shadow.setAttribute('rx', R * 0.64 + h * 0.16); shadow.setAttribute('ry', 5 + h * 0.025); shadow.setAttribute('opacity', 0.36 / (1 + h * 0.025)); }
      const blur = card.querySelector('feGaussianBlur');
      if (blur) blur.setAttribute('stdDeviation', 2 + h * 0.055);
    }

    function layout() {
      const rect = svg.getBoundingClientRect();
      W = Math.max(260, rect.width || 560); H = Math.max(180, rect.height || 220);
      svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
      draw(lastT);
    }
    function finish() {
      if (destroyed) return;
      card.classList.remove('d20-animating');
      card.removeAttribute('aria-busy');
      draw(1);
      svg.setAttribute('aria-label', 'd20: выпало ' + r.die);
    }
    const controller = {
      root: card,
      destroy() { cancelAnimationFrame(frame); if (observer) observer.disconnect(); finish(); destroyed = true; activeDice.delete(controller); }
    };
    activeDice.add(controller);
    function tick(now) {
      if (destroyed || !card.isConnected) { controller.destroy(); return; }
      const t = Math.min(1, Math.max(0, (now - start) / (settings.duration * 1000)));
      draw(t);
      if (t < 1) frame = requestAnimationFrame(tick); else finish();
    }
    layout();
    if (typeof ResizeObserver !== 'undefined') { observer = new ResizeObserver(() => { if (!destroyed) layout(); }); observer.observe(svg); }
    const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (shouldAnimate && document.body.classList.contains('effects') && !reduceMotion && !document.hidden) {
      card.classList.add('d20-animating'); card.setAttribute('aria-busy', 'true');
      start = performance.now(); draw(0);
      if (window.soloSound) { if (r.crit) window.soloSound.playCrit(); else if (r.die === 1 && r.success === false) window.soloSound.playFumble(); else window.soloSound.playRoll(); }
      frame = requestAnimationFrame(tick);
    } else finish();
    return controller;
  }

  function openModal(rawRoll) {
    let dialog = document.getElementById('solo-d20-modal');
    if (!dialog) {
      dialog = document.createElement('dialog');
      dialog.id = 'solo-d20-modal'; dialog.className = 'd20-modal';
      const body = document.createElement('div'); body.id = 'solo-d20-modal-body';
      const wrap = document.createElement('div'); wrap.className = 'd20-modal-close-wrap';
      const closeBtn = document.createElement('button'); closeBtn.type = 'button'; closeBtn.className = 'd20-details-button'; closeBtn.textContent = 'Закрыть';
      closeBtn.addEventListener('click', () => dialog.close());
      wrap.append(closeBtn); dialog.append(body, wrap);
      dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
      document.body.append(dialog);
    }
    const body = dialog.querySelector('#solo-d20-modal-body');
    body.replaceChildren();
    const { card } = buildCardNode(rawRoll, { showDetailsButton: false });
    body.append(card);
    if (!dialog.open) dialog.showModal();
    const ctrl = mount(card, rawRoll, true);
    dialog.addEventListener('close', () => { if (ctrl) ctrl.destroy(); }, { once: true });
  }

  document.addEventListener('visibilitychange', () => { if (document.hidden) [...activeDice].forEach((c) => c.destroy()); });
  window.soloD20 = { buildCardNode, mount, openModal };

  /* ── 2. Модальное окно «Герой и журнал» с портретом ───────────────────── */
  let lastSnap = null;
  const portraitKey = (hero) => 'solo-portrait:' + ((hero && hero.name) || 'default');

  const PORTRAIT_VER = 'r315';
  const PORTRAIT_CLASSES = [
    ['fighter', 'Воин', 'weapon'], ['wizard', 'Волшебник', 'staff'], ['rogue', 'Плут', 'dagger'], ['cleric', 'Жрец', 'shield'],
    ['paladin', 'Паладин', 'armor'], ['barbarian', 'Варвар', 'weapon'], ['ranger', 'Следопыт', 'ranged'], ['bard', 'Бард', 'scroll'],
    ['druid', 'Друид', 'potion'], ['monk', 'Монах', 'hands'], ['sorcerer', 'Чародей', 'ring'], ['warlock', 'Колдун', 'book'],
    ['human_m', 'Человек (М)', 'bag'], ['human_f', 'Человек (Ж)', 'bag'],
    ['elf_m', 'Эльф (М)', 'ranged'], ['elf_f', 'Эльф (Ж)', 'ranged'],
    ['dwarf_m', 'Дварф (М)', 'armor'], ['dwarf_f', 'Дварф (Ж)', 'armor'],
    ['halfling_m', 'Полурослик (М)', 'dagger'], ['halfling_f', 'Полурослик (Ж)', 'dagger'],
    ['dragonborn_m', 'Драконорождённый (М)', 'weapon'], ['dragonborn_f', 'Драконорождённый (Ж)', 'weapon'],
    ['gnome_m', 'Гном (М)', 'scroll'], ['gnome_f', 'Гном (Ж)', 'scroll'],
    ['goliath_m', 'Голиаф (М)', 'weapon'], ['goliath_f', 'Голиаф (Ж)', 'weapon'],
    ['orc_m', 'Орк (М)', 'weapon'], ['orc_f', 'Орк (Ж)', 'weapon'],
    ['tiefling_m', 'Тифлинг (М)', 'ring'], ['tiefling_f', 'Тифлинг (Ж)', 'ring'],
    ['aasimar_m', 'Аасимар (М)', 'shield'], ['aasimar_f', 'Аасимар (Ж)', 'shield'],
  ];

  const SPECIES_PORTRAIT_KEYS = [
    ['human', ['human', 'человек']],
    ['elf', ['elf', 'drow', 'эльф', 'дроу']],
    ['dwarf', ['dwarf', 'дварф']],
    ['halfling', ['halfling', 'полурослик']],
    ['dragonborn', ['dragonborn', 'драконорожд']],
    ['gnome', ['gnome', 'гном']],
    ['goliath', ['goliath', 'голиаф']],
    ['orc', ['orc', 'орк']],
    ['tiefling', ['tiefling', 'тифлинг']],
    ['aasimar', ['aasimar', 'аасимар']],
  ];

  function resolveSpeciesPortraitBase(sp) {
    if (!sp) return '';
    for (const [base, tokens] of SPECIES_PORTRAIT_KEYS) {
      if (tokens.some((tok) => sp.includes(tok))) return base;
    }
    return '';
  }

  function classMetaOf(hero) {
    const cls = String((hero && (hero.class_name || hero.klass || hero.class || hero.class_slug)) || '').trim().toLowerCase();
    const hit = PORTRAIT_CLASSES.slice(0, 12).find(([k, ru]) => cls === k || cls === ru.toLowerCase());
    return hit ? { slug: hit[0], label: hit[1], icon: hit[2] } : { slug: 'fighter', label: 'Герой', icon: 'weapon' };
  }

  function resolvePortraitUrl(hero, genderOpt) {
    const sp = String((hero && (hero.species_base || hero.species_slug || hero.species || hero.race)) || '').trim().toLowerCase();
    const gRaw = String(genderOpt || (hero && hero.gender) || '').trim().toLowerCase();
    const g = (gRaw === 'f' || gRaw === 'female' || gRaw === 'ж' || gRaw === 'жен') ? 'f' : 'm';
    const base = resolveSpeciesPortraitBase(sp);
    if (base) return '/static/assets/portraits/' + base + '_' + g + '.jpg?v=' + PORTRAIT_VER;
    const cm = classMetaOf(hero);
    return '/static/assets/portraits/' + cm.slug + '.jpg?v=' + PORTRAIT_VER;
  }

  window.soloPortraitMeta = {
    resolveUrl: resolvePortraitUrl,
    classMeta: classMetaOf,
    buildAdaptivePrompt: (hero, equipmentList) => {
      const sp = (hero && (hero.species || hero.species_slug || 'human')) || 'human';
      const g = (hero && hero.gender === 'f') ? 'female' : 'male';
      const cm = classMetaOf(hero);
      const gear = (equipmentList || []).map((x) => x.display_name || x.name || x).filter(Boolean).slice(0, 3).join(', ');
      return `Painterly Baldur's Gate 3 oil-painting bust portrait of a ${g} ${sp} ${cm.slug}${gear ? ', wearing/holding ' + gear : ''}, warm candlelight, dark atmospheric background, no text`;
    },
  };

  function syncPortrait(dialog, hero) {
    const img = dialog.querySelector('#hero-portrait-img');
    const ph = dialog.querySelector('#hero-portrait-svg');
    const url = resolvePortraitUrl(hero);
    if (img) {
      img.src = url;
      img.hidden = false;
      img.removeAttribute('hidden');
      img.classList.remove('is-hidden');
    }
    if (ph) { ph.setAttribute('hidden', ''); ph.classList.add('is-hidden'); }

    // Золотой бейдж класса в правом нижнем углу рамки портрета
    const frame = dialog.querySelector('.hero-portrait-frame');
    if (frame) {
      let badge = frame.querySelector('.hero-class-badge');
      if (!badge) {
        badge = document.createElement('span');
        badge.className = 'hero-class-badge';
        frame.append(badge);
      }
      const cm = classMetaOf(hero);
      badge.innerHTML = `<img src="/static/assets/icons/${cm.icon}.svg?v=r312" alt="" /><span>${cm.label}</span>`;
    }

    const oldGal = dialog.querySelector('#hero-portrait-gallery');
    if (oldGal) oldGal.remove();
  }

  function ensureHeroDialog() {
    let dialog = document.getElementById('hero-dialog');
    if (dialog) return dialog;
    dialog = document.createElement('dialog');
    dialog.id = 'hero-dialog'; dialog.className = 'hero-dialog'; dialog.setAttribute('aria-labelledby', 'hero-panel-title');
    dialog.innerHTML =
      `<div class="hero-panel-heading"><div><p class="hero-panel-kicker">Ваш персонаж</p><h2 id="hero-panel-title">Герой и журнал</h2></div><button type="button" id="hero-panel-close" class="hero-panel-close" aria-label="Закрыть окно героя">✕</button></div>` +
      `<div class="hero-panel-layout"><aside class="hero-identity" aria-label="Портрет персонажа"><div class="hero-portrait-frame">` +
      `<svg id="hero-portrait-svg" viewBox="0 0 240 300" aria-hidden="true"><rect width="240" height="300" fill="var(--ink-950)"/><circle cx="120" cy="116" r="68" fill="none" stroke="var(--candle)" opacity=".3"/><path d="M56 275c0-52 21-79 42-89l-9-42c-19-39-6-83 31-83s50 44 31 83l-9 42c21 10 42 37 42 89" fill="var(--ink-850)" stroke="var(--candle)" stroke-width="1.4"/><path d="M20 20h28M20 20v28M220 20h-28M220 20v28M20 280h28M20 280v-28M220 280h-28M220 280v-28" stroke="var(--candle)" opacity=".6"/></svg>` +
      `<img id="hero-portrait-img" alt="Портрет героя" hidden /></div><h3 id="hero-dlg-name">Герой</h3><p id="hero-dlg-meta" class="hero-identity-meta"></p>` +
      `<label class="hero-portrait-upload">Загрузить портрет<input id="hero-portrait-file" type="file" accept="image/*" hidden></label></aside>` +
      `<div class="hero-details"><div role="tablist" aria-label="Разделы героя" class="hero-tabs">` +
      `<button type="button" role="tab" data-htab="sheet" aria-selected="true">Лист героя</button>` +
      `<button type="button" role="tab" data-htab="inventory" aria-selected="false">Инвентарь</button>` +
      `<button type="button" role="tab" data-htab="journal" aria-selected="false">Журнал</button></div>` +
      `<section id="hero-pane-sheet" role="tabpanel"></section><section id="hero-pane-inventory" role="tabpanel" hidden></section><section id="hero-pane-journal" role="tabpanel" hidden></section></div></div>`;
    document.body.append(dialog);
    dialog.querySelector('#hero-panel-close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (e) => { if (e.target === dialog) dialog.close(); });
    dialog.querySelectorAll('[data-htab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const tab = btn.dataset.htab;
        dialog.querySelectorAll('[data-htab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.htab === tab)));
        ['sheet', 'inventory', 'journal'].forEach((id) => { const pane = dialog.querySelector('#hero-pane-' + id); if (pane) pane.hidden = id !== tab; });
      });
    });
    dialog.querySelector('#hero-portrait-file').addEventListener('change', (e) => {
      const file = e.target.files && e.target.files[0]; if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = String(reader.result || '');
        if (!dataUrl.startsWith('data:image/')) return;
        try { localStorage.setItem(portraitKey(lastSnap && lastSnap.hero), dataUrl); } catch (err) {}
        syncPortrait(dialog, lastSnap && lastSnap.hero);
      };
      reader.readAsDataURL(file);
    });
    return dialog;
  }

  async function openHeroDialog(cidArg) {
    const dialog = ensureHeroDialog();
    const hero = (lastSnap && lastSnap.hero) || {};
    const title = (document.getElementById('campaign-label') || {}).textContent || 'Приключение';
    dialog.querySelector('#hero-dlg-name').textContent = hero.name || 'Герой';
    const RU_META = {
      human: 'Человек', elf: 'Эльф', 'elf-high': 'Эльф, высший', 'elf-wood': 'Эльф, лесной', 'elf-drow': 'Эльф, дроу',
      dwarf: 'Дварф', 'dwarf-hill': 'Дварф, холмовой', 'dwarf-mountain': 'Дварф, горный',
      halfling: 'Полурослик', dragonborn: 'Драконорождённый',
      'dragonborn-black': 'Драконорождённый, чёрный', 'dragonborn-blue': 'Драконорождённый, синий',
      'dragonborn-brass': 'Драконорождённый, латунный', 'dragonborn-bronze': 'Драконорождённый, бронзовый',
      'dragonborn-copper': 'Драконорождённый, медный', 'dragonborn-gold': 'Драконорождённый, золотой',
      'dragonborn-green': 'Драконорождённый, зелёный', 'dragonborn-red': 'Драконорождённый, красный',
      'dragonborn-silver': 'Драконорождённый, серебряный', 'dragonborn-white': 'Драконорождённый, белый',
      gnome: 'Гном', 'gnome-forest': 'Гном, лесной', 'gnome-rock': 'Гном, скальный',
      goliath: 'Голиаф', 'goliath-cloud': 'Голиаф, облачный', 'goliath-fire': 'Голиаф, огненный',
      'goliath-frost': 'Голиаф, морозный', 'goliath-hill': 'Голиаф, холмовой', 'goliath-stone': 'Голиаф, каменный', 'goliath-storm': 'Голиаф, штормовой',
      orc: 'Орк', tiefling: 'Тифлинг', 'tiefling-abyssal': 'Тифлинг, бездновый', 'tiefling-chthonic': 'Тифлинг, хтонический', 'tiefling-infernal': 'Тифлинг, инфернальный',
      aasimar: 'Аасимар',
      barbarian: 'Варвар', bard: 'Бард', cleric: 'Жрец', druid: 'Друид', fighter: 'Воин', monk: 'Монах',
      paladin: 'Паладин', ranger: 'Следопыт', rogue: 'Плут', sorcerer: 'Чародей', warlock: 'Колдун', wizard: 'Волшебник',
    };
    const trMeta = (v) => { const s = String(v || '').trim(); return RU_META[s.toLowerCase()] || s; };
    const progMode = (lastSnap && ((lastSnap.progression && lastSnap.progression.mode) || (lastSnap.nat20 && lastSnap.nat20.definition && lastSnap.nat20.definition.progression && lastSnap.nat20.definition.progression.mode))) || '';
    const progLabel = progMode === 'experience' ? 'Опыт (XP)' : (progMode === 'milestone' ? 'Сюжетные вехи' : '');
    dialog.querySelector('#hero-dlg-meta').textContent = [trMeta(hero.species || hero.race), trMeta(hero.class_name || hero.klass), hero.level ? hero.level + '-й уровень' : '', progLabel].filter(Boolean).join(' · ') || title;
    dialog.querySelector('#hero-panel-title').textContent = (hero.name || 'Герой') + ' · лист и журнал';
    syncPortrait(dialog, hero);

    const hpText = hero.hp !== undefined && hero.max_hp !== undefined ? `${hero.hp} / ${hero.max_hp}` : '—';
    const acText = hero.ac !== undefined ? String(hero.ac) : '—';
    const abScores = hero.abilities || {};
    const abTiles = [['strength','СИЛ'],['dexterity','ЛОВ'],['constitution','ТЕЛ'],['intelligence','ИНТ'],['wisdom','МДР'],['charisma','ХАР']].map(([key, label]) => {
      const val = Number(abScores[key]);
      if (!Number.isFinite(val)) return `<div class="hero-ability-tile"><small>${label}</small><strong>—</strong></div>`;
      const mod = Math.floor((val - 10) / 2);
      return `<div class="hero-ability-tile"><small>${label}</small><strong>${val} (${mod >= 0 ? '+' : '−'}${Math.abs(mod)})</strong></div>`;
    }).join('');
    const sheetPane = dialog.querySelector('#hero-pane-sheet');
    sheetPane.innerHTML =
      `<div class="hero-sheet-grid"><div class="hero-sheet-box"><small>Хиты</small><strong>${escapeHtml(hpText)}</strong></div><div class="hero-sheet-box"><small>Защита (КД)</small><strong>${escapeHtml(acText)}</strong></div></div>`
      + `<div class="hero-abilities-grid">${abTiles}</div>`;

    const invPane = dialog.querySelector('#hero-pane-inventory');
    const cid = cidArg || (lastSnap && lastSnap.campaign_id) || localStorage.getItem('solo-campaign');
    const ITEM_RU = {
      book: 'Книга', 'calligraphers-supplies': 'Принадлежности каллиграфа', parchment: 'Пергамент',
      quarterstaff: 'Боевой посох', robe: 'Мантия', dagger: 'Кинжал', 'scholars-pack': 'Набор учёного',
      staff: 'Посох', longsword: 'Длинный меч', shortsword: 'Короткий меч', greatsword: 'Двуручный меч',
      greataxe: 'Секира', handaxe: 'Ручной топор', spear: 'Копьё', mace: 'Булава', scimitar: 'Скимитар',
      'chain-mail': 'Кольчуга', 'chain-shirt': 'Кольчужная рубаха', 'leather-armor': 'Кожаный доспех',
      'studded-leather-armor': 'Проклёпанная кожа', shield: 'Щит', shortbow: 'Короткий лук',
      longbow: 'Длинный лук', arrows: 'Стрелы', quiver: 'Колчан', 'thieves-tools': 'Воровские инструменты',
      crowbar: 'Лом', pouch: 'Поясной кошель', 'clothes-travelers': 'Дорожная одежда',
      'explorers-pack': 'Набор исследователя', 'dungeoneers-pack': 'Набор исследователя подземелий',
      'priests-pack': 'Набор священника', 'entertainers-pack': 'Набор артиста', 'burglars-pack': 'Набор взломщика',
      'healers-kit': 'Набор целителя', 'herbalism-kit': 'Набор травника', javelin: 'Метательное копьё',
    };
    const itemName = (it) => {
      if (typeof it === 'string') return ITEM_RU[it] || it;
      const raw = (it && (it.name || it.label || it.slug)) || 'Предмет';
      return ITEM_RU[raw] || raw;
    };
    const renderItems = (items, gold) => {
      const goldLine = Number.isFinite(Number(gold)) && Number(gold) > 0 ? `<p class="hero-identity-meta">Золото: <strong>${Math.round(Number(gold))} зм</strong></p>` : '';
      invPane.innerHTML = goldLine + (items.length
        ? `<ul class="hero-inventory-list">${items.map((it, i) => `<li><span>${String(i+1).padStart(2,'0')}</span><span>${escapeHtml(itemName(it)+(it&&it.count>1?' × '+it.count:''))}</span></li>`).join('')}</ul>`
        : '<p class="hero-identity-meta">Инвентарь пока пуст.</p>');
    };
    const fallbackItems = Array.isArray(hero.inventory) ? hero.inventory : (Array.isArray(hero.equipment) ? hero.equipment : []);
    if (window.soloInventoryUI) {
      window.soloInventoryUI.render(invPane, cid, fallbackItems, hero.gold_gp);
    } else {
      renderItems(fallbackItems, hero.gold_gp);
    }
    if (cid) {
      if (!window.soloInventoryUI) fetch('/api/campaigns/' + encodeURIComponent(cid) + '/inventory', { credentials: 'same-origin' })
        .then((r) => r.ok ? r.json() : null)
        .then((inv) => {
          if (!inv) return;
          const list = [...(inv.equipped || []), ...(inv.carried || []), ...(inv.items || [])];
          renderItems(list.length ? list : fallbackItems, inv.gold_gp ?? inv.currency?.gp);
        }).catch(() => {});
    }

    const journalPane = dialog.querySelector('#hero-pane-journal');
    const messages = [...document.querySelectorAll('#chat .message, #play-feed-inner .turn-article')];
    if (!messages.length) {
      journalPane.innerHTML = '<p class="hero-identity-meta">История пока пуста — сделайте первый ход.</p>';
    } else {
      journalPane.replaceChildren();
      messages.forEach((msg, idx) => {
        const entry = document.createElement('article'); entry.className = 'hero-journal-entry';
        const h4 = document.createElement('h4'); h4.textContent = String(idx + 1).padStart(2, '0') + ' · ' + ((msg.querySelector('.speaker, .turn-speaker') || {}).textContent || 'ХОД').trim();
        const p = document.createElement('p'); p.textContent = ((msg.querySelector('.prose, .turn-prose') || {}).textContent || '').trim();
        entry.append(h4, p); journalPane.append(entry);
      });
    }
    if (!dialog.open) dialog.showModal();
  }

  function mountHeroButton() {
    const header = document.querySelector('body > main > header');
    const themeBtn = header && header.querySelector('.themetoggle');
    if (!header || !themeBtn || header.querySelector('.solo-hero-dialog-btn')) return;
    const btn = document.createElement('button');
    btn.type = 'button'; btn.className = 'solo-hero-dialog-btn'; btn.textContent = 'Герой и журнал';
    btn.addEventListener('click', openHeroDialog);
    themeBtn.insertAdjacentElement('beforebegin', btn);
  }

  function mountJumpLatest() {
    const chat = document.getElementById('chat');
    if (!chat || document.getElementById('solo-jump-latest')) return;
    const btn = document.createElement('button');
    btn.type = 'button'; btn.id = 'solo-jump-latest'; btn.className = 'solo-jump-latest'; btn.textContent = '↓ К последнему ходу'; btn.hidden = true;
    btn.addEventListener('click', () => {
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      chat.scrollTo({ top: chat.scrollHeight, behavior: reduced ? 'auto' : 'smooth' });
    });
    chat.addEventListener('scroll', () => { btn.hidden = chat.scrollHeight - chat.clientHeight - chat.scrollTop < 140; }, { passive: true });
    chat.append(btn);
  }

  document.addEventListener('solo:packet', (e) => { if (e && e.detail && e.detail.snapshot) lastSnap = e.detail.snapshot; });
  window.soloHeroDialog = { open: openHeroDialog };
  const boot = () => { mountHeroButton(); mountJumpLatest(); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
