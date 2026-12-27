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

  /* ── 3D Polyhedra Geometry (d4, d6, d8, d10, d12, d20) ─────────────────── */
  const sub3 = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross3 = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm3 = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };

  const POLY_CACHE = new Map();

  function buildPolyMesh(rawSides) {
    const sides = [4, 6, 8, 10, 12, 20].includes(Number(rawSides)) ? Number(rawSides) : 20;
    if (POLY_CACHE.has(sides)) return POLY_CACHE.get(sides);

    let vertices = [];
    let faces = [];
    let fontScale = 0.43;

    if (sides === 4) {
      vertices = [[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]].map(norm3);
      faces = [[0, 1, 2], [0, 2, 3], [0, 3, 1], [1, 3, 2]];
      fontScale = 0.36;
    } else if (sides === 6) {
      vertices = [
        [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1],
        [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
      ].map(norm3);
      faces = [
        [0, 1, 2, 3], [5, 4, 7, 6], [4, 0, 3, 7],
        [1, 5, 6, 2], [3, 2, 6, 7], [4, 5, 1, 0],
      ];
      fontScale = 0.50;
    } else if (sides === 8) {
      vertices = [[0, 0, 1], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0], [0, 0, -1]];
      faces = [
        [0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1],
        [5, 2, 1], [5, 3, 2], [5, 4, 3], [5, 1, 4],
      ];
      fontScale = 0.42;
    } else if (sides === 10) {
      // Pentagonal trapezohedron
      const top = [0, 0, 1.05];
      const bot = [0, 0, -1.05];
      const belt = [];
      for (let k = 0; k < 10; k++) {
        const ang = (k * Math.PI) / 5;
        const z = (k % 2 === 0) ? 0.18 : -0.18;
        belt.push([Math.cos(ang), Math.sin(ang), z]);
      }
      vertices = [top, bot, ...belt].map(norm3);
      // 5 upper kites + 5 lower kites
      for (let i = 0; i < 5; i++) {
        const u0 = 2 + i * 2;
        const l0 = 2 + (i * 2 + 1) % 10;
        const u1 = 2 + (i * 2 + 2) % 10;
        faces.push([0, u0, l0, u1]);
      }
      for (let i = 0; i < 5; i++) {
        const l0 = 2 + (i * 2 + 1) % 10;
        const u1 = 2 + (i * 2 + 2) % 10;
        const l1 = 2 + (i * 2 + 3) % 10;
        faces.push([1, l1, u1, l0]);
      }
      fontScale = 0.36;
    } else if (sides === 12) {
      // Regular dodecahedron (dual of icosahedron: face centroids of icosahedron!)
      const phi = (1 + Math.sqrt(5)) / 2;
      const icoV = [
        [-1, phi, 0], [1, phi, 0], [-1, -phi, 0], [1, -phi, 0],
        [0, -1, phi], [0, 1, phi], [0, -1, -phi], [0, 1, -phi],
        [phi, 0, -1], [phi, 0, 1], [-phi, 0, -1], [-phi, 0, 1],
      ].map(norm3);
      const icoF = [
        [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
        [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
        [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
        [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
      ];
      vertices = icoF.map((f) => norm3([
        (icoV[f[0]][0] + icoV[f[1]][0] + icoV[f[2]][0]) / 3,
        (icoV[f[0]][1] + icoV[f[1]][1] + icoV[f[2]][1]) / 3,
        (icoV[f[0]][2] + icoV[f[1]][2] + icoV[f[2]][2]) / 3,
      ]));
      for (let vi = 0; vi < icoV.length; vi++) {
        const adj = [];
        for (let fi = 0; fi < icoF.length; fi++) {
          if (icoF[fi].includes(vi)) adj.push(fi);
        }
        const n = icoV[vi];
        const ref = Math.abs(n[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0];
        const ax = norm3(cross3(n, ref));
        const ay = cross3(n, ax);
        adj.sort((a, b) => Math.atan2(dot3(vertices[a], ay), dot3(vertices[a], ax)) - Math.atan2(dot3(vertices[b], ay), dot3(vertices[b], ax)));
        faces.push(adj);
      }
      fontScale = 0.42;
    } else {
      const phi = (1 + Math.sqrt(5)) / 2;
      vertices = [
        [-1, phi, 0], [1, phi, 0], [-1, -phi, 0], [1, -phi, 0],
        [0, -1, phi], [0, 1, phi], [0, -1, -phi], [0, 1, -phi],
        [phi, 0, -1], [phi, 0, 1], [-phi, 0, -1], [-phi, 0, 1],
      ].map(norm3);
      faces = [
        [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
        [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
        [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
        [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
      ];
      fontScale = 0.43;
    }

    // Ensure outward winding for every face
    faces = faces.map((f) => {
      const c = [0, 0, 0];
      for (const idx of f) { c[0] += vertices[idx][0]; c[1] += vertices[idx][1]; c[2] += vertices[idx][2]; }
      const n = cross3(sub3(vertices[f[1]], vertices[f[0]]), sub3(vertices[f[2]], vertices[f[0]]));
      return dot3(n, c) < 0 ? [...f].reverse() : f;
    });

    const faceNormals = faces.map((f) => norm3(cross3(sub3(vertices[f[1]], vertices[f[0]]), sub3(vertices[f[2]], vertices[f[0]]))));
    const n0 = faceNormals[0];
    const xAxis = norm3(sub3(vertices[faces[0][1]], vertices[faces[0][0]]));
    const yAxis = cross3(n0, xAxis);
    const base = vertices.map((v) => [dot3(v, xAxis), dot3(v, yAxis), dot3(v, n0)]);
    const mesh = { sides, base, faces, faceNormals, fontScale };
    POLY_CACHE.set(sides, mesh);
    return mesh;
  }

  function expandDiceList(roll) {
    const rawList = Array.isArray(roll.dice_list) ? roll.dice_list : null;
    const out = [];
    if (rawList && rawList.length) {
      for (const item of rawList) {
        const s = Number(item.sides || 20);
        const v = Math.round(Number(item.value ?? 1));
        if (s === 100) {
          const clamped = Math.max(1, Math.min(100, v));
          const tens = clamped === 100 ? '00' : String(Math.floor(clamped / 10) * 10).padStart(2, '0');
          const ones = String(clamped % 10);
          out.push({ sides: 10, value: tens, numValue: clamped, dropped: Boolean(item.dropped), isTens: true });
          out.push({ sides: 10, value: ones, numValue: clamped, dropped: Boolean(item.dropped) });
        } else {
          out.push({ sides: s, value: v, numValue: v, dropped: Boolean(item.dropped), label: item.label || '' });
        }
      }
      return out.slice(0, 6);
    }
    const sides = Number(roll.sides || 20);
    const dice = (roll.dice || []).filter((v) => typeof v === 'number' && Number.isFinite(v));
    if (dice.length) {
      if (sides === 100) {
        const clamped = Math.max(1, Math.min(100, Math.round(dice[0])));
        const tens = clamped === 100 ? '00' : String(Math.floor(clamped / 10) * 10).padStart(2, '0');
        const ones = String(clamped % 10);
        return [
          { sides: 10, value: tens, numValue: clamped, dropped: false, isTens: true },
          { sides: 10, value: ones, numValue: clamped, dropped: false },
        ];
      }
      const keptIdx = Number.isInteger(roll.kept_index) ? roll.kept_index : null;
      return dice.slice(0, 6).map((v, idx) => ({
        sides,
        value: Math.round(v),
        numValue: Math.round(v),
        dropped: keptIdx !== null && idx !== keptIdx,
      }));
    }
    const fallbackDie = Number.isFinite(Number(roll.total)) ? Math.max(1, Math.min(sides, Math.round(Number(roll.total)))) : Math.ceil(sides / 2);
    return [{ sides, value: fallbackDie, numValue: fallbackDie, dropped: false }];
  }

  function normalizeRoll(roll) {
    const diceList = expandDiceList(roll);
    const activeDice = diceList.filter((d) => !d.dropped);
    const first = activeDice[0] || diceList[0];
    const die = first ? first.numValue : 10;
    const dice = (roll.dice || []).filter((v) => typeof v === 'number' && Number.isFinite(v));
    const mod = Number.isFinite(Number(roll.modifier)) ? Math.round(Number(roll.modifier)) : 0;
    const sumActive = activeDice.reduce((acc, d) => acc + (d.isTens ? 0 : d.numValue), 0);
    const total = Number.isFinite(Number(roll.total)) ? Math.round(Number(roll.total)) : sumActive + mod;
    const dc = Number.isFinite(Number(roll.dc)) ? Math.round(Number(roll.dc)) : null;
    const success = roll.success === true ? true : roll.success === false ? false : null;
    const isSingleD20 = diceList.length === 1 && diceList[0].sides === 20;
    const crit = Boolean(roll.crit) || (success === true && isSingleD20 && die === 20);
    const fumble = Boolean(roll.fumble) || (success === false && isSingleD20 && die === 1);
    const kindTag = roll.formula_label || (diceList.length === 1 ? `d${diceList[0].sides}` : diceList.map((d) => `d${d.sides}`).join(' + '));
    return { label: roll.label || 'Бросок кубов', die, dice, diceList, kindTag, mod, total, dc, success, crit, fumble, raw: roll };
  }

  function d20OutcomeTitle(r) {
    if (r.crit) return 'Натуральная 20';
    if (r.fumble) return 'Натуральная 1';
    if (r.success === true) return 'Успех';
    if (r.success === false) return 'Неудача';
    return r.raw && r.raw.outcome_title ? String(r.raw.outcome_title) : 'Бросок выполнен';
  }

  function d20Detail(r) {
    if (r.raw && r.raw.detail) return String(r.raw.detail);
    if (r.crit) return 'Успех · критический результат d20';
    if (r.fumble) return 'Критический провал';
    if (r.dc !== null && r.success === true) return r.total === r.dc ? 'Сложность достигнута' : 'Запас до сложности: +' + (r.total - r.dc);
    if (r.dc !== null && r.success === false) return r.total < r.dc ? 'Не хватило: ' + (r.dc - r.total) : 'Проверка не пройдена';
    return 'Результат зафиксирован движком';
  }

  function formatTermsHtml(r) {
    const sign = r.mod < 0 ? '−' : '+';
    const modAbs = Math.abs(r.mod);
    const diceStr = r.diceList.length > 1
      ? r.diceList.filter((d) => !d.isTens).map((d) => d.dropped ? `<s class="d20-dropped-val">${escapeHtml(d.value)}</s>` : escapeHtml(d.value)).join(' + ')
      : escapeHtml(r.die);
    return `${diceStr}${r.mod !== 0 ? ` <span>${sign} ${modAbs}</span>` : ''} <span>=</span>`;
  }

  function buildCardNode(rawRoll, { showDetailsButton = true } = {}) {
    const r = normalizeRoll(rawRoll);
    const filterId = 'd20-shadow-' + (++d20Sequence);
    const outcome = r.crit ? 'critical' : r.success === true ? 'success' : r.success === false ? 'fail' : 'neutral';

    const card = document.createElement('aside');
    card.className = 'd20-card roll' + (r.diceList.length > 1 ? ' is-multi' : '');
    card.dataset.d20 = '1';
    card.dataset.outcome = outcome;
    card.setAttribute('aria-label', `${r.label}: итог ${r.total}. ${d20OutcomeTitle(r)}`);

    card.innerHTML =
      `<div class="d20-header">` +
        `<div><p class="d20-kicker">Бросок ${escapeHtml(r.kindTag)} · движок</p><h3 class="d20-title">${escapeHtml(r.label)}</h3></div>` +
        (r.dc !== null ? `<div class="d20-difficulty">Сложность<b>${r.dc}</b></div>` : '') +
      `</div>` +
      `<div class="d20-stage">` +
        `<svg class="d20-scene" role="img" aria-label="${escapeHtml(r.kindTag)}: итог ${r.total}">` +
          `<defs><filter id="${filterId}" x="-40%" y="-40%" width="180%" height="180%"><feGaussianBlur stdDeviation="2"/></filter></defs>` +
          `<g class="dice-shadows" filter="url(#${filterId})"></g>` +
          `<g class="dice-faces"></g>` +
        `</svg>` +
      `</div>` +
      `<div class="d20-verdict">` +
        `<div class="d20-calculation">` +
          `<span class="d20-terms">${formatTermsHtml(r)}</span>` +
          `<strong class="d20-total">${r.total}</strong>` +
        `</div>` +
        `<div class="d20-result">` +
          `<span class="d20-result-title">${escapeHtml(d20OutcomeTitle(r))}</span>` +
          `<span class="d20-margin">${escapeHtml(d20Detail(r))}</span>` +
        `</div>` +
      `</div>` +
      (showDetailsButton ? `<div class="d20-footer"><button type="button" class="d20-details-button">Крупный план</button></div>` : '');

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
    const shadowGroup = card.querySelector('.dice-shadows');
    if (!svg || !group) return null;

    const count = r.diceList.length;
    const duration = count > 1 ? 1.72 : 1.55;
    let observer = null;
    let destroyed = false;

    group.replaceChildren();
    if (shadowGroup) shadowGroup.replaceChildren();

    function rotate(v, ax, ay, az) {
      let [x, y, z] = v;
      [y, z] = [y * Math.cos(ax) - z * Math.sin(ax), y * Math.sin(ax) + z * Math.cos(ax)];
      [x, z] = [x * Math.cos(ay) + z * Math.sin(ay), -x * Math.sin(ay) + z * Math.cos(ay)];
      return [x * Math.cos(az) - y * Math.sin(az), x * Math.sin(az) + y * Math.cos(az), z];
    }

    // Prepare each die actor independently
    const dieActors = r.diceList.map((dSpec, idx) => {
      const mesh = buildPolyMesh(dSpec.sides);
      const dieGroup = document.createElementNS(NS, 'g');
      dieGroup.setAttribute('class', 'die-actor' + (dSpec.dropped ? ' is-dropped' : ''));
      group.append(dieGroup);

      const shadowEl = document.createElementNS(NS, 'ellipse');
      shadowEl.setAttribute('class', 'cast-shadow');
      shadowEl.setAttribute('fill', 'var(--ink-950)');
      if (shadowGroup) shadowGroup.append(shadowEl);

      const nodes = mesh.faces.map(() => {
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
        txt.setAttribute('font-size', String(mesh.fontScale));
        txt.setAttribute('font-weight', '400');
        g.append(p, txt);
        dieGroup.append(g);
        return { g, p, txt };
      });

      // Assign face labels with face 0 = rolled value
      const faceValues = mesh.faces.map((_, fi) => {
        if (fi === 0) return String(dSpec.value);
        if (dSpec.isTens) return String(((fi * 10) % 100)).padStart(2, '0');
        const candidate = ((fi) % mesh.sides) + 1;
        return String(candidate === Number(dSpec.value) ? ((candidate % mesh.sides) + 1) : candidate);
      });

      const spinSign = idx % 2 === 0 ? 1 : -1;
      return {
        spec: dSpec,
        mesh,
        dieGroup,
        shadowEl,
        nodes,
        faceValues,
        delay: idx * 0.055,
        spinX: (-10 - idx * 1.6) * spinSign,
        spinY: (16 + idx * 2.1) * (idx % 3 === 0 ? 1 : -1),
        spinZ: (-8.5 - idx * 1.2) * spinSign,
      };
    });

    let W = 560, H = 220, frame = 0, lastT = 1, start = 0;
    const impacts = [0.27, 0.53, 0.72, 0.85, 0.94];

    function flightFor(t, idx) {
      const stops = [0, ...impacts, 1];
      const baseR = count === 1 ? Math.min(48, W * 0.15) : Math.min(40, (W * 0.68) / (count * 2.15));
      const R = Math.max(24, baseR);
      const targetX = count === 1 ? W * 0.50 : (W * (idx + 1)) / (count + 1);
      const startX = Math.max(R + 8, targetX - W * 0.36);
      const xs = [
        startX,
        startX + (targetX - startX) * 0.62,
        startX + (targetX - startX) * 0.86,
        startX + (targetX - startX) * 0.96,
        targetX, targetX, targetX,
      ];
      const heights = [40, 48, 22, 9, 3, 0];
      let i = stops.findIndex((v, j) => j < stops.length - 1 && t >= v && t <= stops[j + 1]);
      if (i < 0) i = stops.length - 2;
      const u = (t - stops[i]) / (stops[i + 1] - stops[i]);
      return {
        x: xs[i] + (xs[i + 1] - xs[i]) * u,
        h: (i === 0 ? 28 * (1 - u) : 0) + heights[i] * 4 * u * (1 - u),
        R,
      };
    }

    function drawOne(actor, rawT, idx) {
      const t = Math.max(0, Math.min(1, (rawT - actor.delay) / Math.max(0.25, 1 - actor.delay)));
      const { x, h, R } = flightFor(t, idx);
      const spin = (1 - t) ** 2;
      const settle = t > 0.84 ? Math.sin((t - 0.84) * 62) * 0.13 * (1 - t) / 0.16 : 0;
      const rotated = actor.mesh.base.map((v) => rotate(v, actor.spinX * spin + settle, actor.spinY * spin, actor.spinZ * spin + settle));
      const local = rotated.map((v) => { const f = 5 / (5 - v[2]); return [v[0] * R * f, -v[1] * R * f, v[2]]; });
      const floor = H - 36;
      const cy = floor - Math.max(...local.map((v) => v[1])) - h;
      const pts = local.map((v) => [x + v[0], cy + v[1], v[2]]);

      const order = actor.mesh.faces.map((f, fi) => ({
        i: fi,
        z: f.reduce((s, vi) => s + pts[vi][2], 0) / f.length,
      })).sort((a, b) => a.z - b.z);

      const light = norm3([-0.42, -0.62, 0.66]);
      order.forEach(({ i }) => {
        const f = actor.mesh.faces[i];
        const node = actor.nodes[i];
        const v0 = rotated[f[0]], v1 = rotated[f[1]], v2 = rotated[f[2]];
        const fn = norm3(cross3(sub3(v1, v0), sub3(v2, v0)));
        if (fn[2] <= -0.08) { node.g.setAttribute('display', 'none'); return; }
        node.g.removeAttribute('display');
        node.p.setAttribute('points', f.map((vi) => pts[vi][0].toFixed(1) + ',' + pts[vi][1].toFixed(1)).join(' '));

        const isLight = document.documentElement.getAttribute('data-theme') === 'light';
        const shade = Math.max(0, Math.min(1, 0.25 + 0.75 * Math.max(0, dot3(fn, light))));
        if (isLight) {
          const lVal = Math.round(74 + shade * 20);
          node.p.setAttribute('fill', `hsl(38 32% ${lVal}%)`);
          node.p.setAttribute('stroke', 'rgba(84, 58, 28, 0.58)');
        } else {
          const lVal = Math.round(14 + shade * 18);
          node.p.setAttribute('fill', `hsl(30 22% ${lVal}%)`);
          node.p.setAttribute('stroke', 'var(--die-edge)');
        }

        const cx = f.reduce((s, vi) => s + pts[vi][0], 0) / f.length;
        const cyF = f.reduce((s, vi) => s + pts[vi][1], 0) / f.length;
        const p0 = pts[f[0]], p1 = pts[f[1]], p2 = pts[f[2]];
        const ux = [p1[0] - p0[0], p1[1] - p0[1]];
        const uLen = Math.hypot(ux[0], ux[1]) || 1;
        const uy = [p2[0] - p0[0], p2[1] - p0[1]];
        const area = Math.abs(ux[0] * uy[1] - ux[1] * uy[0]);
        const unitHeight = Math.max(6, area / uLen);
        const scale = Math.min(uLen, unitHeight) * 0.92;
        const angleDeg = (Math.atan2(ux[1], ux[0]) * 180) / Math.PI;
        node.txt.setAttribute('transform', `translate(${cx.toFixed(1)} ${cyF.toFixed(1)}) rotate(${angleDeg.toFixed(1)}) scale(${scale.toFixed(2)})`);
        node.txt.textContent = actor.faceValues[i];
        const focal = i === 0 && t >= 0.94;
        if (isLight) {
          node.txt.setAttribute('fill', focal ? '#8c2d12' : '#2b1d0f');
          node.txt.setAttribute('font-weight', focal ? '700' : '600');
        } else {
          node.txt.setAttribute('fill', focal ? 'var(--die-result)' : 'var(--die-glyph)');
          node.txt.setAttribute('font-weight', focal ? '600' : '400');
        }
        node.txt.setAttribute('font-size', String(focal ? actor.mesh.fontScale * 1.2 : actor.mesh.fontScale));
        node.p.setAttribute('stroke-width', focal ? '.95' : '.6');
        node.txt.setAttribute('opacity', Math.max(0, (fn[2] - 0.05) * 1.5));
        actor.dieGroup.append(node.g);
      });

      if (actor.spec.dropped && t >= 0.95) actor.dieGroup.setAttribute('opacity', '0.42');
      else actor.dieGroup.removeAttribute('opacity');

      actor.shadowEl.setAttribute('cx', x + h * 0.08);
      actor.shadowEl.setAttribute('cy', floor + 2);
      actor.shadowEl.setAttribute('rx', R * 0.62 + h * 0.14);
      actor.shadowEl.setAttribute('ry', 5 + h * 0.025);
      actor.shadowEl.setAttribute('opacity', (actor.spec.dropped ? 0.18 : 0.36) / (1 + h * 0.025));
    }

    function draw(t) {
      lastT = t;
      dieActors.forEach((a, idx) => drawOne(a, t, idx));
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
      svg.setAttribute('aria-label', `${r.kindTag}: итог ${r.total}`);
    }
    const controller = {
      root: card,
      redraw() { if (!destroyed) draw(lastT); },
      destroy() { cancelAnimationFrame(frame); if (observer) observer.disconnect(); finish(); destroyed = true; activeDice.delete(controller); },
    };
    activeDice.add(controller);
    function tick(now) {
      if (destroyed || !card.isConnected) { controller.destroy(); return; }
      const t = Math.min(1, Math.max(0, (now - start) / (duration * 1000)));
      draw(t);
      if (t < 1) frame = requestAnimationFrame(tick); else finish();
    }
    layout();
    if (typeof ResizeObserver !== 'undefined') { observer = new ResizeObserver(() => { if (!destroyed) layout(); }); observer.observe(svg); }
    const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (shouldAnimate && document.body.classList.contains('effects') && !reduceMotion && !document.hidden) {
      card.classList.add('d20-animating'); card.setAttribute('aria-busy', 'true');
      start = performance.now(); draw(0);
      if (window.soloSound) { if (r.crit) window.soloSound.playCrit(); else if (r.fumble) window.soloSound.playFumble(); else window.soloSound.playRoll(); }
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
  if (typeof MutationObserver !== 'undefined') {
    new MutationObserver(() => { [...activeDice].forEach((c) => { if (c.redraw) c.redraw(); }); })
      .observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  }
  window.soloD20 = { buildCardNode, mount, openModal, openMultiModal: openModal };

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

  function _storedPortraitMeta(cidHint) {
    try {
      const cid = cidHint || (lastSnap && lastSnap.campaign_id) || localStorage.getItem('solo-campaign') || '';
      if (!cid) return null;
      const raw = localStorage.getItem('solo-v2-portrait:' + cid);
      return raw ? JSON.parse(raw) : null;
    } catch (e) { return null; }
  }

  function _inferGender(hero, genderOpt, cidHint) {
    const stored = _storedPortraitMeta(cidHint);
    const gRaw = String(genderOpt || (hero && hero.gender) || (stored && stored.gender) || '').trim().toLowerCase();
    if (gRaw === 'f' || gRaw === 'female' || gRaw === 'ж' || gRaw === 'жен') return 'f';
    if (gRaw === 'm' || gRaw === 'male' || gRaw === 'м' || gRaw === 'муж') return 'm';
    const bg = String((hero && hero.background) || '').toLowerCase();
    if (bg) {
      const fHits = (bg.match(/(?:^|[^а-яё])(?:она|её|ей|неё|родилась|оказалась|пыталась|знала|бежала|шла|стала|научилась|проклятая|беспризорница)(?=$|[^а-яё])/gi) || []).length;
      const mHits = (bg.match(/(?:^|[^а-яё])(?:он|его|ему|него|родился|оказался|пытался|знал|бежал|шёл|стал|научился|проклятый|беспризорник)(?=$|[^а-яё])/gi) || []).length;
      if (fHits > mHits && fHits >= 2) return 'f';
      if (mHits > fHits && mHits >= 2) return 'm';
    }
    return 'm';
  }

  function resolveStockPortraitUrl(hero, genderOpt) {
    const sp = String(
      (hero && (hero.species_base || hero.species_slug || hero.species || hero.race)) || ''
    ).trim().toLowerCase();
    const gRaw = String(genderOpt || (hero && hero.gender) || 'm').trim().toLowerCase();
    const g = (gRaw === 'f' || gRaw === 'female' || gRaw === 'ж' || gRaw === 'жен') ? 'f' : 'm';
    const base = resolveSpeciesPortraitBase(sp);
    if (base) return '/static/assets/portraits/' + base + '_' + g + '.jpg?v=' + PORTRAIT_VER;
    const cm = classMetaOf(hero);
    return '/static/assets/portraits/' + cm.slug + '.jpg?v=' + PORTRAIT_VER;
  }

  function resolvePortraitUrl(hero, genderOpt, cidHint) {
    if (cidHint === '__wizard__') {
      const wizCustom = (hero && hero.custom_portrait_url) || '';
      if (wizCustom && (wizCustom.startsWith('/api/assets-media/') || wizCustom.startsWith('/api/assets/'))) return wizCustom;
      return resolveStockPortraitUrl(hero, genderOpt);
    }
    const stored = _storedPortraitMeta(cidHint);
    const customUrl = (hero && hero.custom_portrait_url) || (stored && stored.custom_url) || '';
    if (customUrl && (customUrl.startsWith('/api/assets-media/') || customUrl.startsWith('/api/assets/') || customUrl.startsWith('data:image/'))) return customUrl;
    const sp = String(
      (hero && (hero.species_base || hero.species_slug || hero.species || hero.race))
      || (stored && (stored.species_base || stored.species_slug))
      || ''
    ).trim().toLowerCase();
    const g = _inferGender(hero, genderOpt, cidHint);
    const base = resolveSpeciesPortraitBase(sp);
    if (base) return '/static/assets/portraits/' + base + '_' + g + '.jpg?v=' + PORTRAIT_VER;
    const cm = classMetaOf(hero);
    return '/static/assets/portraits/' + cm.slug + '.jpg?v=' + PORTRAIT_VER;
  }

  window.soloPortraitMeta = {
    resolveUrl: resolvePortraitUrl,
    resolveStockUrl: resolveStockPortraitUrl,
    classMeta: classMetaOf,
    buildAdaptivePrompt: (hero, equipmentList) => {
      const sp = (hero && (hero.species || hero.species_slug || 'human')) || 'human';
      const g = (hero && hero.gender === 'f') ? 'female' : 'male';
      const cm = classMetaOf(hero);
      const gear = (equipmentList || []).map((x) => x.display_name || x.name || x).filter(Boolean).slice(0, 3).join(', ');
      return `Painterly Baldur's Gate 3 oil-painting bust portrait of a ${g} ${sp} ${cm.slug}${gear ? ', wearing/holding ' + gear : ''}, warm candlelight, dark atmospheric background, no text`;
    },
  };

  function syncPortrait(dialog, hero, cidArg) {
    const img = dialog.querySelector('#hero-portrait-img');
    const ph = dialog.querySelector('#hero-portrait-svg');
    const cidResolved = cidArg || (lastSnap && lastSnap.campaign_id) || localStorage.getItem('solo-campaign') || '';
    const url = resolvePortraitUrl(hero, '', cidResolved);
    if (img) {
      img.onerror = () => {
        img.onerror = null;
        img.src = resolveStockPortraitUrl(hero);
      };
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

    /* r367-2step-confirm */
    const genBtn = dialog.querySelector('#hero-portrait-gen-btn');
    let statusEl = dialog.querySelector('#hero-portrait-gen-status');
    if (genBtn && !statusEl) {
      statusEl = document.createElement('p');
      statusEl.id = 'hero-portrait-gen-status';
      statusEl.className = 'hero-portrait-gen-status';
      genBtn.insertAdjacentElement('afterend', statusEl);
    }
    if (genBtn) {
      let confirmTimer = null;
      const baseLabel = '✦ Сгенерировать портрет';
      const resetConfirm = () => {
        if (confirmTimer) { clearTimeout(confirmTimer); confirmTimer = null; }
        delete genBtn.dataset.armed;
        genBtn.classList.remove('is-confirming');
        if (!genBtn.disabled) genBtn.textContent = baseLabel;
      };
      genBtn.onclick = async () => {
        const cid = cidResolved || (lastSnap && lastSnap.campaign_id) || localStorage.getItem('solo-campaign') || '';
        if (!cid) {
          if (statusEl) statusEl.textContent = 'Сначала откройте кампанию.';
          return;
        }
        if (genBtn.dataset.armed !== '1') {
          genBtn.dataset.armed = '1';
          genBtn.classList.add('is-confirming');
          genBtn.textContent = 'Подтвердить (~7–15 ₽)? Нажмите ещё раз';
          if (statusEl) statusEl.textContent = 'Платный запрос ИИ. Нажмите повторно в течение 7 сек.';
          confirmTimer = setTimeout(() => { resetConfirm(); if (statusEl) statusEl.textContent = ''; }, 7000);
          return;
        }
        resetConfirm();
        genBtn.disabled = true;
        genBtn.textContent = '✦ Рисуем портрет…';
        if (statusEl) statusEl.textContent = 'Генерируем портрет (обычно 10–25 сек)…';
        try {
          const g = _inferGender(hero, '', cid);
          const r = await fetch('/api/campaigns/' + encodeURIComponent(cid) + '/hero-portrait/generate', {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ gender: g }),
          });
          const data = await r.json().catch(() => ({}));
          if (!r.ok || !data.url) {
            const det = typeof data.detail === 'string' ? data.detail : (data.detail && data.detail.message ? data.detail.message : JSON.stringify(data.detail || data));
            throw new Error(det || 'Не удалось сгенерировать портрет');
          }
          if (hero) hero.custom_portrait_url = data.url;
          if (lastSnap && lastSnap.hero) lastSnap.hero.custom_portrait_url = data.url;
          try {
            const prev = _storedPortraitMeta(cid) || {};
            prev.custom_url = data.url;
            prev.gender = g;
            localStorage.setItem('solo-v2-portrait:' + cid, JSON.stringify(prev));
          } catch (e) {}
          syncPortrait(dialog, hero, cid);
          if (statusEl) statusEl.textContent = 'Портрет обновлён!';
          window.dispatchEvent(new CustomEvent('solo:portrait-updated', { detail: { url: data.url, gender: g, campaignId: cid } }));
        } catch (err) {
          if (statusEl) statusEl.textContent = (err && err.message) ? err.message : 'Ошибка генерации портрета';
        } finally {
          genBtn.disabled = false;
          genBtn.textContent = baseLabel;
        }
      };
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
      `<label class="hero-portrait-upload">Загрузить портрет<input id="hero-portrait-file" type="file" accept="image/*" hidden></label><button type="button" id="hero-portrait-gen-btn" class="hero-portrait-gen-btn">✦ Сгенерировать портрет</button></aside>` +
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
    syncPortrait(dialog, hero, cidArg);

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
