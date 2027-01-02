/* Solo Realms AI — Living Campaign Director UI (100% CSP-clean, zero inline styles). */
(function () {
  'use strict';

  const TACTIC_LABELS = {
    aggressive: 'Агрессия',
    defensive: 'Защита',
    support: 'Поддержка',
  };

  let lastDirector = null;
  let lastCampaignId = null;
  let recapShownForCampaign = new Set();

  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function toast(msg) {
    if (typeof window.soloShowToast === 'function') {
      window.soloShowToast(msg);
      return;
    }
    const el = document.getElementById('app-toast');
    if (!el) return;
    el.textContent = String(msg || '');
    el.hidden = false;
    clearTimeout(el._dt);
    el._dt = setTimeout(() => { el.hidden = true; }, 3800);
  }

  async function apiJson(url, method, body) {
    const opts = { method: method || 'GET', credentials: 'same-origin', headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = (data && data.detail && (data.detail.message || data.detail)) || data.message || ('Ошибка HTTP ' + res.status);
      throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
    }
    return data;
  }

  function relationClass(rel) {
    const n = Number(rel) || 0;
    if (n >= 60) return 'rel-ally';
    if (n >= 25) return 'rel-friendly';
    if (n <= -60) return 'rel-hostile';
    if (n <= -25) return 'rel-wary';
    return 'rel-neutral';
  }

  function safeImgUrl(url) {
    const u = String(url || '').trim();
    if (!u) return '';
    if (u.startsWith('/api/assets-media/') || u.startsWith('/api/assets/') || u.startsWith('/static/')) {
      return u;
    }
    return '';
  }

  function applyBannerVisibility(visible) {
    const shell = document.getElementById('director-banner-shell');
    const btn = document.getElementById('dir-banner-toggle');
    const vis = Boolean(visible);
    try { localStorage.setItem('solo-scene-banner-visible', vis ? 'on' : 'off'); } catch (e) {}
    if (shell) shell.classList.toggle('is-collapsed', !vis);
    if (btn) {
      const lbl = vis ? 'Скрыть панель сцены' : 'Показать панель сцены';
      btn.setAttribute('aria-expanded', String(vis));
      btn.setAttribute('aria-label', lbl);
      btn.title = lbl;
    }
  }

  function ensureBannerMount() {
    const col = document.getElementById('play-main-col');
    if (!col) return null;
    let shell = document.getElementById('director-banner-shell');
    let banner = document.getElementById('director-scene-banner');
    if (!shell) {
      shell = document.createElement('div');
      shell.id = 'director-banner-shell';
      shell.className = 'dir-banner-shell';
      shell.hidden = true;

      banner = document.createElement('div');
      banner.id = 'director-scene-banner';
      banner.className = 'dir-banner';

      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.id = 'dir-banner-toggle';
      toggle.className = 'dir-banner-toggle';
      toggle.innerHTML = '<span class="dir-banner-arrow" aria-hidden="true">⌃</span>';
      toggle.addEventListener('click', () => {
        const collapsed = shell.classList.contains('is-collapsed');
        applyBannerVisibility(collapsed);
      });

      shell.append(banner, toggle);
      col.insertBefore(shell, col.firstChild);
      let saved = 'on';
      try { saved = localStorage.getItem('solo-scene-banner-visible') || 'on'; } catch (e) {}
      applyBannerVisibility(saved !== 'off');
    }
    return banner;
  }

  function ensureChangeBarMount() {
    const col = document.getElementById('play-main-col');
    if (!col) return null;
    let bar = document.getElementById('director-change-strip');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'director-change-strip';
      bar.className = 'dir-change-strip';
      bar.hidden = true;
      const banner = document.getElementById('director-scene-banner');
      if (banner && banner.nextSibling) {
        col.insertBefore(bar, banner.nextSibling);
      } else {
        col.insertBefore(bar, col.firstChild);
      }
    }
    return bar;
  }

  function ensureRecapDialog() {
    let dlg = document.getElementById('recap-dlg');
    if (dlg) return dlg;
    dlg = document.createElement('dialog');
    dlg.id = 'recap-dlg';
    dlg.className = 'dir-dialog';
    dlg.innerHTML =
      '<div class="dir-dlg-head">' +
        '<div><span class="menu-caption">Solo Realms AI</span><h3 class="font-book dir-dlg-title">В предыдущей серии…</h3></div>' +
        '<button type="button" class="icon-button" data-close-recap aria-label="Закрыть">✕</button>' +
      '</div>' +
      '<div id="recap-dlg-body" class="dir-dlg-body font-book"></div>' +
      '<div class="dir-dlg-actions">' +
        '<button type="button" id="recap-refresh-btn" class="btn-secondary">↻ Обновить пересказ</button>' +
        '<button type="button" class="btn-primary" data-close-recap>Продолжить игру</button>' +
      '</div>';
    document.body.appendChild(dlg);
    dlg.querySelectorAll('[data-close-recap]').forEach((b) => {
      b.addEventListener('click', () => dlg.close());
    });
    const refBtn = dlg.querySelector('#recap-refresh-btn');
    if (refBtn) {
      refBtn.addEventListener('click', () => openRecap(true));
    }
    return dlg;
  }

  function ensureChronicleDialog() {
    let dlg = document.getElementById('chronicle-dlg');
    if (dlg) return dlg;
    dlg = document.createElement('dialog');
    dlg.id = 'chronicle-dlg';
    dlg.className = 'dir-dialog';
    dlg.innerHTML =
      '<div class="dir-dlg-head">' +
        '<div><span class="menu-caption">Экспорт без спойлеров</span><h3 class="font-book dir-dlg-title">Книга Хроники</h3></div>' +
        '<button type="button" class="icon-button" data-close-chronicle aria-label="Закрыть">✕</button>' +
      '</div>' +
      '<p class="dir-dlg-desc muted">Скачайте оформленную летопись приключения с портретом героя, встреченными NPC, квестами и ходами. Файлы полностью автономны и безопасны для отправки друзьям.</p>' +
      '<div class="dir-chronicle-btns">' +
        '<a id="chronicle-dl-pdf" class="btn-primary dir-dl-link" target="_blank" rel="noopener">↓ Скачать PDF-книгу</a>' +
        '<a id="chronicle-dl-html" class="btn-secondary dir-dl-link" target="_blank" rel="noopener">↓ Скачать HTML-свиток</a>' +
      '</div>';
    document.body.appendChild(dlg);
    dlg.querySelectorAll('[data-close-chronicle]').forEach((b) => {
      b.addEventListener('click', () => dlg.close());
    });
    return dlg;
  }

  function openChronicleDialog() {
    if (!lastCampaignId) return;
    const dlg = ensureChronicleDialog();
    const pdf = dlg.querySelector('#chronicle-dl-pdf');
    const htm = dlg.querySelector('#chronicle-dl-html');
    if (pdf) pdf.href = '/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/chronicle/export?format=pdf';
    if (htm) htm.href = '/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/chronicle/export?format=html';
    if (typeof dlg.showModal === 'function') dlg.showModal();
  }

  async function openRecap(force) {
    if (!lastCampaignId) return;
    const dlg = ensureRecapDialog();
    const body = dlg.querySelector('#recap-dlg-body');
    const refBtn = dlg.querySelector('#recap-refresh-btn');
    if (body) body.innerHTML = '<p class="muted">Мастер перелистывает летопись…</p>';
    if (refBtn) refBtn.disabled = true;
    if (!dlg.open && typeof dlg.showModal === 'function') dlg.showModal();
    try {
      const data = await apiJson(
        '/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/recap',
        'POST',
        { force: Boolean(force) }
      );
      const sc = data.scene || {};
      const meta = [sc.location, data.turn_count ? (data.turn_count + ' ход.') : ''].filter(Boolean).join(' · ');
      if (body) {
        body.innerHTML =
          (meta ? `<p class="dir-recap-meta muted">${esc(meta)}</p>` : '') +
          `<p class="dir-recap-text">${esc(data.text || 'Приключение только начинается.')}</p>`;
      }
    } catch (e) {
      if (body) body.innerHTML = `<p class="muted">${esc(e.message)}</p>`;
    } finally {
      if (refBtn) refBtn.disabled = false;
    }
  }

  async function triggerBackdropGen(force) {
    if (!lastCampaignId) return;
    if (!window.confirm('Создать ИИ-иллюстрацию сцены? Это платный запрос (~7–15 ₽).')) return;
    const btn = document.getElementById('dir-gen-bg-btn');
    if (btn) { btn.disabled = true; btn.textContent = '…'; }
    try {
      const res = await apiJson(
        '/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/director/backdrop',
        'POST',
        { force: Boolean(force) }
      );
      if (res && res.url) {
        toast(res.cached ? 'Подтянут сохранённый арт сцены' : 'Иллюстрация сцены создана');
        await refresh(lastCampaignId);
      } else {
        toast('Генерация временно недоступна (проверьте ключ RouterAI).');
      }
    } catch (e) {
      toast(e.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Арт сцены'; }
    }
  }

  async function triggerNpcPortrait(npcId, btn) {
    if (!lastCampaignId || !npcId) return;
    if (!window.confirm('Создать ИИ-портрет этого NPC? Это платный запрос (~7–15 ₽).')) return;
    if (btn) { btn.disabled = true; btn.textContent = '…'; }
    try {
      const res = await apiJson(
        '/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/director/npc/' + encodeURIComponent(npcId) + '/portrait',
        'POST',
        { force: true }
      );
      if (res && res.url) {
        toast('Портрет NPC готов');
        await refresh(lastCampaignId);
        if (typeof window.soloRefreshJournal === 'function') window.soloRefreshJournal();
      } else {
        toast('Не удалось создать портрет NPC.');
      }
    } catch (e) {
      toast(e.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = 'Портрет'; }
    }
  }

  function renderBanner(data) {
    const banner = ensureBannerMount();
    if (!banner) return;
    const shell = document.getElementById('director-banner-shell');
    if (!data || !data.scene) {
      banner.hidden = true;
      if (shell) shell.hidden = true;
      return;
    }
    if (shell) shell.hidden = false;
    const sc = data.scene;
    const bgUrl = safeImgUrl(sc.backdrop_url);
    const metaParts = [sc.mood_label, sc.time_of_day, sc.weather].filter(Boolean);
    const hereNpcs = (data.npcs || []).filter((n) => n.here).slice(0, 4);
    const offer = data.milestone_offer;
    const compReact = data.companion_react;

    const npcChips = hereNpcs.map((n) => {
      const pUrl = safeImgUrl(n.portrait_url);
      const cls = relationClass(n.relation);
      return (
        `<span class="dir-npc-chip ${cls}" title="${esc(n.name + ': ' + n.attitude + ' (' + (n.relation >= 0 ? '+' : '') + n.relation + ')')}">` +
          (pUrl ? `<img class="dir-npc-chip-img" src="${esc(pUrl)}" alt="" />` : `<span class="dir-npc-chip-dot">${esc((n.name || '?')[0].toUpperCase())}</span>`) +
          `<span class="dir-npc-chip-name">${esc(n.name)}</span>` +
          `<span class="dir-npc-chip-rel tabular-nums">${n.relation >= 0 ? '+' : ''}${esc(n.relation)}</span>` +
        `</span>`
      );
    }).join('');

    const compHtml = (compReact && compReact.text && (data.companions || []).length)
      ? `<div class="dir-comp-whisper"><strong>${esc(compReact.name)}:</strong> «${esc(compReact.text)}»</div>`
      : '';

    const msHtml = offer
      ? `<div class="dir-ms-banner"><span>Веха достигнута — доступен <strong>${esc(offer.target_level)} уровень</strong>!</span><button type="button" id="dir-open-levelup" class="btn-primary dir-mini-btn">Повысить</button></div>`
      : '';

    banner.hidden = false;
    banner.innerHTML =
      (bgUrl ? `<img class="dir-banner-bg" src="${esc(bgUrl)}" alt="" />` : '') +
      `<div class="dir-banner-scrim"></div>` +
      `<div class="dir-banner-content">` +
        `<div class="dir-banner-top">` +
          `<div class="dir-banner-info">` +
            `<div class="dir-banner-loc font-book">${esc(sc.location || 'Сцена')}${sc.in_combat ? ' <span class="dir-combat-tag">БОЙ</span>' : ''}</div>` +
            `<div class="dir-banner-meta">${esc(metaParts.join(' · ') || 'мирная сцена')}</div>` +
          `</div>` +
          `<div class="dir-banner-actions">` +
            (sc.turn_count >= 2 ? `<button type="button" id="dir-recap-btn" class="dir-pill-btn" title="В предыдущей серии">Пересказ</button>` : '') +
            `<button type="button" id="dir-gen-bg-btn" class="dir-pill-btn" title="Создать или обновить иллюстрацию локации">Арт сцены</button>` +
            `<button type="button" id="dir-chronicle-btn" class="dir-pill-btn" title="Скачать Книгу Хроники (PDF / HTML)">Хроника</button>` +
          `</div>` +
        `</div>` +
        (npcChips ? `<div class="dir-npc-row">${npcChips}</div>` : '') +
        compHtml +
        msHtml +
      `</div>`;

    const recapBtn = document.getElementById('dir-recap-btn');
    if (recapBtn) recapBtn.addEventListener('click', () => openRecap(false));
    const bgBtn = document.getElementById('dir-gen-bg-btn');
    if (bgBtn) bgBtn.addEventListener('click', () => triggerBackdropGen(Boolean(bgUrl)));
    const chBtn = document.getElementById('dir-chronicle-btn');
    if (chBtn) chBtn.addEventListener('click', openChronicleDialog);
    const luBtn = document.getElementById('dir-open-levelup');
    if (luBtn) {
      luBtn.addEventListener('click', () => {
        const trigger = document.getElementById('btn-sheet-levelup') || document.getElementById('btn-level-up');
        if (trigger) trigger.click();
        else toast('Откройте вкладку «Персонаж» и нажмите «Повысить уровень».');
      });
    }
  }

  function showChanges(changes) {
    const bar = ensureChangeBarMount();
    if (!bar) return;
    if (!Array.isArray(changes) || !changes.length) return;
    bar.innerHTML = changes.slice(0, 5).map((ch) => {
      const t = String(ch.type || 'info');
      return `<span class="dir-change-chip is-${esc(t)}">${esc(ch.label || '')}</span>`;
    }).join('');
    bar.hidden = false;
    clearTimeout(bar._hideT);
    bar._hideT = setTimeout(() => { bar.hidden = true; }, 7500);
  }

  function enhanceJournalContainer(box, data) {
    if (!box || !data) return;
    const old = box.querySelector('.dir-journal-extra');
    if (old) old.remove();

    const dir = data.director || lastDirector;
    if (!dir) return;

    const wrap = document.createElement('div');
    wrap.className = 'dir-journal-extra';

    // 1. Acts Progress
    const acts = dir.acts_progress || [];
    const actsHtml = acts.length
      ? `<div class="sj-section"><div class="sj-sec-head"><span class="menu-caption">Главы истории</span></div>` +
        `<ul class="dir-acts-list">` +
        acts.map((a) => `<li class="dir-act-item is-${esc(a.status)}"><span class="dir-act-dot"></span><span>${esc(a.title)}</span></li>`).join('') +
        `</ul></div>`
      : '';

    // 2. NPC Cards with portraits & relation bars
    const npcs = dir.npcs || [];
    const npcsHtml = npcs.length
      ? `<div class="sj-section"><div class="sj-sec-head"><span class="menu-caption">Персонажи и отношения (${npcs.length})</span></div>` +
        npcs.map((n) => {
          const pUrl = safeImgUrl(n.portrait_url);
          const pct = Math.max(0, Math.min(100, Math.round((Number(n.relation || 0) + 100) / 2)));
          const cls = relationClass(n.relation);
          const facts = (n.facts || []).slice(-3);
          return (
            `<div class="dir-npc-card">` +
              `<div class="dir-npc-card-top">` +
                (pUrl
                  ? `<img class="dir-npc-ava" src="${esc(pUrl)}" alt="${esc(n.name)}" />`
                  : `<div class="dir-npc-ava dir-npc-ava-ph">${esc((n.name || '?')[0].toUpperCase())}</div>`) +
                `<div class="dir-npc-card-meta">` +
                  `<div class="dir-npc-card-name"><strong>${esc(n.name)}</strong>${n.here ? '<span class="sj-badge-here">рядом</span>' : ''}</div>` +
                  `<div class="muted dir-npc-sub">${esc([n.role, n.status, n.attitude].filter(Boolean).join(' · '))}</div>` +
                  `<div class="dir-rel-track" title="Отношение: ${esc(n.relation)}"><div class="dir-rel-fill ${cls}" data-pct="${pct}"></div></div>` +
                `</div>` +
                `<button type="button" class="play-micro-btn dir-npc-port-btn" data-npc-id="${esc(n.id)}">Портрет</button>` +
              `</div>` +
              (n.last_reason ? `<div class="dir-npc-reason muted">${esc(n.last_reason)}</div>` : '') +
              (facts.length ? `<ul class="dir-npc-facts">${facts.map((f) => `<li>${esc(f)}</li>`).join('')}</ul>` : '') +
            `</div>`
          );
        }).join('') +
        `</div>`
      : '';

    // 3. Companion card with tactic switcher
    const comps = dir.companions || [];
    const compHtml = comps.length
      ? `<div class="sj-section"><div class="sj-sec-head"><span class="menu-caption">Спутник в отряде</span></div>` +
        comps.map((c) => {
          const pUrl = safeImgUrl(c.portrait_url);
          const curTac = c.tactic || 'support';
          const btns = ['aggressive', 'defensive', 'support'].map((t) =>
            `<button type="button" class="dir-tac-btn${curTac === t ? ' is-active' : ''}" data-comp-id="${esc(c.id)}" data-tactic="${t}">${esc(TACTIC_LABELS[t])}</button>`
          ).join('');
          return (
            `<div class="dir-comp-card">` +
              `<div class="dir-comp-top">` +
                (pUrl ? `<img class="dir-npc-ava" src="${esc(pUrl)}" alt="" />` : `<div class="dir-npc-ava dir-npc-ava-ph">${esc((c.name || 'С')[0].toUpperCase())}</div>`) +
                `<div><strong>${esc(c.name)}</strong><div class="muted dir-npc-sub">♥ ${esc(c.hp_current ?? '—')}/${esc(c.hp_max ?? '—')}${c.ac != null ? ' · КД ' + esc(c.ac) : ''}</div></div>` +
              `</div>` +
              `<div class="dir-tac-row">${btns}</div>` +
            `</div>`
          );
        }).join('') +
        `</div>`
      : '';

    // 4. Long-term public memories
    const mems = dir.memories || [];
    const memHtml = mems.length
      ? `<div class="sj-section"><div class="sj-sec-head"><span class="menu-caption">Память мира (${mems.length})</span></div>` +
        `<ul class="dir-mem-list">${mems.map((m) => `<li>${esc(m.content)}</li>`).join('')}</ul></div>`
      : '';

    // 5. Director controls (optional ambient toggle + volume + chronicle exports; zero auto image gen)
    const ambState = window.SoloAmbient ? window.SoloAmbient.getState() : { ambientOn: false, volume: 0.25 };
    const volPct = Math.round((Number(ambState.volume ?? 0.25)) * 100);
    const ctrlHtml =
      `<div class="sj-section dir-controls">` +
        `<div class="sj-sec-head"><span class="menu-caption">Атмосфера и хроника</span></div>` +
        `<label class="check-row dir-check"><input id="dir-amb-on-chk" type="checkbox"${ambState.ambientOn ? ' checked' : ''} /><span>Фоновый эмбиент сцены (тихий)</span></label>` +
        `<div class="dir-vol-row"><label class="muted" for="dir-amb-vol">Громкость</label><input id="dir-amb-vol" type="range" min="0" max="100" step="5" value="${volPct}" /><span id="dir-amb-vol-lbl" class="tabular-nums muted">${volPct}%</span></div>` +
        `<div class="dir-export-row">` +
          `<button type="button" id="dir-j-recap" class="btn-secondary dir-mini-btn">Пересказ</button>` +
          `<button type="button" id="dir-j-chronicle" class="btn-secondary dir-mini-btn">Книга Хроники</button>` +
        `</div>` +
      `</div>`;

    wrap.innerHTML = actsHtml + compHtml + npcsHtml + memHtml + ctrlHtml;
    box.appendChild(wrap);

    // Apply relation bar width classes without inline style attributes (CSP-clean)
    wrap.querySelectorAll('.dir-rel-fill').forEach((el) => {
      const p = Math.round((Number(el.dataset.pct) || 50) / 10) * 10;
      el.classList.add('w-' + Math.max(0, Math.min(100, p)));
    });

    wrap.querySelectorAll('.dir-npc-port-btn').forEach((btn) => {
      btn.addEventListener('click', () => triggerNpcPortrait(btn.dataset.npcId, btn));
    });

    wrap.querySelectorAll('.dir-tac-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (!lastCampaignId) return;
        try {
          await apiJson(
            '/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/director/companion/' + encodeURIComponent(btn.dataset.compId) + '/tactic',
            'POST',
            { tactic: btn.dataset.tactic }
          );
          toast('Тактика спутника: ' + (TACTIC_LABELS[btn.dataset.tactic] || btn.dataset.tactic));
          await refresh(lastCampaignId);
          if (typeof window.soloRefreshJournal === 'function') window.soloRefreshJournal();
        } catch (e) {
          toast(e.message);
        }
      });
    });

    const ambChk = wrap.querySelector('#dir-amb-on-chk');
    if (ambChk) {
      ambChk.addEventListener('change', () => {
        if (window.SoloAmbient) window.SoloAmbient.setAmbientOptIn(ambChk.checked);
        toast(ambChk.checked ? 'Фоновый эмбиент включён' : 'Фоновый эмбиент выключен');
      });
    }

    const volRange = wrap.querySelector('#dir-amb-vol');
    const volLbl = wrap.querySelector('#dir-amb-vol-lbl');
    if (volRange) {
      volRange.addEventListener('input', () => {
        const v = Number(volRange.value) / 100;
        if (volLbl) volLbl.textContent = volRange.value + '%';
        if (window.SoloAmbient) window.SoloAmbient.setVolume(v);
      });
      volRange.addEventListener('change', async () => {
        if (!lastCampaignId) return;
        const v = Number(volRange.value) / 100;
        try {
          await apiJson('/api/campaigns/' + encodeURIComponent(lastCampaignId) + '/director/settings', 'POST', { ambient_volume: v });
        } catch (_e) {}
      });
    }

    const jr = wrap.querySelector('#dir-j-recap');
    if (jr) jr.addEventListener('click', () => openRecap(false));
    const jc = wrap.querySelector('#dir-j-chronicle');
    if (jc) jc.addEventListener('click', openChronicleDialog);
  }

  function applyAmbient(data) {
    if (!window.SoloAmbient || !data || !data.scene) return;
    if (data.settings && typeof data.settings.ambient_volume === 'number') {
      const saved = localStorage.getItem('solo-ambient-vol');
      if (saved === null) window.SoloAmbient.setVolume(data.settings.ambient_volume);
    }
    window.SoloAmbient.setMood(data.scene.mood || 'town');
  }

  async function refresh(campaignId, opts) {
    const cid = campaignId || lastCampaignId;
    if (!cid) return null;
    lastCampaignId = cid;
    try {
      const data = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/director', 'GET');
      lastDirector = data;
      renderBanner(data);
      applyAmbient(data);
      if (opts && Array.isArray(opts.changes) && opts.changes.length) {
        showChanges(opts.changes);
      }
      // Gentle one-time recap prompt on returning to a campaign with >=3 turns
      if (opts && opts.onOpen && data.scene && data.scene.turn_count >= 3 && !recapShownForCampaign.has(cid)) {
        recapShownForCampaign.add(cid);
        // Subtle banner pulse only — do not force modal over user's first glance
      }
      return data;
    } catch (_e) {
      return null;
    }
  }

  window.SoloDirectorUI = {
    refresh,
    showChanges,
    enhanceJournal: enhanceJournalContainer,
    openRecap,
    openChronicle: openChronicleDialog,
    getData: () => lastDirector,
  };
})();
