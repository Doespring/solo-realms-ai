/* Solo Realms AI v2 — полная интеграция макета solo_realms_ai.html с реальным API.
   100% CSP-clean, локальные ресурсы, 3D-SVG d20, BG3-конструктор, Web Audio звук,
   прогресс разбора PDF-книг, реальные команды движка (бой / отдых) и спутники. */
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);

  /* ── 1. Состояние приложения ────────────────────────────────────────────── */
  const state = {
    view: 'welcome',
    theme: localStorage.getItem('solo-theme') === 'light' ? 'light' : 'dark',
    effects: localStorage.getItem('solo-effects') !== 'off',
    showRolls: localStorage.getItem('solo-show-rolls') !== 'off',
    sound: localStorage.getItem('solo-sound') !== 'off',
    campaigns: [],
    campaignId: localStorage.getItem('solo-campaign') || null,
    campaign: null,
    screen: null,
    busy: false,
    sceneSheetVisible: localStorage.getItem('solo-sheet-visible') !== 'off',
    headerVisible: localStorage.getItem('solo-header-visible') !== 'off',
    prep: (() => { try { return JSON.parse(localStorage.getItem('solo-v2-prep') || 'null') || { draftId: null, files: [], title: '', description: '' }; } catch (e) { return { draftId: null, files: [], title: '', description: '' }; } })(),
    wizard: {
      stepIdx: 0,
      gender: 'm',
      contract: null,
      answers: {},
      draft: {
        name: '',
        species_base: 'human',
        species_slug: 'human',
        class_slug: 'fighter',
        subclass_slug: null,
        background_slug: 'soldier',
        level: 1,
        ability_score_method: 'point_buy',
        ability_scores: { strength: 15, dexterity: 13, constitution: 14, intelligence: 8, wisdom: 12, charisma: 10 },
        selected_choices: [],
        choices: {},
        equipment_kits: {},
        kit_picks: {},
        prepared_spells: [],
        backstory: '',
      },
    },
  };

  /* ── 2. Тактильный звук стола (Web Audio API) ───────────────────────────── */
  let audioCtx = null;
  function getAudio() {
    if (!state.sound) return null;
    const Ctor = window.AudioContext || window.webkitAudioContext;
    if (!Ctor) return null;
    if (!audioCtx) audioCtx = new Ctor();
    if (audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});
    return audioCtx;
  }
  function tone(ac, freq, off, dur, gainVal, type) {
    const now = ac.currentTime + off;
    const osc = ac.createOscillator(), g = ac.createGain();
    osc.type = type || 'triangle';
    osc.frequency.setValueAtTime(freq, now);
    g.gain.setValueAtTime(0.0001, now);
    g.gain.exponentialRampToValueAtTime(gainVal, now + 0.012);
    g.gain.exponentialRampToValueAtTime(0.0001, now + dur);
    osc.connect(g); g.connect(ac.destination);
    osc.start(now); osc.stop(now + dur + 0.02);
  }
  window.soloSound = {
    playRoll() {
      const ac = getAudio(); if (!ac) return;
      // Tactile wooden/bone dice tumble synthesized via filtered short noise bursts
      const hits = [[0, 1450, 0.028, 0.14], [0.055, 1850, 0.024, 0.11], [0.115, 1320, 0.03, 0.10], [0.19, 1680, 0.022, 0.08], [0.28, 1200, 0.035, 0.06]];
      for (const [delay, freq, dur, vol] of hits) {
        const len = Math.max(64, Math.floor(ac.sampleRate * dur));
        const buf = ac.createBuffer(1, len, ac.sampleRate);
        const data = buf.getChannelData(0);
        for (let i = 0; i < len; i++) {
          data[i] = (Math.random() * 2 - 1) * Math.exp(-i / (len * 0.28));
        }
        const src = ac.createBufferSource();
        src.buffer = buf;
        const filt = ac.createBiquadFilter();
        filt.type = 'bandpass';
        filt.frequency.value = freq;
        filt.Q.value = 2.4;
        const g = ac.createGain();
        g.gain.setValueAtTime(vol, ac.currentTime + delay);
        src.connect(filt); filt.connect(g); g.connect(ac.destination);
        src.start(ac.currentTime + delay);
      }
    },
    playCrit() {
      const ac = getAudio(); if (!ac) return;
      this.playRoll();
      tone(ac, 523.25, 0.28, 0.22, 0.07, 'sine');
      tone(ac, 659.25, 0.36, 0.24, 0.07, 'sine');
      tone(ac, 783.99, 0.44, 0.36, 0.08, 'sine');
    },
    playFumble() {
      const ac = getAudio(); if (!ac) return;
      this.playRoll();
      tone(ac, 155, 0.28, 0.24, 0.08, 'sawtooth');
      tone(ac, 118, 0.42, 0.32, 0.07, 'triangle');
    },
    playMasterReply() {
      const ac = getAudio(); if (!ac) return;
      tone(ac, 440, 0, 0.14, 0.03, 'sine');
      tone(ac, 554.37, 0.07, 0.18, 0.025, 'sine');
    },
  };

  /* ── 3. API-клиент и уведомления ────────────────────────────────────────── */
  let toastTimer = null;
  function humanizeEngineMsg(msg) {
    const s = String(msg || '');
    const idx = s.indexOf('advancement choices still owed:');
    if (idx === -1) return s;
    const body = s.slice(idx + 'advancement choices still owed:'.length).trim();
    const kinds = { skill: 'навык', feature: 'умение/черту', feat: 'черту', increase: 'прибавку +2/+1', asi: 'улучшение характеристик', tool: 'инструмент', language: 'язык', expertise: 'компетентность', invocation: 'воззвание' };
    const parts = body.split(';').map((chunk) => {
      const mm = chunk.trim().match(/^([a-z_]+)\s+x(\d+)\s+at\s+(class|species|background)(?::|\b)/i);
      if (!mm) return chunk.trim();
      const what = kinds[mm[1].toLowerCase()] || mm[1];
      const where = mm[3].toLowerCase() === 'class' ? 'класс' : mm[3].toLowerCase() === 'species' ? 'вид' : 'предыстория';
      return `${mm[2]} × ${what} (${where})`;
    }).filter(Boolean);
    return parts.length ? 'Осталось выбрать (шаг 5 «Навыки и умения»): ' + parts.join(', ') + '.' : s;
  }

  function showToast(text) {
    text = humanizeEngineMsg(text);
    const box = $('app-toast');
    if (!box) return;
    box.textContent = text;
    box.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { box.hidden = true; }, 5500);
  }

  async function api(path, body, method) {
    const opts = {
      method: method || (body !== undefined ? 'POST' : 'GET'),
      credentials: 'same-origin',
      headers: {},
    };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch('/api' + path, opts);
    if (res.status === 401) {
      window.location.href = '/auth/login';
      throw new Error('Требуется вход в аккаунт.');
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = (data && (data.message || (data.detail && (typeof data.detail === 'string' ? data.detail : data.detail.message)))) || ('Ошибка сервера (' + res.status + ')');
      throw new Error(msg);
    }
    return data;
  }

  function esc(v) {
    return String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  /* ── 4. Тема, звук, анимации, мобильное меню ────────────────────────────── */
  function applyTheme(t) {
    state.theme = t === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', state.theme);
    localStorage.setItem('solo-theme', state.theme);
    if ($('set-theme-select')) $('set-theme-select').value = state.theme;
    if ($('mobile-theme-row')) $('mobile-theme-row').textContent = state.theme === 'dark' ? 'Оформление: тёмное' : 'Оформление: светлое';
  }

  function applyEffects(on) {
    state.effects = Boolean(on);
    document.body.classList.toggle('effects', state.effects);
    localStorage.setItem('solo-effects', state.effects ? 'on' : 'off');
    if ($('set-animations')) $('set-animations').checked = state.effects;
    if (state.view === 'play' && state.campaign) renderPlayScreen(false);
  }

  function applyShowRolls(on) {
    state.showRolls = Boolean(on);
    localStorage.setItem('solo-show-rolls', state.showRolls ? 'on' : 'off');
    if ($('set-show-rolls')) $('set-show-rolls').checked = state.showRolls;
    if (state.view === 'play' && state.campaign) renderPlayScreen(false);
  }

  function applySound(on) {
    state.sound = Boolean(on);
    localStorage.setItem('solo-sound', state.sound ? 'on' : 'off');
    const b = $('header-sound-btn');
    if (b) {
      b.setAttribute('aria-pressed', String(state.sound));
      b.textContent = state.sound ? '♪' : '✕';
      b.title = state.sound ? 'Звук стола включён' : 'Звук стола выключен';
    }
    if ($('mobile-sound-row')) $('mobile-sound-row').textContent = state.sound ? '♪ Звук стола: включён' : '✕ Звук стола: выключен';
    if ($('set-sound')) $('set-sound').checked = state.sound;
    if (window.SoloAmbient) window.SoloAmbient.setEnabled(state.sound);
  }

  function setMobileMenu(open) {
    document.body.classList.toggle('mobile-menu-open', open);
    const btn = $('mobile-burger-btn');
    if (btn) btn.setAttribute('aria-expanded', String(open));
  }

  /* ── 5. Навигация между 6 экранами ──────────────────────────────────────── */
  function updateNavigation(viewId) {
    const isSetup = viewId === 'preparation' || viewId === 'wizard';
    const isPlay = viewId === 'play';
    document.body.classList.toggle('play-mode', isPlay);

    $('journey-bar').hidden = !(isSetup || isPlay);
    $('setup-navigation').hidden = !isSetup;
    $('play-navigation').hidden = !isPlay;
    $('drawer-campaign-tools').hidden = !isPlay;
    $('header-vitals').hidden = !isPlay;

    const mobilePlay = isPlay && window.innerWidth <= 999;
    $('header-brand').hidden = mobilePlay;
    $('mobile-play-title').hidden = !mobilePlay;

    $('journey-eyebrow').textContent = isPlay ? 'Текущее приключение' : 'Новое приключение';
    $('journey-title').textContent = isPlay
      ? ((state.campaign && state.campaign.name) || 'Приключение')
      : viewId === 'wizard' ? 'Кто станет героем этой истории?' : 'Подготовьте мир вашей истории';

    document.querySelectorAll('[data-step]').forEach((b) => {
      if (b.dataset.step === viewId) b.setAttribute('aria-current', 'step');
      else b.removeAttribute('aria-current');
    });

    document.querySelectorAll('[data-global]').forEach((b) => {
      const active = b.dataset.global === viewId;
      b.classList.toggle('is-current', active);
    });
  }

  function navigate(viewId, opts = {}) {
    setMobileMenu(false);
    document.querySelectorAll('.nav-dropdown[open]').forEach((d) => { d.open = false; });
    state.view = viewId;
    document.querySelectorAll('.app-view').forEach((sec) => {
      sec.classList.toggle('active', sec.id === 'view-' + viewId);
    });
    updateNavigation(viewId);
    if (viewId === 'welcome') loadCampaigns();
    if (viewId === 'wizard') syncWizardContract();
    if (viewId === 'play') openActiveCampaign();
    if (viewId !== 'play' && window.SoloAmbient) window.SoloAmbient.stop();
    if (viewId === 'settings') {
      if (opts.tab) activateSettingsTab(opts.tab);
      syncSettingsScreen();
    }
    if (viewId === 'about' && opts.anchor) {
      const target = $(opts.anchor);
      if (target) setTimeout(() => target.scrollIntoView({ behavior: 'smooth' }), 60);
    }
  }

  /* ── 6. Главная: загрузка реальных кампаний ─────────────────────────────── */
  async function loadCampaigns() {
    try {
      const rows = await api('/campaigns');
      state.campaigns = Array.isArray(rows) ? rows : [];
      const active = state.campaigns.find((c) => c.id === state.campaignId) || state.campaigns[0] || null;
      if (active) {
        state.campaignId = active.id;
        localStorage.setItem('solo-campaign', active.id);
        $('welcome-continue-wrap').hidden = false;
        $('welcome-continue-title').textContent = active.name || 'Без названия';
        $('welcome-continue-meta').textContent = (active.hero_name ? active.hero_name + ' · ' : '') + 'ход ' + (active.turn ?? 0);
      } else {
        $('welcome-continue-wrap').hidden = true;
      }

      const list = $('welcome-campaigns');
      list.replaceChildren();
      if (state.campaigns.length >= 1) {
        const cap = document.createElement('p');
        cap.className = 'menu-caption';
        cap.textContent = 'Ваши кампании (' + state.campaigns.length + ')';
        list.append(cap);
        for (const c of state.campaigns.slice(0, 12)) {
          const wrap = document.createElement('div');
          wrap.className = 'campaign-row-wrap';
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'campaign-row';
          btn.innerHTML = `<div><b>${esc(c.name || 'Кампания')}</b><small>${esc(c.hero_name || '')}${c.hero_name ? ' · ' : ''}ход ${c.turn ?? 0}</small></div><span aria-hidden="true">→</span>`;
          btn.addEventListener('click', () => {
            state.campaignId = c.id;
            localStorage.setItem('solo-campaign', c.id);
            navigate('play');
          });
          const del = document.createElement('button');
          del.type = 'button';
          del.className = 'campaign-del-btn';
          del.title = 'Удалить кампанию';
          del.setAttribute('aria-label', 'Удалить кампанию ' + (c.name || ''));
          del.textContent = '✕';
          del.addEventListener('click', async (ev) => {
            ev.stopPropagation();
            if (!window.confirm(`Удалить кампанию «${c.name || 'Кампания'}» вместе с её историей?`)) return;
            del.disabled = true;
            try {
              const r = await fetch('/api/campaigns/' + encodeURIComponent(c.id), { method: 'DELETE', credentials: 'same-origin' });
              if (!r.ok) throw new Error('Не удалось удалить кампанию.');
              if (state.campaignId === c.id) {
                state.campaignId = null;
                localStorage.removeItem('solo-campaign');
              }
              showToast('Кампания удалена.');
              await loadCampaigns();
            } catch (err) {
              showToast(String(err.message || err));
              del.disabled = false;
            }
          });
          wrap.append(btn, del);
          list.append(wrap);
        }
      }
    } catch (e) {
      showToast(e.message);
    }
  }

  /* ── 7. Подготовка мира + реальный прогресс разбора PDF-книг ────────────── */
  document.querySelectorAll('[data-prep-preset]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const k = btn.dataset.prepPreset;
      if (k === 'pines') {
        $('prep-title').value = 'Тайна трёх сосен';
        $('prep-description').value = 'Гонец трактирщицы Ирины пропал по дороге к Старой башне у реки. Нужны проверки следов, переговоры со стражем и исследование закрытой башни.';
      } else if (k === 'caravan') {
        $('prep-title').value = 'Северный караван';
        $('prep-description').value = 'На перевале Ледяного Клыка пропал обоз с серебром и рунами. Герой начинает на заставе «Белый камень», где начальник стражи просит осмотреть следы у ущелья.';
      } else {
        $('prep-title').value = 'Новое приключение';
        $('prep-description').value = '';
      }
      showToast('Шаблон подставлен.');
    });
  });

  async function pollBookJob(jobId, statusEl, barWrap, barFill) {
    if (barWrap) barWrap.hidden = false;
    const started = Date.now();
    for (;;) {
      const job = await api('/adventure/jobs/' + jobId);
      const done = Number(job.done || 0), total = Number(job.total || 0);
      if (total > 0 && barFill) {
        barFill.value = Math.min(100, Math.round((done / total) * 100));
      }
      if (job.status === 'complete') {
        if (barFill) barFill.value = 100;
        return job;
      }
      if (job.status === 'failed' || job.status === 'cancelled') {
        throw new Error(job.message || 'Книга не прочитана.');
      }
      statusEl.textContent = `Читаю книгу: ${done} из ${total || '?'} страниц…`;
      if (Date.now() - started > 3600000) throw new Error('Чтение книги не завершилось вовремя.');
      await new Promise((r) => setTimeout(r, 700));
    }
  }

  function renderPrepFiles() {
    const box = $('prep-files-list');
    if (!box) return;
    box.replaceChildren();
    for (const f of state.prep.files) {
      const row = document.createElement('div');
      row.className = 'prep-file-row';
      row.innerHTML = `<div><strong>${esc(f.name)}</strong> <span class="muted">· стр. ${esc(f.pages)}</span></div>`;
      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'icon-button';
      del.setAttribute('aria-label', 'Удалить файл ' + f.name);
      del.title = 'Удалить файл';
      del.textContent = '✕';
      del.addEventListener('click', async () => {
        if (state.prep.draftId && f.sourceId) {
          await api('/preparation/drafts/' + state.prep.draftId + '/sources/' + encodeURIComponent(f.sourceId) + '/exclude', {}).catch(() => {});
        }
        state.prep.files = state.prep.files.filter((x) => x.id !== f.id);
        if (!state.prep.files.length) {
          state.prep = { draftId: null, files: [], title: '', description: '' };
      localStorage.removeItem('solo-v2-prep');
          if ($('prep-book-progress')) $('prep-book-progress').hidden = true;
          if ($('prep-file-status')) $('prep-file-status').textContent = '';
          if ($('prep-file-input')) $('prep-file-input').value = '';
        }
        try { localStorage.setItem('solo-v2-prep', JSON.stringify(state.prep)); } catch (e) {}
        renderPrepFiles();

  (async function validateCachedPrepDraft() {
    if (!state.prep || !state.prep.draftId) return;
    try {
      const r = await fetch('/api/preparation/drafts/' + encodeURIComponent(state.prep.draftId), { credentials: 'same-origin' });
      if (r.status === 404) {
        state.prep = { draftId: null, files: [], title: '', description: '' };
        localStorage.removeItem('solo-v2-prep');
        renderPrepFiles();
      }
    } catch (e) {}
  })();

        showToast('Файл «' + f.name + '» убран.');
      });
      row.append(del);
      box.append(row);
    }
  }

  $('prep-file-input').addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const statusEl = $('prep-file-status');
    const barWrap = $('prep-book-progress');
    const barFill = $('prep-book-bar');
    statusEl.textContent = 'Загружаю «' + file.name + '»…';
    if (barFill) barFill.value = 10;
    try {
      if (!state.prep.draftId) {
        const created = await api('/preparation/drafts', {});
        state.prep.draftId = created.id;
      }
      let fd = new FormData();
      fd.append('file', file);
      let res = await fetch('/api/preparation/drafts/' + state.prep.draftId + '/sources', { method: 'POST', body: fd, credentials: 'same-origin' });
      if (res.status === 404) {
        state.prep = { draftId: null, files: [], title: '', description: '' };
        localStorage.removeItem('solo-v2-prep');
        const created = await api('/preparation/drafts', {});
        state.prep.draftId = created.id;
        fd = new FormData();
        fd.append('file', file);
        res = await fetch('/api/preparation/drafts/' + state.prep.draftId + '/sources', { method: 'POST', body: fd, credentials: 'same-origin' });
      }
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error((typeof data.detail === 'string' ? data.detail : (data.message || 'Файл не прочитан.')));

      let pages = (data.quality && data.quality.pages) || '?';
      if (data.path === 'library' && data.job) {
        const job = await pollBookJob(data.job, statusEl, barWrap, barFill);
        pages = job.done || job.total || pages;
        const world = await api('/preparation/drafts/' + state.prep.draftId + '/world', {}).catch(() => null);
        statusEl.textContent = world && world.bound
          ? `Книга разобрана (${pages} стр.): глава «${world.title}» привязана к герою.`
          : `Книга прочитана (${pages} стр.).`;
      } else {
        if (barWrap) barWrap.hidden = true;
        statusEl.textContent = `Файл принят (${pages} стр.).`;
      }

      const srcList = Array.isArray(data.sources) ? data.sources : [];
      const lastSrc = srcList.length ? srcList[srcList.length - 1] : null;
      const sourceId = (lastSrc && lastSrc.id) || data.source_id || null;
      state.prep.files.push({ id: 'f-' + Date.now() + '-' + Math.random().toString(36).slice(2, 6), sourceId, name: file.name, pages });
      try { localStorage.setItem('solo-v2-prep', JSON.stringify(state.prep)); } catch (e) {}
      renderPrepFiles();
      $('prep-file-input').value = '';
      if (!$('prep-title').value.trim()) $('prep-title').value = file.name.replace(/\.[^.]+$/, '');
      if (window.soloWorldBuilder) await window.soloWorldBuilder.analyzePdfForDraft(file);
    } catch (err) {
      if (barWrap) barWrap.hidden = true;
      statusEl.textContent = err.message;
      showToast(err.message);
    }
  });

  $('prep-next-btn').addEventListener('click', () => {
    state.prep.title = $('prep-title').value.trim() || 'Новое приключение';
    state.prep.description = $('prep-description').value.trim();
    state.prep.progression_mode = ($('prep-progression') && $('prep-progression').value) || 'auto';
    state.prep.starting_level = Math.max(1, Math.min(20, Number(($('prep-start-level') && $('prep-start-level').value) || 1)));
    state.wizard.targetLevel = state.prep.starting_level;
    state.wizard.draft.level = 1;
    state.wizard.draft.subclass_slug = null;
    state.wizard.levelUpPhase = false;
    try { localStorage.setItem('solo-v2-prep', JSON.stringify(state.prep)); } catch (e) {}
    state.wizard.stepIdx = 0;
    navigate('wizard');
  });

  /* ── 8. BG3-конструктор героя поверх реального /api/prototype/wizard/contract */
  const WIZARD_TABS = [
    { id: 'origin', title: '1. Вид' },
    { id: 'class', title: '2. Класс' },
    { id: 'background', title: '3. Прошлое' },
    { id: 'scores', title: '4. Характеристики' },
    { id: 'choices', title: '5. Навыки и умения' },
    { id: 'magic', title: '6. Магия' },
    { id: 'final', title: '7. Готово' },
  ];
  const BG3_COSTS = { 8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9 };
  const BG3_STARS = {
    barbarian: ['strength'], bard: ['charisma'], cleric: ['wisdom'],
    druid: ['wisdom'], fighter: ['strength', 'dexterity'], monk: ['dexterity', 'wisdom'],
    paladin: ['strength', 'charisma'], ranger: ['dexterity', 'wisdom'], rogue: ['dexterity'],
    sorcerer: ['charisma'], warlock: ['charisma'], wizard: ['intelligence'],
  };
  const BG3_PRESETS = {
    barbarian: { strength: 15, dexterity: 13, constitution: 14, intelligence: 8, wisdom: 12, charisma: 10 },
    bard: { strength: 8, dexterity: 14, constitution: 13, intelligence: 10, wisdom: 12, charisma: 15 },
    cleric: { strength: 14, dexterity: 10, constitution: 13, intelligence: 8, wisdom: 15, charisma: 12 },
    druid: { strength: 8, dexterity: 14, constitution: 14, intelligence: 10, wisdom: 15, charisma: 10 },
    fighter: { strength: 15, dexterity: 13, constitution: 14, intelligence: 8, wisdom: 12, charisma: 10 },
    monk: { strength: 10, dexterity: 15, constitution: 14, intelligence: 8, wisdom: 14, charisma: 10 },
    paladin: { strength: 15, dexterity: 10, constitution: 14, intelligence: 8, wisdom: 10, charisma: 14 },
    ranger: { strength: 10, dexterity: 15, constitution: 14, intelligence: 8, wisdom: 13, charisma: 12 },
    rogue: { strength: 8, dexterity: 15, constitution: 14, intelligence: 12, wisdom: 13, charisma: 10 },
    sorcerer: { strength: 8, dexterity: 14, constitution: 14, intelligence: 10, wisdom: 10, charisma: 15 },
    warlock: { strength: 8, dexterity: 14, constitution: 14, intelligence: 10, wisdom: 10, charisma: 15 },
    wizard: { strength: 8, dexterity: 14, constitution: 13, intelligence: 15, wisdom: 12, charisma: 10 },
  };
  const AB_NAMES = [
    ['strength', 'СИЛ', 'Сила'], ['dexterity', 'ЛОВ', 'Ловкость'], ['constitution', 'ТЕЛ', 'Телосложение'],
    ['intelligence', 'ИНТ', 'Интеллект'], ['wisdom', 'МДР', 'Мудрость'], ['charisma', 'ХАР', 'Харизма'],
  ];

  let wizSeq = 0;
  let wizTimer = null;
  /* sync-from-level-r366 */
  function stashHigherLayerState() {
    const d = state.wizard.draft;
    if (!d || !d.class_slug) return;
    const lv = Number(d.level || 1);
    const prev = (state.wizard.layerStash && state.wizard.layerStash.class_slug === d.class_slug)
      ? state.wizard.layerStash
      : { class_slug: d.class_slug, subclass_slug: null, answers: {}, spellsByLevel: {} };
    if (d.subclass_slug) prev.subclass_slug = d.subclass_slug;
    prev.answers = { ...prev.answers, ...(d.choices || {}), ...(state.wizard.answers || {}) };
    prev.spellsByLevel[lv] = Array.isArray(d.prepared_spells) ? [...d.prepared_spells] : [];
    state.wizard.layerStash = prev;
  }

  function restoreHigherLayerState(newLevel) {
    const d = state.wizard.draft;
    const st = state.wizard.layerStash;
    if (!d || !st || st.class_slug !== d.class_slug) return;
    if (newLevel >= 3 && !d.subclass_slug && st.subclass_slug) {
      d.subclass_slug = st.subclass_slug;
    }
    for (const [k, v] of Object.entries(st.answers || {})) {
      if (state.wizard.answers[k] !== undefined) continue;
      const m = String(k).match(/:(\d+):/);
      const klv = m ? Number(m[1]) : 0;
      if (klv <= newLevel) state.wizard.answers[k] = v;
    }
    if (st.spellsByLevel && Array.isArray(st.spellsByLevel[newLevel]) && st.spellsByLevel[newLevel].length) {
      d.prepared_spells = [...st.spellsByLevel[newLevel]];
    }
  }

  async function syncWizardContract(immediate = true, fromLevel = null) {
    if (state.wizard.contract) renderWizard();
    const seq = ++wizSeq;
    const run = async () => {
      try {
        const body = { draft: state.wizard.draft, answers: state.wizard.answers };
        if (fromLevel != null && Number(fromLevel) > Number(state.wizard.draft.level || 1)) {
          body.from_level = Number(fromLevel);
        }
        const res = await api('/prototype/wizard/contract', body);
        if (seq !== wizSeq) return;
        state.wizard.contract = res;
        if (res.draft) state.wizard.draft = res.draft;
        if (res.answers && body.from_level != null) state.wizard.answers = { ...res.answers };
        renderWizard();
      } catch (e) {
        if (seq === wizSeq) showToast(e.message);
      }
    };
    clearTimeout(wizTimer);
    if (immediate) await run();
    else wizTimer = setTimeout(run, 120);
  }

  /* r367-bind-wiz-gen */
  function bindWizardPortraitGenButton(btn) {
    if (!btn || btn.dataset.boundGen === '1') return;
    btn.dataset.boundGen = '1';
    let armTimer = null;
    const baseText = btn.textContent || '✦ Сгенерировать портрет';
    const disarm = () => {
      if (armTimer) { clearTimeout(armTimer); armTimer = null; }
      delete btn.dataset.armed;
      btn.classList.remove('is-confirming');
      if (!btn.disabled) btn.textContent = baseText;
    };
    btn.addEventListener('click', async () => {
      if (btn.disabled) return;
      if (btn.dataset.armed !== '1') {
        btn.dataset.armed = '1';
        btn.classList.add('is-confirming');
        btn.textContent = 'Подтвердить (~7–15 ₽)? Ещё раз';
        showToast('Платный запрос ИИ (~7–15 ₽). Нажмите кнопку повторно для старта.');
        armTimer = setTimeout(disarm, 7000);
        return;
      }
      disarm();
      const d = state.wizard.draft || {};
      btn.disabled = true;
      btn.textContent = '✦ Рисуем портрет…';
      try {
        const ownerId = (window.soloWorldBuilder && window.soloWorldBuilder.getOwnerId && window.soloWorldBuilder.getOwnerId()) || state.prep.draftId || ('wb-wiz-' + Date.now().toString(36));
        const res = await api('/prototype/wizard/portrait/generate', {
          owner_id: ownerId,
          name: (d.name || '').trim() || 'Герой',
          species_slug: d.species_slug || d.species_base || 'human',
          class_slug: d.class_slug || 'fighter',
          gender: state.wizard.gender || 'm',
          backstory: (d.backstory || '').trim(),
          equipment: Array.isArray(d.equipment) ? d.equipment : [],
        });
        if (res && res.url) {
          state.wizard.customPortraitUrl = res.url;
          state.wizard.customPortraitFile = res.filename || '';
          state.wizard.customPortraitOwner = res.owner_id || ownerId;
          showToast('Уникальный портрет героя готов!');
          renderWizard();
        } else {
          throw new Error('Сервер не вернул адрес портрета.');
        }
      } catch (e) {
        showToast((e && e.message) || 'Не удалось сгенерировать портрет.');
      } finally {
        btn.disabled = false;
        btn.textContent = baseText;
      }
    });
  }

  function renderWizardSheet() {
    const c = state.wizard.contract;
    const d = state.wizard.draft;
    const s = c && c.sheet;
    $('wiz-sheet-name').textContent = (d.name || '').trim() || 'Новый герой';
    if (window.soloPortraitMeta) {
      let pv = document.getElementById('wiz-portrait-preview');
      const sheetCard = $('wiz-sheet-name') && $('wiz-sheet-name').parentElement;
      if (!pv && sheetCard) {
        pv = document.createElement('div');
        pv.id = 'wiz-portrait-preview';
        pv.className = 'wiz-portrait-preview';
        sheetCard.insertBefore(pv, $('wiz-sheet-name'));
      }
      if (pv) {
        const wizHeroObj = { species_base: d.species_base, species_slug: d.species_slug, class_slug: d.class_slug, gender: state.wizard.gender, custom_portrait_url: state.wizard.customPortraitUrl || '' };
        const pUrl = window.soloPortraitMeta.resolveUrl(wizHeroObj, state.wizard.gender, '__wizard__');
        const cm = window.soloPortraitMeta.classMeta({ class_slug: d.class_slug });
        pv.innerHTML = `<img class="wiz-portrait-img" src="${pUrl}" alt="Портрет героя" /><span class="hero-class-badge"><img src="/static/assets/icons/${cm.icon}.svg?v=r312" alt="" /><span>${esc(cm.label)}</span></span>`;
      }
      /* r367-wiz-portrait-helper */
      let wizSideBtn = document.getElementById('wiz-side-gen-portrait-btn');
      if (!wizSideBtn && pv && sheetCard) {
        wizSideBtn = document.createElement('button');
        wizSideBtn.type = 'button';
        wizSideBtn.id = 'wiz-side-gen-portrait-btn';
        wizSideBtn.className = 'btn-secondary sheet-portrait-gen-btn';
        wizSideBtn.textContent = '✦ Сгенерировать портрет ИИ';
        pv.insertAdjacentElement('afterend', wizSideBtn);
        bindWizardPortraitGenButton(wizSideBtn);
      }
    }
    const wizLvlSel = $('wiz-level-select');
    if (wizLvlSel) {
      const curL = Math.max(1, Math.min(20, Number(state.wizard.targetLevel || state.prep.starting_level || d.level || 1)));
      if (!Array.from(wizLvlSel.options).some((o) => Number(o.value) === curL)) {
        const opt = document.createElement('option');
        opt.value = String(curL);
        opt.textContent = `${curL} ур.`;
        wizLvlSel.append(opt);
      }
      wizLvlSel.value = String(curL);
    }
    $('wiz-sheet-status').textContent = c && c.confirm_ready ? 'Готов к старту' : (c && c.ready ? 'Впишите имя' : 'Заполните шаги');
    const SKILL_RU = {
      acrobatics: 'Акробатика', animal_handling: 'Уход за животными', 'animal-handling': 'Уход за животными',
      arcana: 'Магия', athletics: 'Атлетика', deception: 'Обман', history: 'История',
      insight: 'Проницательность', intimidation: 'Запугивание', investigation: 'Анализ',
      medicine: 'Медицина', nature: 'Природа', perception: 'Внимательность',
      performance: 'Выступление', persuasion: 'Убеждение', religion: 'Религия',
      sleight_of_hand: 'Ловкость рук', 'sleight-of-hand': 'Ловкость рук', stealth: 'Скрытность', survival: 'Выживание',
    };
    const AB_RU_FULL = {
      strength: 'Сила', str: 'Сила',
      dexterity: 'Ловкость', dex: 'Ловкость',
      constitution: 'Телосложение', con: 'Телосложение',
      intelligence: 'Интеллект', int: 'Интеллект',
      wisdom: 'Мудрость', wis: 'Мудрость',
      charisma: 'Харизма', cha: 'Харизма',
    };
    const optName = (stepId, slug) => {
      if (!slug) return '';
      const st = ((c && c.steps) || []).find((x) => x.id === stepId);
      const hit = st && (st.options || []).find((o) => o.id === slug);
      return (hit && hit.name) || '';
    };
    if (s) {
      const spName = optName('lineage', d.species_slug) || optName('species', d.species_base) || optName('species', d.species_slug) || s.species_name || d.species_slug;
      const clName = optName('class', d.class_slug) || s.class_name || d.class_slug;
      $('wiz-sheet-meta').textContent = [spName, clName, (d.level || 1) + '-й уровень'].filter(Boolean).join(' · ');
      $('wiz-sheet-hp').textContent = String(s.hp_max ?? s.max_hp ?? '—');
      $('wiz-sheet-ac').textContent = String(s.ac ?? '—');
      $('wiz-sheet-speed').textContent = s.speed ? s.speed + ' фт' : '30 фт';
      $('wiz-sheet-pb').textContent = '+' + (s.proficiency_bonus ?? 2);
      const abMap = {};
      if (Array.isArray(s.ability_scores)) {
        s.ability_scores.forEach((row) => { if (row && row.id) abMap[row.id] = row.score; });
      } else if (s.abilities) {
        Object.assign(abMap, s.abilities);
      }
      $('wiz-sheet-abilities').innerHTML = AB_NAMES.map(([k, short]) => {
        const v = Number(abMap[k] ?? d.ability_scores[k] ?? 10);
        const m = Math.floor((v - 10) / 2);
        return `<div class="sheet-ab-box"><small>${short}</small><strong>${v} (${m >= 0 ? '+' : '−'}${Math.abs(m)})</strong></div>`;
      }).join('');
      const saves = (s.save_proficiencies || s.saving_throws || []).map((k) => AB_RU_FULL[String(k).toLowerCase()] || k);
      const skills = (s.skill_proficiencies || s.skills || []).map((k) => SKILL_RU[String(k).toLowerCase()] || k);
      const feats = (s.feats || []).map((f) => (typeof f === 'string' ? f : (f && f.name) || '')).filter(Boolean);
      const featsOrFeatures = feats.length
        ? feats
        : (s.features || []).slice(0, 6).map((f) => (typeof f === 'string' ? f : (f && f.name) || '')).filter(Boolean);
      $('wiz-sheet-saves').textContent = saves.join(', ') || '—';
      if (window.SoloWizardLevels) {
        window.SoloWizardLevels.renderSheetSkills($('wiz-sheet-skills'), s, d);
      } else {
        $('wiz-sheet-skills').textContent = skills.join(', ') || '—';
      }
      $('wiz-sheet-feats').textContent = featsOrFeatures.join(', ') || '—';
    }
    const humanizeIssue = (msg) => {
      const s = String(msg || '');
      if (!s.startsWith('advancement choices still owed:')) return s;
      const body = s.split(':', 2)[1] || '';
      const kinds = { skill: 'навык', feature: 'умение/черту', increase: 'прибавку +2/+1', asi: 'улучшение характеристик', tool: 'инструмент', language: 'язык', expertise: 'компетентность', invocation: 'воззвание' };
      const parts = body.split(';').map((chunk) => {
        const m = chunk.trim().match(/^([a-z_]+)\s+x(\d+)\s+at\s+(class|species|background)(?::|\b)/i);
        if (!m) return chunk.trim();
        const what = kinds[m[1].toLowerCase()] || m[1];
        const where = m[3] === 'class' ? 'класс' : m[3] === 'species' ? 'вид' : 'предыстория';
        return `${m[2]} × ${what} (${where})`;
      }).filter(Boolean);
      return parts.length ? 'Осталось выбрать: ' + parts.join(', ') + '.' : s;
    };
    const issues = [...((c && c.confirm_issues) || []), ...((c && c.issues) || [])].map(humanizeIssue).slice(0, 2);
    $('wiz-sheet-issues').hidden = !issues.length;
    $('wiz-sheet-issues').textContent = issues.join(' ');
  }

  window.SOLO_DND_SU_SPELLS = null;
  function ensureDndSuSpells() {
    if (window.SOLO_DND_SU_SPELLS) return Promise.resolve(window.SOLO_DND_SU_SPELLS);
    return fetch('/api/dnd-su/spells')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { window.SOLO_DND_SU_SPELLS = (d && d.spells) || {}; return window.SOLO_DND_SU_SPELLS; })
      .catch(() => ({}));
  }
  ensureDndSuSpells();

  function wizDesc(opt, allowDetail = true) {
    if (opt && opt.description) return String(opt.description);
    const info = window.WIZARD_INFO || {};
    const id = String((opt && opt.id) || '');
    const clean = id.includes(':') ? id.split(':').pop() : id;
    const low = clean.toLowerCase();
    return info[id] || info[clean] || info[low] || (allowDetail ? ((opt && opt.detail) || '') : '');
  }

  function formatSpellMetaLine(opt) {
    const sm = opt && opt.spell_meta;
    if (!sm) return (opt && opt.detail) || '';
    const bits = [];
    if (sm.level !== undefined && sm.level !== null) bits.push(Number(sm.level) === 0 ? 'Заговор' : `${sm.level}-й круг`);
    if (sm.school) bits.push(sm.school);
    if (sm.cast_time) bits.push(`Время: ${sm.cast_time}`);
    if (sm.range) bits.push(`Дистанция: ${sm.range}`);
    if (sm.components) bits.push(`Компоненты: ${sm.components}`);
    if (sm.duration) bits.push(`Длительность: ${sm.duration}`);
    return bits.join(' · ');
  }

  function formatSpellCardBodyHtml(opt) {
    const en = opt && opt.name_en ? `<span class="wiz-opt-en">${esc(opt.name_en)}</span>` : '';
    const metaTxt = (opt && opt.spell_meta && opt.spell_meta.summary) || (opt && opt.detail) || '';
    const meta = metaTxt ? `<span class="wiz-opt-meta">${esc(metaTxt)}</span>` : '';
    const rawDesc = String((opt && opt.description) || '').replace(/\s+/g, ' ').trim();
    const snip = rawDesc ? `<span class="wiz-opt-snippet">${esc(rawDesc.slice(0, 150) + (rawDesc.length > 150 ? '…' : ''))}</span>` : '';
    return `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span>${en}${meta}${snip}</div>`;
  }

  function formatSpellInspectorText(opt) {
    const head = formatSpellMetaLine(opt);
    const body = String((opt && opt.description) || wizDesc(opt) || 'Заклинание класса.').trim();
    return head ? `${head}\n\n${body}` : body;
  }
  window.SoloSpellFmt = { formatSpellCardBodyHtml, formatSpellInspectorText, formatSpellMetaLine };

  window.openWizDetailDialog = function (title, nameEn, metaLine, fullText) {
    const dlg = $('wiz-detail-dlg');
    if (!dlg) return;
    $('wiz-detail-title').textContent = title || 'Описание';
    const enEl = $('wiz-detail-en');
    enEl.textContent = nameEn || '';
    enEl.hidden = !nameEn;
    const metaEl = $('wiz-detail-meta');
    metaEl.textContent = metaLine || '';
    metaEl.hidden = !metaLine;
    $('wiz-detail-body').textContent = fullText || '';
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute('open', '');
    }
  };
  if ($('wiz-detail-close') && $('wiz-detail-dlg')) {
    $('wiz-detail-close').addEventListener('click', () => {
      const dlg = $('wiz-detail-dlg');
      if (typeof dlg.close === 'function') dlg.close();
      else dlg.removeAttribute('open');
    });
    $('wiz-detail-dlg').addEventListener('click', (e) => {
      if (e.target === $('wiz-detail-dlg') && typeof $('wiz-detail-dlg').close === 'function') {
        $('wiz-detail-dlg').close();
      }
    });
  }

  function mountInspector(stage, _defaultTitle, _defaultText) {
    // Hidden anchor preserves stage.insertBefore(..., stage.lastElementChild) ordering;
    // full descriptions are shown cleanly in the "?" popup dialog (#wiz-detail-dlg).
    const anchor = document.createElement('div');
    anchor.className = 'wiz-inspector-anchor';
    anchor.hidden = true;
    stage.append(anchor);
    return () => {};
  }

  function choiceSourceLabel(st) {
    const key = String((st && st.choice_key) || '');
    if (key.startsWith('class:')) return 'От класса';
    if (key.startsWith('species:')) return 'От вида';
    if (key.startsWith('background:')) return 'От предыстории';
    return 'Выбор героя';
  }

  function renderWizard() {
    const c = state.wizard.contract;
    const d = state.wizard.draft;
    const steps = (c && c.steps) || [];
    const idx = state.wizard.stepIdx;
    const tab = WIZARD_TABS[idx];
    const targetLevel = Math.max(1, Math.min(20, Number(state.wizard.targetLevel || state.prep.starting_level || 1)));
    const curLevel = Math.max(1, Number(d.level || 1));
    const inLvlUp = Boolean(state.wizard.levelUpPhase && targetLevel > 1 && curLevel >= 2);

    let tabsHtml = WIZARD_TABS.map((t, i) =>
      `<button type="button" data-wtab="${i}" class="wizard-tab ${(!inLvlUp && i === idx) ? 'is-active' : ''}">${esc(t.title)}</button>`
    ).join('');
    if (targetLevel > 1) {
      for (let lv = 2; lv <= targetLevel; lv++) {
        tabsHtml += `<button type="button" data-wlvl="${lv}" class="wizard-tab is-levelup-tab ${(inLvlUp && curLevel === lv) ? 'is-active' : ''}">↑ ${lv} ур.</button>`;
      }
    }
    $('wizard-step-tabs').innerHTML = tabsHtml;
    /* tabs-stash-r366 */
    $('wizard-step-tabs').querySelectorAll('[data-wtab]').forEach((b) => {
      b.addEventListener('click', () => {
        state.wizard.stepIdx = Number(b.dataset.wtab);
        if (state.wizard.levelUpPhase) {
          const prevLv = Number(d.level || 1);
          stashHigherLayerState();
          state.wizard.levelUpPhase = false;
          d.level = 1;
          syncWizardContract(true, prevLv);
        } else {
          renderWizard();
        }
      });
    });
    $('wizard-step-tabs').querySelectorAll('[data-wlvl]').forEach((b) => {
      b.addEventListener('click', () => {
        const prevLv = Number(d.level || 1);
        const lv = Number(b.dataset.wlvl);
        if (lv < prevLv) stashHigherLayerState();
        else if (lv > prevLv) restoreHigherLayerState(lv);
        d.level = lv;
        state.wizard.levelUpPhase = true;
        syncWizardContract(true, lv < prevLv ? prevLv : null);
      });
    });

    $('wizard-prev-btn').disabled = (!inLvlUp && idx === 0);
    if (inLvlUp) {
      $('wizard-step-counter').textContent = `Повышение: уровень ${curLevel} из ${targetLevel}`;
      $('wizard-next-btn').textContent = curLevel < targetLevel
        ? `Повысить до ${curLevel + 1}-го уровня →`
        : `Создать героя (${targetLevel}-й ур.) и начать`;
    } else {
      $('wizard-step-counter').textContent = targetLevel > 1
        ? `Уровень 1 из ${targetLevel} · Шаг ${idx + 1} из ${WIZARD_TABS.length}`
        : `Шаг ${idx + 1} из ${WIZARD_TABS.length}`;
      if (idx === WIZARD_TABS.length - 1) {
        $('wizard-next-btn').textContent = targetLevel > 1 ? 'Повысить до 2-го уровня →' : 'Создать героя и начать';
      } else {
        $('wizard-next-btn').textContent = 'Дальше →';
      }
    }

    const stage = $('wizard-stage');
    stage.replaceChildren();
    const byId = (id) => steps.find((s) => s.id === id);

    if (inLvlUp) {
      const h = document.createElement('h2'); h.className = 'font-book';
      h.textContent = `Уровень ${curLevel} (из ${targetLevel})`;
      const lead = document.createElement('p'); lead.className = 'muted';
      lead.textContent = `Слой ${curLevel}-го уровня: авто-бонусы, подкласс, повышение характеристик (ASI), экспертность и новые круги заклинаний.`;
      stage.append(h, lead);
      const setInfo = mountInspector(stage, `Уровень ${curLevel}`, `Наведите на вариант, чтобы увидеть подробности умения, навыка, подкласса или заклинания.`);
      if (window.SoloWizardLevels) {
        window.SoloWizardLevels.renderLevelUpLayer(stage, {
          contract: c,
          draft: d,
          answers: state.wizard.answers,
          curLevel,
          targetLevel,
          setInfo,
          wizDesc,
          forceExpandSubclass: Boolean(state.wizard.expandSub),
          onExpandSubclass: () => { state.wizard.expandSub = true; renderWizard(); },
          onChange: () => { state.wizard.expandSub = false; syncWizardContract(); },
        });
      }
    } else if (tab.id === 'origin') {
      const sp = byId('species');
      const lin = byId('lineage');
      const h = document.createElement('h2'); h.className = 'font-book'; h.textContent = 'Кем вы родились?';
      const gRow = document.createElement('div'); gRow.className = 'wiz-gender-row';
      [['m', '♂ Мужчина'], ['f', '♀ Женщина']].forEach(([val, lbl]) => {
        const gb = document.createElement('button'); gb.type = 'button';
        gb.className = 'wiz-gender-btn' + (state.wizard.gender === val ? ' is-active' : '');
        gb.textContent = lbl;
        gb.addEventListener('click', () => { state.wizard.gender = val; renderWizard(); });
        gRow.append(gb);
      });
      stage.append(h, gRow);
      const curSp = sp && (sp.options || []).find((o) => d.species_base === o.id || d.species_slug === o.id);
      const setInfo = mountInspector(stage, curSp ? curSp.name : 'Вид героя', curSp ? wizDesc(curSp) : 'Выберите вид, чтобы увидеть его особенности.');
      if (sp) {
        const grid = document.createElement('div'); grid.className = 'wiz-options';
        for (const opt of sp.options || []) {
          const picked = d.species_base === opt.id || d.species_slug === opt.id;
          const desc = wizDesc(opt, false);
          const btn = document.createElement('button'); btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.title = desc;
          btn.innerHTML = `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span><span class="wiz-opt-desc">${esc(desc)}</span></div><div class="wiz-opt-right">${desc && desc.length > 20 ? '<span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span>' : ''}<span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`;
          const _ib = btn.querySelector('.wiz-info-btn');
          if (_ib) _ib.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); setInfo(opt.name, desc); window.openWizDetailDialog(opt.name, opt.name_en || '', '', desc); });
          btn.addEventListener('mouseenter', () => setInfo(opt.name, desc));
          btn.addEventListener('focus', () => setInfo(opt.name, desc));
          btn.addEventListener('click', () => {
            d.species_base = opt.id;
            const vars = opt.variants || [];
            d.species_slug = opt.lineage_required ? (vars[0] && vars[0].slug) || null : (vars[0] ? vars[0].slug : opt.id);
            for (const key of Object.keys(state.wizard.answers)) if (key.startsWith('species:')) delete state.wizard.answers[key];
            syncWizardContract();
          });
          grid.append(btn);
        }
        stage.insertBefore(grid, stage.lastElementChild);
      }
      if (lin && (lin.options || []).length) {
        const lh = document.createElement('h3'); lh.textContent = 'Наследие'; stage.insertBefore(lh, stage.lastElementChild);
        const grid = document.createElement('div'); grid.className = 'wiz-options';
        for (const opt of lin.options) {
          const picked = d.species_slug === opt.id;
          const desc = wizDesc(opt);
          const btn = document.createElement('button'); btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.title = desc;
          btn.innerHTML = `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span><span class="wiz-opt-desc">${esc(desc)}</span></div><div class="wiz-opt-right">${desc && desc.length > 20 ? '<span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span>' : ''}<span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`;
          const _ib = btn.querySelector('.wiz-info-btn');
          if (_ib) _ib.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); setInfo(opt.name, desc); window.openWizDetailDialog(opt.name, opt.name_en || '', '', desc); });
          btn.addEventListener('mouseenter', () => setInfo(opt.name, desc));
          btn.addEventListener('focus', () => setInfo(opt.name, desc));
          btn.addEventListener('click', () => {
            d.species_slug = opt.id;
            for (const key of Object.keys(state.wizard.answers)) if (key.startsWith('species:')) delete state.wizard.answers[key];
            syncWizardContract();
          });
          grid.append(btn);
        }
        stage.insertBefore(grid, stage.lastElementChild);
      }
    } else if (tab.id === 'class') {
      const cl = byId('class');
      const sub = byId('subclass');
      const h = document.createElement('h2'); h.className = 'font-book'; h.textContent = 'Чем вы занимаетесь?';
      stage.append(h);
      const curCl = cl && (cl.options || []).find((o) => d.class_slug === o.id);
      const setInfo = mountInspector(stage, curCl ? curCl.name : 'Класс героя', curCl ? wizDesc(curCl) : 'Наведите на класс, чтобы узнать его роль и кость хитов.');
      if (cl) {
        const grid = document.createElement('div'); grid.className = 'wiz-options';
        for (const opt of cl.options || []) {
          const picked = d.class_slug === opt.id;
          const desc = wizDesc(opt);
          const btn = document.createElement('button'); btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.title = desc;
          btn.innerHTML = `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span><span class="wiz-opt-desc">${esc(desc)}</span></div><div class="wiz-opt-right">${desc && desc.length > 20 ? '<span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span>' : ''}<span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`;
          const _ib = btn.querySelector('.wiz-info-btn');
          if (_ib) _ib.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); setInfo(opt.name, desc); window.openWizDetailDialog(opt.name, opt.name_en || '', '', desc); });
          btn.addEventListener('mouseenter', () => setInfo(opt.name, desc));
          btn.addEventListener('focus', () => setInfo(opt.name, desc));
          btn.addEventListener('click', () => {
            d.class_slug = opt.id;
            d.subclass_slug = null;
            d.selected_choices = [];
            d.choices = {};
            state.wizard.answers = {};
            d.equipment_kits = {};
            d.prepared_spells = [];
            if (BG3_PRESETS[opt.id]) d.ability_scores = { ...BG3_PRESETS[opt.id] };
            syncWizardContract();
          });
          grid.append(btn);
        }
        stage.insertBefore(grid, stage.lastElementChild);
      }
      if (sub && (sub.options || []).length) {
        const sh = document.createElement('h3'); sh.textContent = 'Подкласс'; stage.insertBefore(sh, stage.lastElementChild);
        const grid = document.createElement('div'); grid.className = 'wiz-options';
        for (const opt of sub.options) {
          const picked = d.subclass_slug === opt.id;
          const desc = wizDesc(opt) || 'Специализация выбранного класса.';
          const btn = document.createElement('button'); btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.title = desc;
          btn.innerHTML = `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span><span class="wiz-opt-desc">${esc(desc)}</span></div><div class="wiz-opt-right">${desc && desc.length > 20 ? '<span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span>' : ''}<span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`;
          const _ib = btn.querySelector('.wiz-info-btn');
          if (_ib) _ib.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); setInfo(opt.name, desc); window.openWizDetailDialog(opt.name, opt.name_en || '', '', desc); });
          btn.addEventListener('mouseenter', () => setInfo(opt.name, desc));
          btn.addEventListener('focus', () => setInfo(opt.name, desc));
          btn.addEventListener('click', () => { d.subclass_slug = opt.id; syncWizardContract(); });
          grid.append(btn);
        }
        stage.insertBefore(grid, stage.lastElementChild);
      }
    } else if (tab.id === 'background') {
      const bg = byId('background');
      const h = document.createElement('h2'); h.className = 'font-book'; h.textContent = `Откуда вы пришли? (${(bg && bg.options || []).length} предысторий D&D 2024)`;
      stage.append(h);
      const curBg = bg && (bg.options || []).find((o) => d.background_slug === o.id);
      const setInfo = mountInspector(stage, curBg ? curBg.name : 'Предыстория', curBg ? wizDesc(curBg) : 'Наведите на предысторию, чтобы увидеть её характеристики, навыки и черту.');
      if (bg) {
        const grid = document.createElement('div'); grid.className = 'wiz-options';
        for (const opt of bg.options || []) {
          const picked = d.background_slug === opt.id;
          const desc = wizDesc(opt);
          const btn = document.createElement('button'); btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.title = desc;
          btn.innerHTML = `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span><span class="wiz-opt-desc">${esc(desc)}</span></div><div class="wiz-opt-right">${desc && desc.length > 20 ? '<span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span>' : ''}<span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`;
          const _ib = btn.querySelector('.wiz-info-btn');
          if (_ib) _ib.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); setInfo(opt.name, desc); window.openWizDetailDialog(opt.name, opt.name_en || '', '', desc); });
          btn.addEventListener('mouseenter', () => setInfo(opt.name, desc));
          btn.addEventListener('focus', () => setInfo(opt.name, desc));
          btn.addEventListener('click', () => {
            d.background_slug = opt.id;
            for (const key of Object.keys(state.wizard.answers)) if (key.startsWith('background:')) delete state.wizard.answers[key];
            for (const key of Object.keys(d.equipment_kits || {})) if (key.startsWith('background:')) delete d.equipment_kits[key];
            syncWizardContract();
          });
          grid.append(btn);
        }
        stage.insertBefore(grid, stage.lastElementChild);
      }
    } else if (tab.id === 'scores') {
      const incStep = steps.find((s) => s.choice_key && s.kind === 'increase');
      const stars = BG3_STARS[d.class_slug] || [];
      const spent = AB_NAMES.reduce((sum, [k]) => sum + (BG3_COSTS[d.ability_scores[k] ?? 8] || 0), 0);
      const left = 27 - spent;
      const curInc = (incStep && (state.wizard.answers[incStep.choice_key] || incStep.increases)) || {};
      const allowedInc = new Set(((incStep && incStep.options) || []).map((o) => o.id));

      const head = document.createElement('div');
      head.innerHTML = `<h2 class="font-book">Характеристики (27 очков)</h2><p class="muted">★ — ключевые характеристики класса. Активные кнопки +2 / +1 соответствуют выбранной предыстории.</p>`;
      const bar = document.createElement('div'); bar.className = 'prep-presets';
      const rec = document.createElement('button'); rec.type = 'button'; rec.className = 'btn-secondary'; rec.textContent = '★ Рекомендуемые';
      rec.addEventListener('click', () => { d.ability_scores = { ...(BG3_PRESETS[d.class_slug] || BG3_PRESETS.fighter) }; syncWizardContract(); });
      const rst = document.createElement('button'); rst.type = 'button'; rst.className = 'btn-secondary'; rst.textContent = 'Сбросить до 8';
      rst.addEventListener('click', () => { d.ability_scores = { strength: 8, dexterity: 8, constitution: 8, intelligence: 8, wisdom: 8, charisma: 8 }; syncWizardContract(); });
      bar.append(rec, rst);

      const budgetBox = document.createElement('div'); budgetBox.className = 'bg3-budget tabular-nums';
      budgetBox.innerHTML = `<span>Осталось очков: <strong>${left}</strong> / 27</span><span class="muted">База 8–15 · шаг 14/15 стоит 2 очка</span>`;

      const colHead = document.createElement('div');
      colHead.className = 'bg3-header-row';
      /* bg-inc-header-r366 */
      const bgSpent = Object.values(curInc || {}).reduce((a, b) => a + Number(b || 0), 0);
      colHead.innerHTML = `<span>Характеристика</span><span>База</span><span>Предыстория (+2/+1 или +1×3 · ${bgSpent}/3)</span><span>Итог</span>`;
      stage.append(head, bar, budgetBox, colHead);

      for (const [k, _short, name] of AB_NAMES) {
        const base = Number(d.ability_scores[k] ?? 8);
        const bonus = Number(curInc[k] || 0);
        const total = base + bonus;
        const mod = Math.floor((total - 10) / 2);
        const nextCost = base < 15 ? (BG3_COSTS[base + 1] - BG3_COSTS[base]) : 0;
        const canBoost = Boolean(incStep && allowedInc.has(k));
        const boostTip = canBoost ? 'Прибавка от предыстории' : 'Выбранная предыстория усиливает другие 3 характеристики';
        const row = document.createElement('div');
        row.className = 'bg3-row tabular-nums' + (bonus > 0 ? ' is-boosted' : '');
        row.innerHTML =
          `<div class="bg3-name"><span class="bg3-star">${stars.includes(k) ? '★' : ''}</span><div><strong>${name}</strong><div class="muted">база ${base}${bonus ? ' + ' + bonus : ''}</div></div></div>` +
          `<div class="bg3-stepper">` +
            `<button type="button" class="bg3-step-btn" data-dec="${k}" ${base <= 8 ? 'disabled' : ''}>−</button>` +
            `<strong class="bg3-val">${base}</strong>` +
            `<button type="button" class="bg3-step-btn" data-inc="${k}" ${base >= 15 || left < nextCost ? 'disabled' : ''}>+${base < 15 ? '<small>' + nextCost + '</small>' : ''}</button>` +
          `</div>` +
          `<div class="bg3-bonus-col" title="${boostTip}">` +
            `<button type="button" class="bg3-bonus-btn ${bonus === 2 ? 'is-on' : ''}" data-bgb="${k}:2" ${canBoost ? '' : 'disabled'}>+2</button>` +
            `<button type="button" class="bg3-bonus-btn ${bonus === 1 ? 'is-on' : ''}" data-bgb="${k}:1" ${canBoost ? '' : 'disabled'}>+1</button>` +
          `</div>` +
          `<div class="bg3-total"><strong>${total}</strong><small>${mod >= 0 ? '+' : '−'}${Math.abs(mod)} на d20</small></div>`;
        stage.append(row);
      }

      stage.querySelectorAll('[data-dec]').forEach((b) => b.addEventListener('click', () => {
        const k = b.dataset.dec;
        if ((d.ability_scores[k] ?? 8) > 8) { d.ability_scores[k] = (d.ability_scores[k] ?? 8) - 1; syncWizardContract(); }
      }));
      stage.querySelectorAll('[data-inc]').forEach((b) => b.addEventListener('click', () => {
        const k = b.dataset.inc;
        const cur = d.ability_scores[k] ?? 8;
        if (cur < 15 && left >= (BG3_COSTS[cur + 1] - BG3_COSTS[cur])) { d.ability_scores[k] = cur + 1; syncWizardContract(); }
      }));
      /* bg-inc-budget-3 */
      stage.querySelectorAll('[data-bgb]').forEach((b) => b.addEventListener('click', () => {
        if (!incStep || b.disabled) return;
        const [k, valStr] = b.dataset.bgb.split(':');
        const val = Number(valStr);
        const next = { ...curInc };
        if (next[k] === val) {
          delete next[k];
        } else if (val === 2) {
          // +2/+1 mode: keep at most one +1 on another ability
          for (const key of Object.keys(next)) if (next[key] === 2) delete next[key];
          const ones = Object.keys(next).filter((key) => key !== k && next[key] === 1);
          while (ones.length > 1) delete next[ones.pop()];
          next[k] = 2;
        } else {
          // +1: allow +2/+1 (sum=3) OR +1/+1/+1 (sum=3)
          const sumWithoutK = Object.entries(next).filter(([key]) => key !== k).reduce((s, [, v]) => s + Number(v || 0), 0);
          if (sumWithoutK + 1 > 3) {
            const twoKey = Object.keys(next).find((key) => key !== k && next[key] === 2);
            if (twoKey) delete next[twoKey];
          }
          next[k] = 1;
        }
        state.wizard.answers[incStep.choice_key] = next;
        syncWizardContract();
      }));
    } else if (tab.id === 'choices') {
      const h = document.createElement('h2'); h.className = 'font-book'; h.textContent = 'Навыки, черты и умения';
      const lead = document.createElement('p'); lead.className = 'muted'; lead.textContent = 'Каждый блок подписан своим источником (от класса, от вида или от предыстории). Наведите на вариант, чтобы увидеть, что он даёт.';
      stage.append(h, lead);
      const setInfo = mountInspector(stage, 'Подробности выбора', 'Наведите на навык, черту или боевой стиль — здесь появится его описание.');
      const choiceSteps = steps.filter((s) => s.choice_key && s.kind !== 'increase' && Number(s.level || 0) <= 1);
      if (!choiceSteps.length) {
        const p = document.createElement('p'); p.className = 'muted'; p.textContent = 'Все обязательные выборы 1-го уровня уже заполнены. Можно перейти дальше.';
        stage.insertBefore(p, stage.lastElementChild);
      } else if (window.SoloWizardLevels) {
        const pb = Number((c && c.sheet && c.sheet.proficiency_bonus) || 2);
        if (choiceSteps.some((s) => s.kind === 'skill' || s.kind === 'expertise')) {
          stage.insertBefore(window.SoloWizardLevels.renderSkillsLegend(pb), stage.lastElementChild);
        }
        for (const st of choiceSteps) {
          const blk = window.SoloWizardLevels.renderChoiceBlock(st, {
            answers: state.wizard.answers,
            sheet: c && c.sheet,
            draft: d,
            setInfo,
            wizDesc,
            sourceLabel: choiceSourceLabel(st),
            onChange: () => syncWizardContract(),
          });
          stage.insertBefore(blk, stage.lastElementChild);
        }
      }

    } else if (tab.id === 'magic') {
      const h = document.createElement('h2'); h.className = 'font-book'; h.textContent = 'Магия и заклинания';
      const lead = document.createElement('p'); lead.className = 'muted'; lead.textContent = 'Выберите заговоры (фокусы) и подготовленные заклинания вашего класса. Наведите на заклинание, чтобы увидеть эффект.';
      stage.append(h, lead);
      const setInfo = mountInspector(stage, 'Описание заклинания', 'Наведите на фокус или заклинание — здесь появится его краткое описание.');
      const magic = byId('magic');
      let renderedAny = false;
      if (magic) {
        const lim = {};
        for (const r of magic.limits || []) lim[r.name] = Number(r.value || 0);
        const pickedSet = new Set(d.prepared_spells || []);
        const renderSpellGroup = (title, list, cap) => {
          if (!list || !list.length || !cap) return;
          renderedAny = true;
          const pickedInGroup = list.filter((x) => pickedSet.has(x.id)).length;
          const block = document.createElement('div'); block.className = 'wiz-choice-block';
          const headRow = document.createElement('div'); headRow.className = 'wiz-choice-head';
          headRow.innerHTML = `<h3>${esc(title)} · выбрано ${pickedInGroup} из ${cap}</h3><span class="wiz-source-pill">От класса · магия</span>`;
          block.append(headRow);
          const grid = document.createElement('div'); grid.className = 'wiz-options';
          for (const opt of list) {
            const picked = pickedSet.has(opt.id);
            const desc = wizDesc(opt);
            const disabled = Boolean(opt.disabled_reason) || (!picked && pickedInGroup >= cap);
            const btn = document.createElement('button'); btn.type = 'button';
            btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
            btn.disabled = disabled;
            const fullInfo = formatSpellInspectorText(opt);
            const titleFull = opt.name_en ? `${opt.name} (${opt.name_en})` : opt.name;
            btn.title = `${titleFull}\n${fullInfo.slice(0, 280)}`;
            btn.innerHTML = `${formatSpellCardBodyHtml(opt)}<div class="wiz-opt-right"><span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span><span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`;
            const infoBtn = btn.querySelector('.wiz-info-btn');
            if (infoBtn) {
              infoBtn.addEventListener('click', (ev) => {
                ev.stopPropagation();
                ev.preventDefault();
                setInfo(titleFull, fullInfo);
                window.openWizDetailDialog(opt.name, opt.name_en || '', formatSpellMetaLine(opt), opt.description || fullInfo);
              });
            }
            btn.addEventListener('mouseenter', () => setInfo(titleFull, fullInfo));
            btn.addEventListener('focus', () => setInfo(titleFull, fullInfo));
            btn.addEventListener('click', () => {
              setInfo(titleFull, fullInfo);
              const next = new Set(d.prepared_spells || []);
              if (next.has(opt.id)) next.delete(opt.id);
              else if (pickedInGroup < cap) next.add(opt.id);
              d.prepared_spells = Array.from(next);
              syncWizardContract();
            });
            grid.append(btn);
          }
          block.append(grid);
          stage.insertBefore(block, stage.lastElementChild);
        };
        renderSpellGroup('Фокусы (заговоры)', magic.cantrips || [], lim['cantrips-known'] || 0);
        renderSpellGroup('Заклинания', magic.spells || [], lim['max-prepared'] || 0);
      }
      if (!renderedAny) {
        const p = document.createElement('p'); p.className = 'muted';
        p.textContent = 'Этот класс не использует заклинания на выбранном уровне — можно сразу переходить к финальному шагу.';
        stage.insertBefore(p, stage.lastElementChild);
      }
    } else if (tab.id === 'final') {
      const BACKSTORY_IDEAS = {
        fighter: 'Бывший наёмник, сбежавший от старого долга. Ищет дело, где можно снова доверять собственному клинку.',
        paladin: 'Дал клятву найти пропавшего наставника и не сворачивать, даже если след ведёт в самые тёмные глубины.',
        rogue: 'Увёл из-под носа гильдии странный запечатанный медальон и теперь пытается понять, за кем на самом деле идёт охота.',
        wizard: 'Покинул академию ради запретной заметки в старом трактате, в которой упоминалось именно это место.',
        cleric: 'Получил тревожное знамение во сне и отправился проверить, какая беда пробуждается вдали от храмов.',
        ranger: 'Несколько дней шёл по следу странного зверя, пока тропа не привела туда, откуда обычно не возвращаются.',
        bard: 'Охотится за забытой балладой, в строках которой якобы скрыт ключ к древней тайне этих земель.',
        warlock: 'Покровитель потребовал исполнить загадочное поручение в обмен на силу — и срок уже на исходе.',
        sorcerer: 'Недавно пробудившаяся магия в крови тянет к древнему источнику силы, словно компас.',
        barbarian: 'Ушёл из родного племени, чтобы доказать свою силу и разгадать причину недавнего несчастья на своих землях.',
        druid: 'Почувствовал, что равновесие природы здесь нарушено, и пришёл найти корень скверны.',
        monk: 'Покинул монастырь с единственным наставлением: испытать дух там, где царят страх и сомнение.',
      };
      const BACKSTORY_TEMPLATE = [
        '## Биография',
        'Откуда герой родом, какое событие перевернуло его жизнь и как он оказался на пороге этого приключения.',
        '',
        '## Особенности характера',
        '- Характер: ',
        '- Идеал: ',
        '- Привязанность: ',
        '- Слабость: ',
        '- Главный страх: ',
        '- Главная цель: ',
        '- Тайное желание: ',
        '',
        '## Фразы персонажа',
        '«...»',
        '',
        '## Зацепки для мастера',
        'Какие тайны, враги, долги или открытые линии Мастер может вплести в сюжет.',
      ].join('\n');
      const curLen = (d.backstory || '').length;
      stage.innerHTML =
        `<h2 class="font-book">Имя, предыстория и старт</h2>` +
        `<label class="field-label" for="wiz-name-input">Имя героя *</label>` +
        `<input id="wiz-name-input" class="field-input" type="text" maxlength="80" value="${esc(d.name)}" placeholder="Например: Лира или Мирон" />` +
        `<div class="backstory-head">` +
          `<label class="field-label" for="wiz-backstory-input">Лист предыстории персонажа</label>` +
          `<div class="backstory-actions">` +
            `<button type="button" id="wiz-backstory-template" class="btn-secondary">📋 Шаблон листа</button>` +
            `<button type="button" id="wiz-backstory-idea" class="btn-secondary">✦ Короткая идея</button>` +
          `</div>` +
        `</div>` +
        `<textarea id="wiz-backstory-input" class="field-textarea wiz-backstory-full" rows="12" maxlength="16000" placeholder="Вставьте готовую предысторию целиком или заполните биографию, характер, идеал, привязанность, слабость, страх, цели, любимые фразы и зацепки для Мастера…">${esc(d.backstory || '')}</textarea>` +
        `<div class="backstory-foot">` +
          `<span class="muted">Поддерживается подробная предыстория с разделами, чертами характера, фразами и зацепками для Мастера.</span>` +
          `<span id="wiz-backstory-count" class="muted tabular-nums">${curLen} / 16 000</span>` +
        `</div>` +
        `<div class="wiz-portrait-opt">` +
          `<div class="wiz-portrait-opt-info">` +
            `<strong>Портрет героя</strong>` +
            `<span class="muted">${state.wizard.customPortraitUrl ? 'Выбран уникальный ИИ-портрет (сохранится с героем).' : 'По умолчанию используется стоковый портрет по выбранному виду и полу. После заполнения описания можно опционально создать ИИ-портрет.'}</span>` +
          `</div>` +
          `<div class="wiz-portrait-opt-actions">` +
            `<button type="button" id="wiz-gen-portrait-btn" class="btn-secondary">✦ Сгенерировать портрет</button>` +
            (state.wizard.customPortraitUrl ? `<button type="button" id="wiz-reset-portrait-btn" class="btn-secondary">Вернуть стоковый</button>` : '') +
          `</div>` +
        `</div>`;
      $('wiz-name-input').addEventListener('input', (e) => { d.name = e.target.value; renderWizardSheet(); });
      $('wiz-backstory-input').addEventListener('input', (e) => {
        d.backstory = e.target.value;
        const cnt = $('wiz-backstory-count');
        if (cnt) cnt.textContent = `${d.backstory.length} / 16 000`;
      });
      $('wiz-backstory-template').addEventListener('click', () => {
        const prev = (d.backstory || '').trim();
        d.backstory = prev ? (prev + '\n\n' + BACKSTORY_TEMPLATE) : BACKSTORY_TEMPLATE;
        $('wiz-backstory-input').value = d.backstory;
        const cnt = $('wiz-backstory-count');
        if (cnt) cnt.textContent = `${d.backstory.length} / 16 000`;
        showToast('Структура листа предыстории добавлена.');
      });
      $('wiz-backstory-idea').addEventListener('click', () => {
        const idea = BACKSTORY_IDEAS[d.class_slug] || BACKSTORY_IDEAS.fighter;
        d.backstory = idea;
        $('wiz-backstory-input').value = idea;
        const cnt = $('wiz-backstory-count');
        if (cnt) cnt.textContent = `${d.backstory.length} / 16 000`;
        showToast('Идея предыстории подставлена — можно дополнить под себя.');
      });
      const wizGenBtn = $('wiz-gen-portrait-btn');
      if (wizGenBtn) bindWizardPortraitGenButton(wizGenBtn);
      const wizResetBtn = $('wiz-reset-portrait-btn');
      if (wizResetBtn) {
        wizResetBtn.addEventListener('click', () => {
          state.wizard.customPortraitUrl = '';
          state.wizard.customPortraitFile = '';
          state.wizard.customPortraitOwner = '';
          renderWizard();
          showToast('Возвращён стоковый портрет.');
        });
      }
    }

    renderWizardSheet();
  }

  $('wizard-recommend-btn').addEventListener('click', async () => {
    try {
      const res = await api('/prototype/wizard/recommend', { draft: state.wizard.draft, answers: state.wizard.answers });
      if (res && res.draft) state.wizard.draft = res.draft;
      state.wizard.answers = {};
      if (!state.wizard.draft.name.trim()) state.wizard.draft.name = 'Мирон';
      await syncWizardContract();
      showToast('Незакрытые шаги заполнены законными вариантами Nat20.');
    } catch (e) { showToast(e.message); }
  });

  /* prev-next-stash-r366 */
  $('wizard-prev-btn').addEventListener('click', () => {
    if (state.wizard.levelUpPhase) {
      const curL = Number(state.wizard.draft.level || 2);
      stashHigherLayerState();
      if (curL > 2) {
        state.wizard.draft.level = curL - 1;
      } else {
        state.wizard.levelUpPhase = false;
        state.wizard.draft.level = 1;
        state.wizard.stepIdx = WIZARD_TABS.length - 1;
      }
      syncWizardContract(true, curL);
      return;
    }
    if (state.wizard.stepIdx > 0) { state.wizard.stepIdx -= 1; renderWizard(); }
  });

  $('wizard-next-btn').addEventListener('click', async () => {
    const targetLevel = Math.max(1, Math.min(20, Number(state.wizard.targetLevel || state.prep.starting_level || 1)));
    const curLevel = Math.max(1, Number(state.wizard.draft.level || 1));
    if (!state.wizard.levelUpPhase) {
      if (state.wizard.stepIdx < WIZARD_TABS.length - 1) {
        state.wizard.stepIdx += 1;
        renderWizard();
        return;
      }
      if (targetLevel > 1) {
        restoreHigherLayerState(2);
        state.wizard.draft.level = 2;
        state.wizard.levelUpPhase = true;
        syncWizardContract();
        return;
      }
    } else if (curLevel < targetLevel) {
      const nextLv = curLevel + 1;
      restoreHigherLayerState(nextLv);
      state.wizard.draft.level = nextLv;
      syncWizardContract();
      return;
    }
    const name = (state.wizard.draft.name || '').trim();
    if (!name) { showToast('Впишите имя героя.'); return; }
    if (state.wizard.draft.level !== targetLevel) { state.wizard.draft.level = targetLevel; await syncWizardContract(true); }
    $('wizard-next-btn').disabled = true;
    $('wizard-next-btn').textContent = 'Мастер готовит сцену…';
    try {
      if (!state.wizard.contract || !state.wizard.contract.ready) {
        const rec = await api('/prototype/wizard/recommend', { draft: state.wizard.draft, answers: state.wizard.answers });
        if (rec && rec.draft) state.wizard.draft = rec.draft;
        state.wizard.answers = {};
        state.wizard.draft.name = name;
        await syncWizardContract();
      }
      if (!state.wizard.contract || !state.wizard.contract.build) {
        throw new Error('Сервер не собрал лист героя. Нажмите «★ Рекомендовать всё».');
      }
      /* Строго по схеме NewGameInput (extra='forbid') */
      const liveTitle = (state.prep.title || ($('prep-title') && $('prep-title').value) || '').trim();
      const liveDesc = (state.prep.description || ($('prep-description') && $('prep-description').value) || '').trim();
      const desc = [liveTitle, liveDesc].filter(Boolean).join(': ').slice(0, 1500);
      const payload = {
        request_id: crypto.randomUUID(),
        name,
        build: state.wizard.contract.build,
        prepared_spells: state.wizard.draft.prepared_spells || [],
        adventure: 'sandbox',
        description: desc,
        encounter_monsters: [],
        mechanics_ruleset: 'dnd2024',
        rules_confirmed: true,
        hero_confirmed: true,
        background_confirmed: true,
        hero_background: (state.wizard.draft.backstory || '').slice(0, 16000),
        progression_mode: state.prep.progression_mode || 'auto',
      };
      if (state.prep.draftId) payload.preparation_draft = state.prep.draftId;
      let created;
      try {
        created = await api('/prototype/campaigns', payload);
      } catch (err) {
        if (payload.preparation_draft && /черновик не найден|not found/i.test(String(err && err.message || ''))) {
          delete payload.preparation_draft;
          state.prep = { draftId: null, files: [], title: '', description: '' };
          localStorage.removeItem('solo-v2-prep');
          created = await api('/prototype/campaigns', payload);
        } else {
          throw err;
        }
      }
      state.campaignId = created.id || (created.campaign && created.campaign.id);
      if (state.campaignId) {
        localStorage.setItem('solo-campaign', state.campaignId);
        if (window.soloWorldBuilder) await window.soloWorldBuilder.transferToCampaign(state.campaignId);
      }
      if (created && created.id) {
        try {
          const wd = state.wizard.draft || {};
          let finalCustomUrl = '';
          if (state.wizard.customPortraitUrl && state.wizard.customPortraitFile) {
            if (state.wizard.customPortraitOwner) {
              await api('/world-builder/' + encodeURIComponent(state.wizard.customPortraitOwner) + '/transfer/' + encodeURIComponent(created.id), {}).catch(() => {});
            }
            finalCustomUrl = '/api/assets-media/' + encodeURIComponent(created.id) + '/' + encodeURIComponent(state.wizard.customPortraitFile);
            await fetch('/api/campaigns/' + encodeURIComponent(created.id) + '/hero-portrait', {
              method: 'PUT',
              credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ url: finalCustomUrl, gender: state.wizard.gender || 'm' }),
            }).catch(() => {});
          } else {
            await fetch('/api/campaigns/' + encodeURIComponent(created.id) + '/hero-portrait', {
              method: 'PUT',
              credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ url: '', gender: state.wizard.gender || 'm' }),
            }).catch(() => {});
          }
          localStorage.setItem('solo-v2-portrait:' + created.id, JSON.stringify({
            species_base: wd.species_base || '',
            species_slug: wd.species_slug || '',
            class_slug: wd.class_slug || '',
            gender: state.wizard.gender || 'm',
            custom_url: finalCustomUrl,
          }));
          state.wizard.customPortraitUrl = '';
          state.wizard.customPortraitFile = '';
          state.wizard.customPortraitOwner = '';
        } catch (e) {}
      }
      state.prep = { draftId: null, files: [], title: '', description: '' };
      localStorage.removeItem('solo-v2-prep');
      showToast('Герой «' + name + '» создан! Начинаем приключение.');
      navigate('play');
    } catch (e) {
      showToast(e.message);
    } finally {
      $('wizard-next-btn').disabled = false;
      $('wizard-next-btn').textContent = 'Создать героя и начать';
    }
  });

  /* ── 9. Игровой стол (живой API + 3D d20 + реальные команды боя/отдыха) ── */
  const shownRollIds = new Set();
  let rollsPrimed = false;

  async function openActiveCampaign() {
    if (!state.campaignId) {
      await loadCampaigns();
      if (!state.campaignId) { navigate('preparation'); return; }
    }
    try {
      const [camp, screen] = await Promise.all([
        api('/campaigns/' + state.campaignId),
        api('/campaigns/' + state.campaignId + '/screen').catch(() => null),
      ]);
      state.campaign = camp;
      state.screen = screen;
      if (window.SoloDirectorUI) {
        window.soloShowToast = showToast;
        window.soloRefreshJournal = loadSceneJournal;
        window.SoloDirectorUI.refresh(state.campaignId, { onOpen: true });
      }
      if (window.SoloTacticsUI) window.SoloTacticsUI.refresh(state.campaignId);
      const stHero = (camp.state && camp.state.hero) || {};
      const nat = (camp.state && camp.state.nat20) || {};
      const natSheet = nat.sheet || {};
      const natBuild = (nat.definition && nat.definition.build) || {};
      const snapHero = (screen && screen.snapshot && screen.snapshot.hero) || {};
      const natHero = (nat.hero || {});
      const realName = (stHero.name && stHero.name !== camp.name ? stHero.name : '')
        || (natHero.name && natHero.name !== camp.name ? natHero.name : '')
        || (natBuild.name || stHero.name || snapHero.name || 'Герой');
      const mergedHero = Object.assign({}, stHero, snapHero, {
        name: realName,
        hp: snapHero.hp ?? stHero.hp,
        max_hp: snapHero.max_hp ?? stHero.max_hp ?? natSheet.max_hp,
        ac: stHero.ac ?? natSheet.ac ?? snapHero.ac,
        abilities: stHero.abilities || natSheet.abilities || {},
        equipment: natBuild.equipment || stHero.equipment || [],
      });
      document.dispatchEvent(new CustomEvent('solo:packet', {
        detail: {
          campaignId: state.campaignId,
          snapshot: Object.assign({}, (screen && screen.snapshot) || {}, { campaign_id: state.campaignId, hero: mergedHero }),
        },
      }));
      state.levelUpAvailable = false;
      state.levelUpTo = null;
      try {
        const luCheck = await api('/campaigns/' + state.campaignId + '/level-up');
        if (luCheck && luCheck.available) {
          state.levelUpAvailable = true;
          state.levelUpTo = luCheck.to_level || null;
        }
      } catch (_e) {}
      renderPlayScreen(true);
      rollsPrimed = true;
    } catch (e) {
      showToast(e.message);
    }
  }

  async function runEngineCommand(cmd) {
    if (state.busy || !state.campaignId || !state.campaign) return;
    state.busy = true;
    $('play-send-btn').disabled = true;
    showTyping(true);
    try {
      const expected = state.campaign.version;
      let cmdRes = null;
      if (cmd.kind === 'combat_potion') {
        cmdRes = await api('/campaigns/' + state.campaignId + '/combat/potion', {});
      } else if (cmd.kind === 'combat_spell') {
        cmdRes = await api('/campaigns/' + state.campaignId + '/combat/spell', cmd.parameters || {});
      } else if (cmd.kind === 'engine') {
        cmdRes = await api('/campaigns/' + state.campaignId + '/commands', {
          request_id: crypto.randomUUID(),
          expected_version: expected,
          action: cmd.parameters,
        });
      } else {
        cmdRes = await api('/campaigns/' + state.campaignId + '/screen/commands', {
          request_id: crypto.randomUUID(),
          expected_version: expected,
          kind: cmd.kind,
          parameters: cmd.parameters || {},
        });
      }
      if (cmdRes && window.soloCombatUI) {
        if (Array.isArray(cmdRes.damages) && cmdRes.damages.length) window.soloCombatUI.showDamages(cmdRes.damages);
        if (state.showRolls !== false && state.effects !== false && Array.isArray(cmdRes.rolls) && cmdRes.rolls.length) window.soloCombatUI.triggerRollModal(cmdRes.rolls);
      }
      await openActiveCampaign();
      if (window.soloSound) window.soloSound.playMasterReply();
    } catch (e) {
      showToast(e.message);
      await openActiveCampaign();
    } finally {
      showTyping(false);
      state.busy = false;
      $('play-send-btn').disabled = false;
    }
  }

  function renderCombatBar() {
    if (window.soloCombatUI) {
      const hero = (state.campaign && state.campaign.state && state.campaign.state.hero) || (state.screen && state.screen.snapshot && state.screen.snapshot.hero) || {};
      window.soloCombatUI.render({
        layoutEl: $('play-layout-grid'),
        initEl: $('play-combat-init'),
        rightTabsEl: $('play-right-tabs'),
        combatPaneEl: $('play-combat-pane'),
        sheetContentEl: $('scene-sheet-content'),
        mobileTabsEl: $('play-mobile-combat-tabs'),
        stageEl: $('play-combat-stage'),
        barEl: $('play-combat-bar'),
        screen: state.screen,
        hero,
        busy: state.busy,
        onExec: runEngineCommand,
        onSelectMap: (mapUrl) => {
          if (!state.campaignId) return;
          api('/campaigns/' + state.campaignId + '/combat/map', { map_url: mapUrl || '' }).catch(() => {});
        },
      });
    }
  }
  window.addEventListener('solo:combat-redraw', () => renderCombatBar());

  function renderPlaySheet(hero) {
    if (!hero) return;
    const hp = Number(hero.hp ?? 0), maxHp = Math.max(1, Number(hero.max_hp ?? 1));
    const pct = Math.max(0, Math.min(100, Math.round((hp / maxHp) * 100)));
    const tier = pct <= 25 ? 'low' : pct <= 55 ? 'warn' : 'ok';
    $('hdr-hp').textContent = `${hp}/${maxHp}`;
    $('hdr-ac').textContent = String(hero.ac ?? '—');

    const ab = hero.abilities || {};
    const abHtml = AB_NAMES.map(([k, short]) => {
      const v = Number(ab[k] ?? 10), m = Math.floor((v - 10) / 2);
      return `<div class="sheet-ab-box"><small>${short}</small><strong>${v} (${m >= 0 ? '+' : '−'}${Math.abs(m)})</strong></div>`;
    }).join('');

    /* Спутники партии (если в кампании больше 1 участника) */
    const party = (state.campaign && state.campaign.state && state.campaign.state.nat20 && state.campaign.state.nat20.party) || [];
    const companions = party.filter((m) => m && m.role !== 'hero' && m.id !== 'hero');
    const partyHtml = companions.length
      ? `<div class="sheet-party"><span class="menu-caption">Спутники (${companions.length})</span>` +
        companions.map((m) => `<div class="sheet-party-row"><b>${esc(m.name)}</b><span>♥ ${esc(m.hp_current ?? m.hp ?? '—')}/${esc(m.hp_max ?? m.max_hp ?? '—')}</span></div>`).join('') +
        `</div>`
      : '';

    let playPortraitHtml = '';
    if (window.soloPortraitMeta) {
      let pMeta = null;
      try {
        const rawP = state.campaignId ? localStorage.getItem('solo-v2-portrait:' + state.campaignId) : null;
        if (rawP) pMeta = JSON.parse(rawP);
      } catch (e) {}
      const build = (state.campaign && state.campaign.state && state.campaign.state.nat20 && state.campaign.state.nat20.definition && state.campaign.state.nat20.definition.build) || {};
      const clsSlug = (pMeta && pMeta.class_slug) || build.class_slug || build.class || hero.class_id || hero.class_name || hero.klass || '';
      const spSlug = (pMeta && pMeta.species_slug) || build.species_slug || hero.species || hero.race || '';
      const spBase = (pMeta && pMeta.species_base) || build.species_base || '';
      const gender = (pMeta && pMeta.gender) || hero.gender || '';
      const pHero = Object.assign({}, hero, { species_base: spBase, species_slug: spSlug, class_slug: clsSlug, gender });
      const pUrl = window.soloPortraitMeta.resolveUrl(pHero, gender, state.campaignId);
      const cm = window.soloPortraitMeta.classMeta(pHero);
      if (pUrl) {
        /* r367-play-sheet-portrait-btn */
        playPortraitHtml =
          `<div class="wiz-portrait-preview play-sheet-portrait" id="play-sheet-portrait-box" role="button" tabindex="0" title="Открыть окно героя и портрет">` +
            `<img class="wiz-portrait-img" src="${pUrl}" alt="Портрет героя" />` +
            `<span class="hero-class-badge"><img src="/static/assets/icons/${cm.icon}.svg?v=r312" alt="" /><span>${esc(cm.label)}</span></span>` +
          `</div>` +
          `<button type="button" id="play-sheet-gen-portrait-btn" class="btn-secondary sheet-portrait-gen-btn">✦ Сгенерировать портрет ИИ</button>`;
      }
    }
    $('scene-sheet-content').innerHTML =
      `<div class="sheet-head-row"><span class="menu-caption">Лист героя</span><span class="menu-caption">Nat20</span></div>` +
      playPortraitHtml +
      `<h2 class="font-book">${esc(hero.name || 'Герой')}</h2>` +
      `<p class="muted">${esc([hero.species || hero.race, hero.class_name || hero.klass, hero.level ? hero.level + '-й уровень' : ''].filter(Boolean).join(' · '))}</p>` +
      `<div class="sheet-vitals-2x2 tabular-nums">` +
        `<div><small>Хиты</small><strong>${hp} / ${maxHp}</strong><progress class="turn-hp-bar" max="100" value="${pct}" data-tier="${tier}"></progress></div>` +
        `<div><small>Защита (КД)</small><strong>${esc(hero.ac ?? '—')}</strong></div>` +
      `</div>` +
      `<div class="sheet-abilities-3x2 tabular-nums">${abHtml}</div>` +
      partyHtml +
      `<p class="muted">Локация: ${esc((state.campaign && state.campaign.state && state.campaign.state.location) || '—')}</p>` +
      (state.levelUpAvailable ? `<div class="sheet-levelup-row"><button type="button" id="btn-sheet-levelup" class="btn-primary sheet-levelup-btn">↑ Поднять уровень${state.levelUpTo ? ' (' + state.levelUpTo + ' ур.)' : ''}</button></div>` : '');
    const heroBg = String(hero.background || '').trim();
    const bgBox = document.createElement('details');
    bgBox.className = 'sheet-backstory-box';
    bgBox.innerHTML =
      `<summary class="sheet-backstory-sum"><span>Предыстория и характер</span><span class="muted">${heroBg ? (heroBg.length + ' зн.') : 'пусто'}</span></summary>` +
      `<div class="sheet-backstory-body">` +
        `<div class="sheet-backstory-view">${heroBg ? esc(heroBg).replace(/\n/g, '<br>') : '<span class="muted">Предыстория пока не заполнена.</span>'}</div>` +
        `<div class="sheet-backstory-controls"><button type="button" class="btn-secondary sheet-bg-edit-btn">✎ Редактировать</button></div>` +
        `<div class="sheet-backstory-editor" hidden>` +
          `<textarea class="field-textarea sheet-bg-textarea" rows="10" maxlength="16000" placeholder="Биография, особенности характера, фразы, зацепки для Мастера…">${esc(heroBg)}</textarea>` +
          `<div class="sheet-backstory-ed-actions">` +
            `<button type="button" class="btn-primary sheet-bg-save-btn">Сохранить</button>` +
            `<button type="button" class="btn-secondary sheet-bg-cancel-btn">Отмена</button>` +
          `</div>` +
        `</div>` +
      `</div>`;
    const sheetRoot = $('scene-sheet-content');
    if (sheetRoot) {
      /* r367-wire-play-portrait */
      const pBox = $('play-sheet-portrait-box');
      if (pBox) {
        const openH = () => { if (window.soloHeroDialog) window.soloHeroDialog.open(state.campaignId); };
        pBox.addEventListener('click', openH);
        pBox.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); openH(); } });
      }
      const pGenBtn = $('play-sheet-gen-portrait-btn');
      if (pGenBtn) {
        let armTimer = null;
        const baseLbl = '✦ Сгенерировать портрет ИИ';
        const disarm = () => {
          if (armTimer) { clearTimeout(armTimer); armTimer = null; }
          delete pGenBtn.dataset.armed;
          pGenBtn.classList.remove('is-confirming');
          if (!pGenBtn.disabled) pGenBtn.textContent = baseLbl;
        };
        pGenBtn.addEventListener('click', async () => {
          if (pGenBtn.disabled || !state.campaignId) return;
          if (pGenBtn.dataset.armed !== '1') {
            pGenBtn.dataset.armed = '1';
            pGenBtn.classList.add('is-confirming');
            pGenBtn.textContent = 'Подтвердить (~7–15 ₽)? Ещё раз';
            showToast('Платный запрос ИИ (~7–15 ₽). Нажмите кнопку ещё раз.');
            armTimer = setTimeout(disarm, 7000);
            return;
          }
          disarm();
          pGenBtn.disabled = true;
          pGenBtn.textContent = '✦ Рисуем портрет…';
          try {
            const g = (hero && hero.gender) || '';
            const res = await api('/campaigns/' + encodeURIComponent(state.campaignId) + '/hero-portrait/generate', { gender: g });
            if (!res || !res.url) throw new Error('Сервер не вернул адрес портрета.');
            if (state.campaign && state.campaign.state && state.campaign.state.hero) {
              state.campaign.state.hero.custom_portrait_url = res.url;
            }
            try {
              const k = 'solo-v2-portrait:' + state.campaignId;
              const prev = JSON.parse(localStorage.getItem(k) || '{}');
              prev.custom_url = res.url;
              if (g) prev.gender = g;
              localStorage.setItem(k, JSON.stringify(prev));
            } catch (_e) {}
            showToast('Новый портрет героя готов!');
            window.dispatchEvent(new CustomEvent('solo:portrait-updated', { detail: { url: res.url, gender: g, campaignId: state.campaignId } }));
          } catch (err) {
            showToast((err && err.message) || 'Не удалось сгенерировать портрет.');
            pGenBtn.disabled = false;
            pGenBtn.textContent = baseLbl;
          }
        });
      }
      const luBtn = sheetRoot.querySelector('#btn-sheet-levelup');
      if (luBtn) luBtn.addEventListener('click', () => openLevelUpModal());
      sheetRoot.append(bgBox);
      const editBtn = bgBox.querySelector('.sheet-bg-edit-btn');
      const editorEl = bgBox.querySelector('.sheet-backstory-editor');
      const viewEl = bgBox.querySelector('.sheet-backstory-view');
      const ctrlEl = bgBox.querySelector('.sheet-backstory-controls');
      const taEl = bgBox.querySelector('.sheet-bg-textarea');
      const saveBtn = bgBox.querySelector('.sheet-bg-save-btn');
      const cancelBtn = bgBox.querySelector('.sheet-bg-cancel-btn');
      if (editBtn && editorEl && viewEl && ctrlEl) {
        editBtn.addEventListener('click', () => {
          viewEl.hidden = true;
          ctrlEl.hidden = true;
          editorEl.hidden = false;
          if (taEl) taEl.focus();
        });
      }
      if (cancelBtn && editorEl && viewEl && ctrlEl) {
        cancelBtn.addEventListener('click', () => {
          editorEl.hidden = true;
          viewEl.hidden = false;
          ctrlEl.hidden = false;
        });
      }
      if (saveBtn && taEl) {
        saveBtn.addEventListener('click', async () => {
          if (!state.campaignId) return;
          saveBtn.disabled = true;
          try {
            const nextText = taEl.value.trim();
            await api('/campaigns/' + state.campaignId + '/hero-background', { background: nextText }, 'PUT');
            if (state.campaign && state.campaign.state && state.campaign.state.hero) {
              state.campaign.state.hero.background = nextText;
            }
            if (state.screen && state.screen.snapshot && state.screen.snapshot.hero) {
              state.screen.snapshot.hero.background = nextText;
            }
            showToast('Предыстория героя сохранена.');
            renderPlaySheet((state.campaign && state.campaign.state && state.campaign.state.hero) || hero);
          } catch (e) {
            showToast(e.message);
          } finally {
            saveBtn.disabled = false;
          }
        });
      }
    }
  }

  function _splitLongBlock(block) {
    const t = String(block || '').trim();
    if (t.length <= 420) return [t];
    // Split long wall-of-text into readable 3-sentence paragraphs without breaking inside «...»
    const out = [];
    let buf = '';
    let sentCount = 0;
    let inQuote = false;
    for (let i = 0; i < t.length; i++) {
      const ch = t[i];
      if (ch === '«') inQuote = true;
      else if (ch === '»') inQuote = false;
      buf += ch;
      const isEnd = (ch === '.' || ch === '!' || ch === '?' || ch === '…');
      const nextCh = t[i + 1] || '';
      const afterNext = t[i + 2] || '';
      if (isEnd && !inQuote && (nextCh === ' ' || nextCh === '') && (!afterNext || /[А-ЯЁA-Z«—*"]/.test(afterNext))) {
        sentCount += 1;
        if (sentCount >= 3 && buf.length >= 220 && (t.length - i) > 110) {
          out.push(buf.trim());
          buf = '';
          sentCount = 0;
        }
      }
    }
    if (buf.trim()) out.push(buf.trim());
    return out.length ? out : [t];
  }

  function _inlineNarrative(rawText) {
    let h = esc(rawText);
    // Bold **...** then italic *...*
    h = h.replace(/\*\*([^\n*]+?)\*\*/g, '<strong>$1</strong>');
    h = h.replace(/(^|[^*])\*([^\n*]+?)\*(?!\*)/g, '$1<em class="nar-em">$2</em>');
    // Highlight inline quoted speech «...»
    h = h.replace(/«([^»\n]{2,260})»/g, '<span class="nar-quote">«$1»</span>');
    return h;
  }

  function extractAssetMarkers(raw) {
    const ids = [];
    const cleaned = String(raw || '').replace(/\[\[SHOW_ASSET:([a-zA-Z0-9_-]{2,64})\]\]/g, (_m, id) => {
      if (!ids.includes(id)) ids.push(id);
      return '';
    }).trim();
    return { cleaned, ids };
  }

  function mountChatHandouts(articleEl, ids) {
    if (!articleEl || !ids || !ids.length) return;
    const assets = (state.campaign && state.campaign.state && state.campaign.state.campaign_assets) || [];
    if (!assets.length) return;
    const matched = ids.map((id) => assets.find((a) => a && a.id === id)).filter(Boolean);
    if (!matched.length) return;
    const strip = document.createElement('div');
    strip.className = 'chat-handouts-strip';
    for (const a of matched) {
      const card = document.createElement('button');
      card.type = 'button';
      card.className = 'chat-handout-card';
      card.innerHTML =
        `<img class="chat-handout-thumb" src="${esc(a.url)}" alt="${esc(a.title || 'Материал')}" loading="lazy" />` +
        `<div class="chat-handout-meta">` +
          `<span class="wb-asset-badge">${esc(a.kind_label || a.kind || 'Материал')}</span>` +
          `<strong>${esc(a.title || 'Раздатка')}</strong>` +
          (a.player_caption ? `<span class="chat-handout-cap">${esc(a.player_caption)}</span>` : '') +
        `</div>`;
      card.addEventListener('click', () => {
        if (window.soloWorldBuilder && typeof window.soloWorldBuilder.openLightbox === 'function') {
          window.soloWorldBuilder.openLightbox(a);
        }
      });
      strip.append(card);
    }
    articleEl.append(strip);
  }

  function formatNarrativeHtml(raw) {
    const norm = String(raw || '')
      .replace(/\[\[SHOW_ASSET:[a-zA-Z0-9_-]{0,64}\]?\]?/g, '')
      .replace(/\[\[(?:NPC_REL|NPC_FACT|QUEST|MILESTONE|SET_SCENE|MEMORY|COMPANION_REACT|OPEN_SHOP|CLOSE_SHOP|GOLD):[^\]]{0,420}\]?\]?/gi, '')
      .replace(/\[\[(?:NPC_REL|NPC_FACT|QUEST|MILESTONE|SET_SCENE|MEMORY|COMPANION_REACT|OPEN_SHOP|CLOSE_SHOP|GOLD|SHOW_ASSET)[^\]]*$/gi, '')
      .replace(/\r\n?/g, '\n').trim();
    if (!norm) return '';
    // Split on blank lines first, then single lines when a line starts with dialogue dash or heading
    const rawBlocks = [];
    for (const chunk of norm.split(/\n\s*\n+/)) {
      const lines = chunk.split('\n').map((l) => l.trim()).filter(Boolean);
      let acc = '';
      for (const line of lines) {
        const isDialLine = /^(?:[—–-]\s*|«|[А-ЯЁA-Z][^:.!?]{1,28}:\s*[«"])/.test(line);
        if (isDialLine) {
          if (acc) { rawBlocks.push(..._splitLongBlock(acc)); acc = ''; }
          rawBlocks.push(line);
        } else {
          acc = acc ? (acc + ' ' + line) : line;
        }
      }
      if (acc) rawBlocks.push(..._splitLongBlock(acc));
    }

    const total = rawBlocks.length;
    return rawBlocks.map((blk, idx) => {
      const trimmed = blk.trim();
      if (!trimmed) return '';
      // Markdown heading
      if (/^#{1,3}\s+/.test(trimmed)) {
        return `<h4 class="nar-heading">${_inlineNarrative(trimmed.replace(/^#{1,3}\s+/, ''))}</h4>`;
      }
      // Dialogue line: starts with — / – / « or "Имя: «..."
      if (/^(?:[—–]\s*|«|[А-ЯЁA-Z][^:.!?]{1,28}:\s*[«"])/.test(trimmed)) {
        const speakerMatch = trimmed.match(/^([А-ЯЁA-Z][^:.!?]{1,28}):\s*(.+)$/);
        if (speakerMatch) {
          return `<p class="nar-dialogue"><span class="nar-speaker-inline">${esc(speakerMatch[1])}:</span> ${_inlineNarrative(speakerMatch[2])}</p>`;
        }
        return `<p class="nar-dialogue">${_inlineNarrative(trimmed)}</p>`;
      }
      // Pure thought / whisper paragraph (*...*)
      if (/^\*[^*].*[^*]\*$/.test(trimmed)) {
        return `<p class="nar-thought">${_inlineNarrative(trimmed)}</p>`;
      }
      // Final short question prompt ("Что вы делаете?")
      if (idx === total - 1 && total > 1 && trimmed.length <= 130 && trimmed.endsWith('?')) {
        return `<p class="nar-prompt">${_inlineNarrative(trimmed)}</p>`;
      }
      return `<p class="nar-para">${_inlineNarrative(trimmed)}</p>`;
    }).join('');
  }

  function extractPublicRoll(h, results) {
    const isVisibleRoll = (obj) => Boolean(
      obj && typeof obj === 'object'
      && (obj.dice || obj.dice_list || obj.type === 'check')
      && !obj.hidden
      && obj.visibility !== 'gm'
    );
    if (h && isVisibleRoll(h.roll)) return h.roll;
    for (const r of (results || [])) {
      if (!r || typeof r !== 'object') continue;
      if (isVisibleRoll(r.roll)) return r.roll;
      if (isVisibleRoll(r)) return r;
    }
    return null;
  }

  function renderPlayScreen(scrollBottom) {
    const camp = state.campaign;
    if (!camp || !camp.state) return;
    const st = camp.state;
    const hero = st.hero || {};
    const place = (st.locations || []).find((l) => l.name === st.location) || {};

    $('journey-title').textContent = camp.name + (place.name ? ' · ' + place.name : '');
    $('mobile-campaign-name').textContent = camp.name;
    $('mobile-scene-sub').textContent = place.name || '';
    $('play-turn-note').textContent = `ход ${st.turn ?? 0} · сохранено`;
    renderPlaySheet(hero);
    if (peaceRightTab === 'journal') loadSceneJournal();
    renderCombatBar();

    const inner = $('play-feed-inner');
    inner.replaceChildren();

    const opening = [place.public_scene || place.description, ...(place.facts || [])].filter(Boolean).join('\n\n');
    const history = (camp.history || []).filter((h) => !h.undone);
    if (opening && !history.some((h) => ['prepared-world', 'lantern-install'].includes(String(h.request_id || '')))) {
      const art = document.createElement('article');
      art.className = 'turn-article';
      art.innerHTML = `<div class="turn-speaker">МАСТЕР · ${esc((place.name || 'СЦЕНА').toUpperCase())}</div><div class="turn-prose is-formatted">${formatNarrativeHtml(opening)}</div>`;
      inner.append(art);
    }

    for (const h of history) {
      const results = h.results || [];
      const origStr = String(h.original || h.input || '').trim();
      const isInvService = origStr.startsWith('Инвентарь:')
        || (results.length > 0 && results.every((r) => r && r.kind === 'inventory') && !h.narrative);
      if (isInvService) continue;

      const proseText = String(h.narrative || results.map((r) => r.reply || r.text || r.formula || '').filter(Boolean).join('\n') || '').trim();
      const rollObjCheck = extractPublicRoll(h, results);
      if (!proseText && !rollObjCheck && !(h.input && String(h.input).trim())) continue;
      if (!h.narrative && /^(?:.+ экипировано\.|Снаряжение снято\.|Ход зафиксирован\.)$/.test(proseText)) continue;

      if (h.input && String(h.input).trim()) {
        const pArt = document.createElement('article');
        pArt.className = 'turn-article is-player';
        pArt.innerHTML = `<div class="turn-speaker">${esc((hero.name || 'ГЕРОЙ').toUpperCase())}</div><div class="turn-prose">${esc(h.input)}</div>`;
        inner.append(pArt);
      }
      if (!proseText && !rollObjCheck) continue;
      const mArt = document.createElement('article');
      mArt.className = 'turn-article';
      const isOoc = results.some((r) => r && r.ooc);
      if (isOoc) mArt.classList.add('is-ooc');
      const _am = extractAssetMarkers(proseText);
      mArt.innerHTML = `<div class="turn-speaker">${isOoc ? 'МАСТЕР · ВНЕ РОЛИ' : 'МАСТЕР'}</div><div class="turn-prose is-formatted">${formatNarrativeHtml(_am.cleaned)}</div>`;
      if (_am.ids.length) mountChatHandouts(mArt, _am.ids);

      const rollObj = extractPublicRoll(h, results);
      if (rollObj && state.showRolls !== false) {
        const fresh = rollsPrimed && !shownRollIds.has(h.id);
        shownRollIds.add(h.id);
        if (state.effects !== false && window.soloD20) {
          const built = window.soloD20.buildCardNode(rollObj, { showDetailsButton: true });
          mArt.append(built.card);
          window.soloD20.mount(built.card, rollObj, fresh);
        } else {
          const diceArr = Array.isArray(rollObj.dice) ? rollObj.dice : [];
          const modN = Number(rollObj.modifier || 0);
          const modStr = modN > 0 ? ` + ${modN}` : (modN < 0 ? ` − ${Math.abs(modN)}` : '');
          const diceStr = diceArr.length > 1 ? `[${diceArr.join(', ')}]` : (diceArr.length === 1 ? String(diceArr[0]) : '');
          const totalStr = rollObj.total != null ? String(rollObj.total) : '';
          const dcStr = rollObj.dc != null ? ` против Сл ${rollObj.dc}` : '';
          const verdict = rollObj.crit ? 'Критический успех' : (rollObj.fumble ? 'Критический провал' : (rollObj.success === true ? 'Успех' : (rollObj.success === false ? 'Провал' : '')));
          const outcomeCls = rollObj.crit ? 'is-crit' : (rollObj.success === true ? 'is-success' : (rollObj.success === false ? 'is-fail' : ''));
          const line = document.createElement('div');
          line.className = 'roll-text-line tabular-nums ' + outcomeCls;
          line.innerHTML =
            `<span class="roll-text-label">${esc(rollObj.label || 'Проверка')}</span>` +
            `<span class="roll-text-math">${esc(diceStr + modStr)}${totalStr ? ' = <strong>' + esc(totalStr) + '</strong>' : ''}${esc(dcStr)}</span>` +
            (verdict ? `<span class="roll-text-verdict">${esc(verdict)}</span>` : '');
          mArt.append(line);
        }
      }
      inner.append(mArt);
    }

    const openClar = (camp.conversation || [])
      .filter((c) => c && c.kind === 'clarification' && c.status === 'open' && !c.journal_event && c.reply)
      .slice(-1)[0];
    if (openClar) {
      if (openClar.original && String(openClar.original).trim()) {
        const pClar = document.createElement('article');
        pClar.className = 'turn-article is-player';
        pClar.innerHTML = `<div class="turn-speaker">${esc((hero.name || 'ГЕРОЙ').toUpperCase())}</div><div class="turn-prose">${esc(openClar.original)}</div>`;
        inner.append(pClar);
      }
      const mClar = document.createElement('article');
      mClar.className = 'turn-article';
      mClar.dataset.clarificationId = String(openClar.id || 'open');
      const _amc = extractAssetMarkers(String(openClar.reply));
      mClar.innerHTML = `<div class="turn-speaker">МАСТЕР · УТОЧНЕНИЕ</div><div class="turn-prose is-formatted">${formatNarrativeHtml(_amc.cleaned)}</div>`;
      if (_amc.ids.length) mountChatHandouts(mClar, _amc.ids);
      inner.append(mClar);
    }

    if (scrollBottom) {
      const feed = $('play-feed');
      feed.scrollTop = feed.scrollHeight;
    }
    syncChatScroll();
  }

  function showTyping(on) {
    const inner = $('play-feed-inner');
    let node = $('solo-typing-v2');
    if (on) {
      if (!node) {
        node = document.createElement('div');
        node.id = 'solo-typing-v2';
        node.className = 'solo-typing';
        node.innerHTML = '<span class="solo-typing__sparks" aria-hidden="true"><span class="solo-typing__spark"></span><span class="solo-typing__spark"></span><span class="solo-typing__spark"></span></span><span>Мастер плетёт сцену…</span>';
        inner.append(node);
      }
      $('play-feed').scrollTop = $('play-feed').scrollHeight;
    } else if (node) {
      node.remove();
    }
  }

  $('play-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (state.busy || !state.campaign) return;
    const inp = $('play-input');
    const text = inp.value.trim();
    if (!text) return;
    state.busy = true;
    $('play-send-btn').disabled = true;
    inp.value = '';
    const pArt = document.createElement('article');
    pArt.className = 'turn-article is-player';
    pArt.innerHTML = `<div class="turn-speaker">${esc(((state.campaign.state && state.campaign.state.hero && state.campaign.state.hero.name) || 'ГЕРОЙ').toUpperCase())}</div><div class="turn-prose">${esc(text)}</div>`;
    $('play-feed-inner').append(pArt);
    showTyping(true);
    try {
      const selTarget = (window.soloCombatUI && typeof window.soloCombatUI.getSelectedTargetId === 'function')
        ? window.soloCombatUI.getSelectedTargetId()
        : null;
      const bodyPayload = {
        request_id: crypto.randomUUID(),
        text,
        expected_version: state.campaign.version,
      };
      if (selTarget) bodyPayload.selected_target = selTarget;
      let turnRes = null;
      let streamArt = null;
      let streamProse = null;
      let streamBuf = '';
      try {
        const sRes = await fetch('/api/campaigns/' + state.campaignId + '/command-turn/stream', {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(bodyPayload),
        });
        if (!sRes.ok || !sRes.body) throw new Error('stream_fallback');
        const reader = sRes.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let sseBuf = '';
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          sseBuf += decoder.decode(value, { stream: true });
          const parts = sseBuf.split('\n\n');
          sseBuf = parts.pop() || '';
          for (const part of parts) {
            const line = part.split('\n').find((l) => l.startsWith('data: '));
            if (!line) continue;
            let msg = null;
            try { msg = JSON.parse(line.slice(6)); } catch (_e) { continue; }
            if (msg.type === 'reset') {
              streamBuf = '';
              if (streamProse) streamProse.innerHTML = '';
            } else if (msg.type === 'delta' && msg.text) {
              if (!streamArt) {
                showTyping(false);
                streamArt = document.createElement('article');
                streamArt.className = 'turn-article is-streaming';
                streamArt.innerHTML = '<div class="turn-speaker">МАСТЕР</div><div class="turn-prose is-formatted"></div>';
                $('play-feed-inner').append(streamArt);
                streamProse = streamArt.querySelector('.turn-prose');
              }
              streamBuf += msg.text;
              if (streamProse) streamProse.innerHTML = formatNarrativeHtml(streamBuf) + '<span class="stream-caret" aria-hidden="true"></span>';
              const feed = $('play-feed');
              if (feed) feed.scrollTop = feed.scrollHeight;
            } else if (msg.type === 'done') {
              turnRes = msg.result;
            } else if (msg.type === 'error') {
              throw new Error(msg.message || 'Ошибка ответа Мастера');
            }
          }
        }
        if (streamArt) streamArt.classList.remove('is-streaming');
      } catch (sErr) {
        if (streamArt) streamArt.remove();
        if (String(sErr && sErr.message) === 'stream_fallback') {
          turnRes = await api('/campaigns/' + state.campaignId + '/command-turn', bodyPayload);
        } else {
          throw sErr;
        }
      }
      if (turnRes && window.soloCombatUI) {
        if (Array.isArray(turnRes.damages) && turnRes.damages.length) window.soloCombatUI.showDamages(turnRes.damages);
        if (state.showRolls !== false && state.effects !== false && Array.isArray(turnRes.rolls) && turnRes.rolls.length) window.soloCombatUI.triggerRollModal(turnRes.rolls);
      }
      await openActiveCampaign();
      if (turnRes && window.SoloDirectorUI && Array.isArray(turnRes.director_changes) && turnRes.director_changes.length) {
        window.SoloDirectorUI.showChanges(turnRes.director_changes);
      }
      if (turnRes && (!Array.isArray(turnRes.events) || !turnRes.events.length) && turnRes.narrative && !(turnRes.status === 'clarification' && $('play-feed-inner').querySelector('[data-clarification-id]'))) {
        const inner = $('play-feed-inner');
        const heroName = ((state.campaign && state.campaign.state && state.campaign.state.hero && state.campaign.state.hero.name) || 'ГЕРОЙ').toUpperCase();
        const pEcho = document.createElement('article');
        pEcho.className = 'turn-article is-player';
        pEcho.innerHTML = `<div class="turn-speaker">${esc(heroName)}</div><div class="turn-prose">${esc(text)}</div>`;
        inner.append(pEcho);
        const mEcho = document.createElement('article');
        mEcho.className = 'turn-article';
        const label = turnRes.status === 'clarification' ? 'МАСТЕР · УТОЧНЕНИЕ' : 'МАСТЕР';
        const _am = extractAssetMarkers(String(turnRes.narrative));
        mEcho.innerHTML = `<div class="turn-speaker">${label}</div><div class="turn-prose is-formatted">${formatNarrativeHtml(_am.cleaned)}</div>`;
        if (_am.ids.length) mountChatHandouts(mEcho, _am.ids);
        inner.append(mEcho);
        const feed = $('play-feed');
        if (feed) feed.scrollTop = feed.scrollHeight;
      }
      if (window.soloSound) window.soloSound.playMasterReply();
    } catch (err) {
      showToast(err.message);
      await openActiveCampaign();
    } finally {
      showTyping(false);
      state.busy = false;
      $('play-send-btn').disabled = false;
      inp.focus();
    }
  });

  $('play-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      $('play-form').requestSubmit();
    }
  });

  function applySceneSheetVisibility(visible) {
    state.sceneSheetVisible = Boolean(visible);
    localStorage.setItem('solo-sheet-visible', state.sceneSheetVisible ? 'on' : 'off');
    const grid = $('play-layout-grid');
    const sheet = $('scene-character-sheet');
    const btn = $('scene-sheet-toggle');
    if (grid) grid.classList.toggle('scene-sheet-hidden', !state.sceneSheetVisible);
    if (sheet) {
      sheet.hidden = false;
      sheet.setAttribute('aria-hidden', String(!state.sceneSheetVisible));
    }
    if (btn) {
      const label = state.sceneSheetVisible ? 'Скрыть боковую панель' : 'Показать боковую панель';
      btn.setAttribute('aria-expanded', String(state.sceneSheetVisible));
      btn.setAttribute('aria-label', label);
      btn.title = label;
    }
  }
  applySceneSheetVisibility(state.sceneSheetVisible);

  function applyHeaderVisibility(visible) {
    state.headerVisible = Boolean(visible);
    localStorage.setItem('solo-header-visible', state.headerVisible ? 'on' : 'off');
    document.body.classList.toggle('header-hidden', !state.headerVisible);
    const hdr = document.querySelector('.app-header');
    if (hdr) {
      hdr.setAttribute('aria-hidden', String(!state.headerVisible));
      if (!state.headerVisible) {
        hdr.querySelectorAll('details[open]').forEach((d) => d.removeAttribute('open'));
      }
    }
    const btn = $('header-collapse-toggle');
    if (btn) {
      const label = state.headerVisible ? 'Скрыть верхнюю панель' : 'Показать верхнюю панель';
      btn.setAttribute('aria-expanded', String(state.headerVisible));
      btn.setAttribute('aria-label', label);
      btn.title = label;
    }
  }
  applyHeaderVisibility(state.headerVisible);
  if ($('header-collapse-toggle')) {
    $('header-collapse-toggle').addEventListener('click', () => {
      applyHeaderVisibility(!state.headerVisible);
    });
  }

  $('scene-sheet-toggle').addEventListener('click', () => {
    applySceneSheetVisibility(!state.sceneSheetVisible);
  });

  if ($('btn-play-materials')) {
    $('btn-play-materials').hidden = false;
    $('btn-play-materials').addEventListener('click', () => {
      if (window.soloWorldBuilder && state.campaignId) window.soloWorldBuilder.openCampaignMaterials(state.campaignId);
    });
  }
    if ($('btn-play-gm-settings')) {
    $('btn-play-gm-settings').addEventListener('click', () => {
      navigate('settings', { tab: 'cloud' });
    });
  }
  if ($('btn-play-undo')) {
    $('btn-play-undo').addEventListener('click', async () => {
      if (state.busy || !state.campaignId) return;
      state.busy = true;
      $('btn-play-undo').disabled = true;
      try {
        await api('/campaigns/' + state.campaignId + '/undo', {});
        await openActiveCampaign();
        showToast('Последний ход отменён.');
      } catch (e) {
        showToast(e.message);
      } finally {
        state.busy = false;
        $('btn-play-undo').disabled = false;
      }
    });
  }
  if ($('btn-play-reroll')) {
    $('btn-play-reroll').addEventListener('click', async () => {
      if (state.busy || !state.campaignId) return;
      state.busy = true;
      $('btn-play-reroll').disabled = true;
      showTyping(true);
      try {
        await api('/campaigns/' + state.campaignId + '/reroll-last', {});
        await openActiveCampaign();
        if (window.soloSound) window.soloSound.playMasterReply();
        showToast('Мастер пересказал сцену иначе.');
      } catch (e) {
        showToast(e.message);
      } finally {
        showTyping(false);
        state.busy = false;
        $('btn-play-reroll').disabled = false;
      }
    });
  }
  const openHero = () => { if (window.soloHeroDialog) window.soloHeroDialog.open(state.campaignId); };
  $('btn-open-hero').addEventListener('click', openHero);
  $('mobile-open-hero').addEventListener('click', () => { setMobileMenu(false); openHero(); });

  function syncChatScroll() {
    const f = $('play-feed');
    $('chat-jump-latest').hidden = f.scrollHeight - f.clientHeight - f.scrollTop < 120;
  }
  $('play-feed').addEventListener('scroll', syncChatScroll, { passive: true });
  $('chat-jump-latest').addEventListener('click', () => {
    $('play-feed').scrollTo({ top: $('play-feed').scrollHeight, behavior: state.effects ? 'smooth' : 'auto' });
  });

  /* ── 10. Настройки приложения (4 вкладки + реальный API) ────────────────── */
  function activateSettingsTab(tabId) {
    document.querySelectorAll('.stab-btn').forEach((b) => {
      b.setAttribute('aria-selected', String(b.dataset.stab === tabId));
    });
    document.querySelectorAll('.spane').forEach((p) => {
      p.hidden = p.id !== 'spane-' + tabId;
    });
  }
  document.querySelectorAll('.stab-btn').forEach((b) => b.addEventListener('click', () => activateSettingsTab(b.dataset.stab)));

  async function syncSettingsScreen() {
    try {
      const h = await api('/health');
      $('set-cloud-status').textContent = 'Активный провайдер: ' + ((h.llm && h.llm.result) || 'не настроен') + ' · сборка ' + (h.commit || '');
      $('welcome-llm-note').textContent = ((h.llm && h.llm.result) || 'Облачный Мастер') + ' · движок Nat20';
    } catch (e) {}
    const getRoutingVal = () => {
      const checked = document.querySelector('input[name="gm-routing"]:checked');
      return (checked && checked.value) || 'hybrid';
    };
    const updateActiveBadge = (routing) => {
      const badge = $('gm-active-badge');
      if (!badge) return;
      badge.textContent = routing === 'secondary' ? 'Venice (Без цензуры)' : (routing === 'primary' ? 'DeepSeek Primary' : 'Умный дуэт');
    };
    const fillMasterForm = (m) => {
      if (!m) return;
      if ($('set-tone')) $('set-tone').value = m.tone || 'classic';
      if ($('set-focus')) $('set-focus').value = m.focus || 'balanced';
      if ($('set-mode')) $('set-mode').value = m.mode || 'Balanced';
      if ($('set-initiative')) $('set-initiative').value = m.initiative || 'balanced';
      if ($('set-gore')) $('set-gore').value = m.gore_detail || 'medium';
      if ($('set-romance')) $('set-romance').value = m.romance_detail || 'умеренно';
      if ($('set-lethal')) $('set-lethal').checked = Boolean(m.declared_lethal_risk);
      if ($('set-hide-mech')) $('set-hide-mech').checked = Boolean(m.hide_mechanics);
      if ($('set-style')) $('set-style').value = m.style || '';
      if ($('set-char-prompt')) $('set-char-prompt').value = m.character_prompt || '';
      if ($('set-instructions')) $('set-instructions').value = m.instructions || '';
      if ($('set-boundaries')) $('set-boundaries').value = m.boundaries || '';
      if ($('set-narrative-mode')) $('set-narrative-mode').value = m.narrative_mode || 'auto';
      if ($('set-temperature')) $('set-temperature').value = String(m.temperature ?? 0.7);
      if ($('set-max-tokens')) $('set-max-tokens').value = String(m.max_tokens ?? 360);
      const routing = m.model_routing || 'hybrid';
      document.querySelectorAll('input[name="gm-routing"]').forEach((r) => { r.checked = (r.value === routing); });
      updateActiveBadge(routing);
    };
    const collectMasterForm = () => {
      const base = (state.campaign && state.campaign.master) ? { ...state.campaign.master } : {};
      const tempVal = parseFloat($('set-temperature') ? $('set-temperature').value : '0.7');
      const tokVal = parseInt($('set-max-tokens') ? $('set-max-tokens').value : '360', 10);
      return {
        ...base,
        tone: $('set-tone') ? $('set-tone').value : 'classic',
        focus: $('set-focus') ? $('set-focus').value : 'balanced',
        mode: $('set-mode') ? $('set-mode').value : 'Balanced',
        initiative: $('set-initiative') ? $('set-initiative').value : 'balanced',
        gore_detail: $('set-gore') ? $('set-gore').value : 'medium',
        romance_detail: $('set-romance') ? $('set-romance').value : 'умеренно',
        declared_lethal_risk: Boolean($('set-lethal') && $('set-lethal').checked),
        hide_mechanics: Boolean($('set-hide-mech') && $('set-hide-mech').checked),
        style: $('set-style') ? $('set-style').value.trim() : '',
        character_prompt: $('set-char-prompt') ? $('set-char-prompt').value.trim() : '',
        instructions: $('set-instructions') ? $('set-instructions').value.trim() : '',
        boundaries: $('set-boundaries') ? $('set-boundaries').value.trim() : '',
        model_routing: getRoutingVal(),
        narrative_mode: $('set-narrative-mode') ? $('set-narrative-mode').value : 'auto',
        temperature: Number.isFinite(tempVal) ? Math.max(0.1, Math.min(1.3, tempVal)) : 0.7,
        max_tokens: Number.isFinite(tokVal) ? Math.max(120, Math.min(2048, tokVal)) : 360,
      };
    };
    state._collectMasterForm = collectMasterForm;
    state._fillMasterForm = fillMasterForm;
    state._updateActiveBadge = updateActiveBadge;

    if (state.campaign && state.campaign.master) fillMasterForm(state.campaign.master);
    try {
      if (!state.gmPresets) {
        const pr = await api('/master/presets');
        state.gmPresets = (pr && pr.presets) || [];
      }
      const grid = $('gm-presets-grid');
      if (grid && state.gmPresets.length) {
        grid.replaceChildren();
        const curName = (state.campaign && state.campaign.master && state.campaign.master.profile_name) || '';
        state.gmPresets.forEach((preset) => {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'gm-preset-card' + (curName === preset.name ? ' is-active' : '');
          btn.innerHTML =
            `<span class="gm-preset-badge">${esc(preset.badge || '')}</span>` +
            `<strong class="gm-preset-name">${esc(preset.name)}</strong>` +
            `<span class="gm-preset-desc">${esc(preset.summary || '')}</span>`;
          btn.addEventListener('click', () => {
            grid.querySelectorAll('.gm-preset-card').forEach((c) => c.classList.remove('is-active'));
            btn.classList.add('is-active');
            fillMasterForm({ ...(state.campaign && state.campaign.master ? state.campaign.master : {}), ...preset.values });
            showToast(`Выбран архетип «${preset.name}». Нажмите «Сохранить» или проверьте голос.`);
          });
          grid.append(btn);
        });
      }
    } catch (e) {}
    try {
      const profData = await api('/ai/profiles');
      const list = profData.profiles || [];
      const activeProf = list.find((p) => p.id === profData.active) || list[0] || null;
      state.activeCloudProfile = activeProf;
      if (activeProf) {
        $('set-provider-name').value = activeProf.provider || '';
        $('set-base-url').value = activeProf.base_url || '';
        $('set-model-name').value = (activeProf.narrator && activeProf.narrator.model) || '';
        if ($('set-secondary-model')) $('set-secondary-model').value = (activeProf.secondary_narrator && activeProf.secondary_narrator.model) || '';
        $('set-day-budget').value = activeProf.day_budget != null ? String(activeProf.day_budget) : '';
      }
    } catch (e) {}
    try {
      const auth = await api('/auth/status');
      if (auth && auth.enabled && auth.authenticated) {
        $('set-auth-box').hidden = false;
        $('mobile-logout-form').hidden = false;
        $('set-auth-user').textContent = 'Вы вошли как: ' + ((auth.user && auth.user.username) || 'владелец');
      }
    } catch (e) {}
  }

  document.querySelectorAll('input[name="gm-routing"]').forEach((r) => {
    r.addEventListener('change', () => { if (state._updateActiveBadge) state._updateActiveBadge(r.value); });
  });

  $('set-save-master').addEventListener('click', async () => {
    if (!state.campaign) { showToast('Сначала откройте кампанию.'); return; }
    try {
      const m = state._collectMasterForm ? state._collectMasterForm() : { ...state.campaign.master };
      await api('/campaigns/' + state.campaignId + '/master', m, 'PUT');
      state.campaign.master = m;
      showToast('Поведение Мастера сохранено и активно.');
    } catch (e) { showToast(e.message); }
  });

  if ($('set-probe-duo')) {
    $('set-probe-duo').addEventListener('click', async () => {
      const btn = $('set-probe-duo');
      const box = $('gm-duo-status');
      btn.disabled = true;
      btn.textContent = 'Проверяем обе модели…';
      box.hidden = false;
      box.innerHTML = '<span class="gm-model-chip">Пингуем DeepSeek + Venice…</span>';
      try {
        const r = await api('/master/probe-duo', {});
        const mkChip = (label, info) => info && info.ok
          ? `<span class="gm-model-chip is-ok">✓ ${esc(label)}: ${esc(info.model || '')} (${info.latency_ms} мс)</span>`
          : `<span class="gm-model-chip is-err">✕ ${esc(label)}: ${esc((info && info.error) || 'недоступна')}</span>`;
        box.innerHTML = mkChip('Основная', r.primary) + mkChip('Без цензуры', r.secondary);
      } catch (e) {
        box.innerHTML = `<span class="gm-model-chip is-err">Ошибка проверки: ${esc(e.message)}</span>`;
      } finally {
        btn.disabled = false;
        btn.textContent = 'Проверить обе модели';
      }
    });
  }

  if ($('gm-preview-btn')) {
    $('gm-preview-btn').addEventListener('click', async () => {
      const btn = $('gm-preview-btn');
      const out = $('gm-preview-out');
      const meta = $('gm-preview-meta');
      const txt = $('gm-preview-text');
      btn.disabled = true;
      btn.textContent = 'Мастер говорит…';
      out.hidden = false;
      meta.textContent = 'Генерируем пробу голоса…';
      txt.textContent = '';
      try {
        const master = state._collectMasterForm ? state._collectMasterForm() : {};
        const scene = $('gm-preview-scene') ? $('gm-preview-scene').value : 'tavern';
        const res = await api('/master/preview', { scene, master });
        const roleLabel = res.role === 'secondary'
          ? 'Venice Uncensored' + (res.fallback_triggered ? ' (авто-перехват отказа)' : ' (проактивный дуэт)')
          : 'DeepSeek Primary';
        meta.textContent = `${roleLabel} · ${res.model || ''} · ${res.latency_ms || 0} мс`;
        txt.textContent = res.text || '(пустой ответ)';
      } catch (e) {
        meta.textContent = 'Не удалось получить пробу голоса';
        txt.textContent = e.message;
      } finally {
        btn.disabled = false;
        btn.textContent = 'Послушать голос';
      }
    });
  }

  $('set-save-cloud').addEventListener('click', async () => {
    const p = state.activeCloudProfile;
    if (!p) { showToast('Активный профиль подключения не найден.'); return; }
    try {
      const updated = JSON.parse(JSON.stringify(p));
      updated.provider = $('set-provider-name').value.trim() || updated.provider;
      updated.base_url = $('set-base-url').value.trim() || updated.base_url;
      if (updated.narrator) updated.narrator.model = $('set-model-name').value.trim() || updated.narrator.model;
      if (updated.secondary_narrator && $('set-secondary-model') && $('set-secondary-model').value.trim()) {
        updated.secondary_narrator.model = $('set-secondary-model').value.trim();
      }
      const bud = $('set-day-budget').value.trim();
      updated.day_budget = bud === '' ? null : Number(bud);
      await api('/ai/profiles', updated);
      const newKey = $('set-api-key').value.trim();
      if (newKey) {
        await api('/ai/profiles/' + encodeURIComponent(updated.id) + '/key', { api_key: newKey }, 'PUT');
        $('set-api-key').value = '';
      }
      state.activeCloudProfile = updated;
      showToast('Параметры подключения API сохранены.');
      syncSettingsScreen();
    } catch (e) { showToast(e.message); }
  });

  $('set-probe-cloud').addEventListener('click', async () => {
    const p = state.activeCloudProfile;
    if (!p) { showToast('Активный профиль подключения не найден.'); return; }
    const resEl = $('set-probe-result');
    resEl.hidden = false;
    resEl.textContent = 'Отправляю тестовый запрос к провайдеру…';
    try {
      const r = await api('/ai/profiles/' + encodeURIComponent(p.id) + '/probe', {});
      const cost = r.metric && r.metric.cost != null ? ` · стоимость ${r.metric.cost} ${r.metric.currency || ''}` : '';
      resEl.textContent = `Связь подтверждена: «${r.text || 'OK'}»${cost}`;
      showToast('Тест связи с ИИ-мастером пройден.');
    } catch (e) {
      resEl.textContent = 'Ошибка связи: ' + e.message;
      showToast(e.message);
    }
  });

  $('set-create-save').addEventListener('click', async () => {
    if (!state.campaignId) { showToast('Сначала откройте кампанию.'); return; }
    try {
      const stamp = new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
      await api('/campaigns/' + state.campaignId + '/saves', { name: 'Точка ' + stamp });
      showToast('Контрольная точка сохранена.');
    } catch (e) { showToast(e.message); }
  });

  $('set-export-json').addEventListener('click', () => {
    if (!state.campaign) { showToast('Сначала откройте кампанию.'); return; }
    const url = URL.createObjectURL(new Blob([JSON.stringify(state.campaign, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a'); a.href = url; a.download = 'solo-realms-campaign.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  /* ── 11. Общие обработчики и инициализация ──────────────────────────────── */
  document.querySelectorAll('[data-nav]').forEach((b) => {
    b.addEventListener('click', () => navigate(b.dataset.nav, { tab: b.dataset.settingsJump, anchor: b.dataset.anchor }));
  });
  $('welcome-continue-btn').addEventListener('click', () => navigate('play'));
  $('mobile-burger-btn').addEventListener('click', () => setMobileMenu(true));
  $('mobile-drawer-close').addEventListener('click', () => setMobileMenu(false));
  $('mobile-scrim').addEventListener('click', () => setMobileMenu(false));
  $('desktop-theme-btn').addEventListener('click', () => applyTheme(state.theme === 'dark' ? 'light' : 'dark'));
  $('mobile-theme-row').addEventListener('click', () => applyTheme(state.theme === 'dark' ? 'light' : 'dark'));
  $('set-theme-select').addEventListener('change', (e) => applyTheme(e.target.value));
  $('set-animations').addEventListener('change', (e) => applyEffects(e.target.checked));
  if ($('set-show-rolls')) $('set-show-rolls').addEventListener('change', (e) => applyShowRolls(e.target.checked));
  $('header-sound-btn').addEventListener('click', () => { applySound(!state.sound); if (state.sound) window.soloSound.playMasterReply(); });
  $('mobile-sound-row').addEventListener('click', () => { applySound(!state.sound); if (state.sound) window.soloSound.playMasterReply(); });
  $('set-sound').addEventListener('change', (e) => applySound(e.target.checked));

  document.addEventListener('click', (e) => {
    document.querySelectorAll('.nav-dropdown[open]').forEach((d) => { if (!d.contains(e.target)) d.open = false; });
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      setMobileMenu(false);
      document.querySelectorAll('.nav-dropdown[open]').forEach((d) => { d.open = false; });
    }
  });

  let _wasKbdOpen = false;
  const updateViewport = () => {
    const vv = window.visualViewport;
    const h = Math.round(vv ? vv.height : window.innerHeight);
    document.body.style.setProperty('--play-viewport-height', h + 'px');
    const isPlay = document.body.classList.contains('play-mode');
    document.documentElement.classList.toggle('play-lock', isPlay);
    if (isPlay) {
      if (window.scrollY !== 0 || (vv && vv.offsetTop > 0)) {
        window.scrollTo(0, 0);
      }
      const kbdOpen = (window.innerWidth <= 900) && (
        (window.innerHeight - h > 110) ||
        (document.activeElement && document.activeElement.id === 'play-input' && (window.innerHeight - h > 60))
      );
      document.body.classList.toggle('kbd-open', kbdOpen);
      if (kbdOpen && !_wasKbdOpen) {
        const feed = $('play-feed');
        if (feed) requestAnimationFrame(() => { feed.scrollTop = feed.scrollHeight; });
      }
      _wasKbdOpen = kbdOpen;
    } else {
      document.body.classList.remove('kbd-open');
      _wasKbdOpen = false;
    }
  };
  window.addEventListener('resize', () => { updateViewport(); updateNavigation(state.view); });
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', updateViewport);
    window.visualViewport.addEventListener('scroll', updateViewport);
  }
  const playInputEl = $('play-input');
  if (playInputEl) {
    playInputEl.addEventListener('focus', () => setTimeout(updateViewport, 80));
    playInputEl.addEventListener('blur', () => setTimeout(updateViewport, 120));
  }

  applyTheme(state.theme);
  applyEffects(state.effects);
  applyShowRolls(state.showRolls);
  applySound(state.sound);
  renderPrepFiles();
  if (state.prep.title && $('prep-title')) $('prep-title').value = state.prep.title;
  if (state.prep.description && $('prep-description')) $('prep-description').value = state.prep.description;
  if (state.prep.progression_mode && $('prep-progression')) $('prep-progression').value = state.prep.progression_mode;
  updateViewport();
  syncSettingsScreen();
  navigate('welcome');

  /* ── r338: Вкладка «Сцена, NPC и Задачи» в мирной сцене ─────────────────── */
  let peaceRightTab = 'sheet';
  let cachedJournal = null;

  function applyPeaceRightTab(tab) {
    peaceRightTab = (tab === 'journal') ? 'journal' : 'sheet';
    const tabsWrap = $('peace-right-tabs');
    if (tabsWrap) {
      tabsWrap.querySelectorAll('.peace-tab-btn').forEach((btn) => {
        const active = btn.dataset.ptab === peaceRightTab;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-selected', active ? 'true' : 'false');
      });
    }
    const inCombat = Boolean(state.screen && state.screen.snapshot && state.screen.snapshot.combat && state.screen.snapshot.combat.active);
    if (!inCombat) {
      const sheetEl = $('scene-sheet-content');
      const journalEl = $('scene-journal-content');
      if (sheetEl) sheetEl.hidden = (peaceRightTab !== 'sheet');
      if (journalEl) journalEl.hidden = (peaceRightTab !== 'journal');
      if (peaceRightTab === 'journal') loadSceneJournal();
    }
  }

  function renderSceneJournal(data) {
    const box = $('scene-journal-content');
    if (!box) return;
    cachedJournal = data;
    const sc = (data && data.scene) || {};
    const npcs = (data && Array.isArray(data.npcs)) ? data.npcs : [];
    const quests = (data && Array.isArray(data.quests)) ? data.quests : [];
    const notes = (data && Array.isArray(data.notes)) ? data.notes : [];

    const metaBits = [sc.time, sc.turn_count ? `ход ${sc.turn_count}` : ''].filter(Boolean).join(' · ');
    const npcHtml = npcs.length
      ? npcs.map((n) => (
          `<div class="sj-npc-row">` +
            `<div class="sj-npc-main"><strong>${esc(n.name)}</strong>${n.here ? '<span class="sj-badge-here">рядом</span>' : ''}</div>` +
            (n.role || n.attitude || n.location
              ? `<div class="sj-npc-meta muted">${esc([n.role, n.attitude, !n.here ? n.location : ''].filter(Boolean).join(' · '))}</div>`
              : '') +
          `</div>`
        )).join('')
      : '<p class="muted sj-empty">Пока не встречено ни одного NPC.</p>';

    const questHtml = quests.length
      ? `<ul class="sj-quest-list">` + quests.map((q) => `<li>${esc(q.text)}</li>`).join('') + `</ul>`
      : '<p class="muted sj-empty">Активных сюжетных задач пока не зафиксировано.</p>';

    const notesHtml = notes.length
      ? `<ul class="sj-notes-list">` + notes.map((n) => (
          `<li class="sj-note-item${n.done ? ' is-done' : ''}">` +
            `<label class="sj-note-label"><input type="checkbox" class="sj-note-check" data-note-id="${esc(n.id)}"${n.done ? ' checked' : ''} /><span>${esc(n.text)}</span></label>` +
            `<button type="button" class="sj-note-del" data-note-id="${esc(n.id)}" title="Удалить заметку" aria-label="Удалить заметку">✕</button>` +
          `</li>`
        )).join('') + `</ul>`
      : '<p class="muted sj-empty">Добавьте свою задачу или заметку по ходу приключения.</p>';

    box.innerHTML =
      `<div class="sheet-head-row"><span class="menu-caption">Текущая сцена</span><span class="menu-caption tabular-nums">${esc(metaBits || 'мирная сцена')}</span></div>` +
      `<h3 class="font-book sj-loc-title">${esc(sc.location || 'Неизвестная локация')}</h3>` +
      (sc.description ? `<p class="sj-loc-desc muted">${esc(sc.description)}</p>` : '') +
      ((data && data.director && Array.isArray(data.director.npcs) && data.director.npcs.length) ? "" : `<div class="sj-section"><div class="sj-sec-head"><span class="menu-caption">Встреченные NPC (${npcs.length})</span></div>${npcHtml}</div>`) + /* const hasDirNpcs = Boolean(data && data.director && Array.isArray(data.director.npcs) && data.director.npcs.length); */
      `<div class="sj-section"><div class="sj-sec-head"><span class="menu-caption">Задачи и зацепки</span></div>${questHtml}</div>` +
      `<div class="sj-section">` +
        `<div class="sj-sec-head"><span class="menu-caption">Мои заметки (${notes.length})</span></div>` +
        `<form id="sj-note-form" class="sj-note-form">` +
          `<input id="sj-note-input" type="text" class="field-input sj-note-input" maxlength="400" placeholder="Записать задачу, имя, зацепку…" />` +
          `<button type="submit" class="btn-secondary sj-note-add">+</button>` +
        `</form>` +
        notesHtml +
      `</div>`;

    const form = $('sj-note-form');
    if (form) {
      form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        const inp = $('sj-note-input');
        const txt = inp ? inp.value.trim() : '';
        if (!txt || !state.campaignId) return;
        try {
          const updated = await api('/campaigns/' + state.campaignId + '/journal/notes', { action: 'add', text: txt });
          renderSceneJournal(updated);
        } catch (e) {
          showToast(e.message);
        }
      });
    }
    box.querySelectorAll('.sj-note-check').forEach((chk) => {
      chk.addEventListener('change', async () => {
        if (!state.campaignId) return;
        try {
          const updated = await api('/campaigns/' + state.campaignId + '/journal/notes', { action: 'toggle', note_id: chk.dataset.noteId });
          renderSceneJournal(updated);
        } catch (e) {
          showToast(e.message);
        }
      });
    });
    box.querySelectorAll('.sj-note-del').forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (!state.campaignId) return;
        try {
          const updated = await api('/campaigns/' + state.campaignId + '/journal/notes', { action: 'delete', note_id: btn.dataset.noteId });
          renderSceneJournal(updated);
        } catch (e) {
          showToast(e.message);
        }
      });
    });
    if (window.SoloDirectorUI) {
      window.soloShowToast = showToast;
      window.soloRefreshJournal = loadSceneJournal;
      window.SoloDirectorUI.enhanceJournal(box, data);
    }
  }

  async function loadSceneJournal() {
    if (!state.campaignId) return;
    try {
      const data = await api('/campaigns/' + state.campaignId + '/journal');
      renderSceneJournal(data);
    } catch (e) {
      const box = $('scene-journal-content');
      if (box && !cachedJournal) box.innerHTML = `<p class="muted">Не удалось загрузить журнал сцены.</p>`;
    }
  }

  const peaceTabsRoot = $('peace-right-tabs');
  if (peaceTabsRoot) {
    peaceTabsRoot.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.peace-tab-btn');
      if (!btn) return;
      applyPeaceRightTab(btn.dataset.ptab);
    });
  }

  /* r367-fixed-portrait-listener */
  window.addEventListener('solo:portrait-updated', (ev) => {
    const det = (ev && ev.detail) || {};
    if (state.campaign && state.campaign.state && state.campaign.state.hero) {
      if (det.url) state.campaign.state.hero.custom_portrait_url = det.url;
      if (det.gender) state.campaign.state.hero.gender = det.gender;
      renderPlaySheet(state.campaign.state.hero);
    }
  });
  window.addEventListener('solo:journal-refresh', () => {
    if (peaceRightTab === 'journal') loadSceneJournal();
  });


  /* ── r345: Стартовый уровень из PDF и редактора персонажа ───────────────── */
  const wizLevelSelectEl = $('wiz-level-select');
  if (wizLevelSelectEl) {
    wizLevelSelectEl.addEventListener('change', () => {
      const nextTarget = Math.max(1, Math.min(20, Number(wizLevelSelectEl.value || 1)));
      state.wizard.targetLevel = nextTarget;
      state.prep.starting_level = nextTarget;
      if (nextTarget === 1) {
        state.wizard.levelUpPhase = false;
        state.wizard.draft.level = 1;
        state.wizard.draft.subclass_slug = null;
      } else if (Number(state.wizard.draft.level || 1) > nextTarget) {
        state.wizard.draft.level = nextTarget;
        if (nextTarget < 3) state.wizard.draft.subclass_slug = null;
      }
      const prepSel = $('prep-start-level');
      if (prepSel) prepSel.value = String(nextTarget);
      syncWizardContract();
    });
  }
  window.addEventListener('solo:starting-level-detected', (ev) => {
    const lvl = Number(ev && ev.detail && ev.detail.level || 1);
    if (lvl >= 1 && lvl <= 20) {
      state.prep.starting_level = lvl;
      state.wizard.targetLevel = lvl;
      if (ev.detail && ev.detail.fromPdf && lvl > 1) {
        showToast(`Из PDF определён стартовый уровень кампании: ${lvl}-й уровень (соберём пошагово 1 → ${lvl}).`);
      }
    }
  });


  /* ── r348: Повышение уровня прямо в игре (In-Game Level Up) ─────────────── */
  let luState = { data: null, draft: null, answers: {}, version: 0 };

  async function refreshLevelUpPreview() {
    if (!luState.draft) return;
    try {
      const prev = await api('/prototype/wizard/level-up/preview', {
        draft: luState.draft,
        answers: luState.answers,
      });
      if (prev && prev.contract) {
        luState.data = Object.assign({}, luState.data, prev);
        if (prev.draft) luState.draft = prev.draft;
      }
      renderLevelUpBody();
    } catch (e) {
      showToast(e.message);
    }
  }

  function renderLevelUpBody() {
    const body = $('levelup-body');
    const foot = $('levelup-foot');
    if (!body || !foot) return;
    body.replaceChildren();
    foot.replaceChildren();

    const data = luState.data;
    if (!data) {
      body.innerHTML = '<p class="muted">Загрузка данных повышения…</p>';
      return;
    }

    if (!data.available) {
      const p = document.createElement('p');
      p.className = 'muted';
      p.textContent = data.reason || 'Повышение уровня сейчас недоступно.';
      body.append(p);

      const inCombat = Boolean(state.screen && state.screen.snapshot && state.screen.snapshot.combat && state.screen.snapshot.combat.active);
      if (!inCombat && Number(data.level || 1) < 20) {
        const hint = document.createElement('p');
        hint.className = 'muted';
        hint.textContent = 'Если вы с Мастером завершили сюжетную главу или важную веху, можно засчитать веху вручную:';
        body.append(hint);
        const mBtn = document.createElement('button');
        mBtn.type = 'button';
        mBtn.className = 'btn-primary';
        mBtn.textContent = `★ Засчитать веху (открыть ${Number(data.level || 1) + 1}-й уровень)`;
        mBtn.addEventListener('click', async () => {
          mBtn.disabled = true;
          try {
            await api('/campaigns/' + state.campaignId + '/milestone', {});
            showToast('Сюжетная веха засчитана!');
            await openLevelUpModal();
          } catch (e) {
            showToast(e.message);
            mBtn.disabled = false;
          }
        });
        foot.append(mBtn);
      }
      return;
    }

    const fromL = data.from_level || (Number(data.level || 1));
    const toL = data.to_level || (fromL + 1);
    const was = data.was || {};
    const will = data.will || {};
    const diffHtml =
      `<div class="lu-diff-grid tabular-nums">` +
        `<div class="lu-diff-card"><small>Уровень</small><strong>${fromL} → ${toL}</strong></div>` +
        `<div class="lu-diff-card"><small>Макс. хиты</small><strong>${was.hp_max ?? '—'} → ${will.hp_max ?? '—'}</strong></div>` +
        `<div class="lu-diff-card"><small>Бонус мастерства</small><strong>+${was.proficiency_bonus ?? 2} → +${will.proficiency_bonus ?? 2}</strong></div>` +
      `</div>`;
    const diffWrap = document.createElement('div');
    diffWrap.innerHTML = diffHtml;
    body.append(diffWrap);

    const c = data.contract || {};
    const steps = c.steps || [];
    const d = luState.draft || {};
    const byId = (id) => steps.find((st) => st.id === id);

    // 1. Subclass if unlocked on this level
    const subStep = byId('subclass');
    if (subStep && Array.isArray(subStep.options) && subStep.options.length && !d.subclass_slug) {
      const blk = document.createElement('div'); blk.className = 'wiz-choice-block';
      blk.innerHTML = `<div class="wiz-choice-head"><h3>Выберите подкласс</h3><span class="wiz-source-pill">Уровень ${toL}</span></div>`;
      const grid = document.createElement('div'); grid.className = 'wiz-options';
      for (const opt of subStep.options) {
        const picked = d.subclass_slug === opt.id;
        const btn = document.createElement('button'); btn.type = 'button';
        btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
        btn.innerHTML = `<div><span class="wiz-opt-title">${esc(opt.name)}</span></div><span class="wiz-badge">${picked ? '✓' : 'Выбрать'}</span>`;
        btn.addEventListener('click', () => { d.subclass_slug = opt.id; refreshLevelUpPreview(); });
        grid.append(btn);
      }
      blk.append(grid);
      body.append(blk);
    }

    /* lu-choice-r366 */
    const openChoices = steps.filter((st) => {
      if (!st.choice_key || st.kind === 'increase') return false;
      const key = String(st.choice_key);
      if (Number(st.level || 0) === toL || key.includes(':' + toL + ':')) return true;
      if (st.kind === 'asi') {
        const raw = luState.answers[key] && !Array.isArray(luState.answers[key]) ? luState.answers[key] : (st.increases || {});
        return Object.values(raw || {}).reduce((a, b) => a + Number(b || 0), 0) < Number(st.points || 2);
      }
      const cur = Array.isArray(luState.answers[key]) ? luState.answers[key] : (Array.isArray(st.chosen) ? st.chosen : []);
      return cur.length < Number(st.count || 1);
    });
    if (window.SoloWizardLevels && openChoices.some((s) => s.kind === 'skill' || s.kind === 'expertise')) {
      body.append(window.SoloWizardLevels.renderSkillsLegend(will.proficiency_bonus ?? 2));
    }
    for (const ch of openChoices) {
      if (window.SoloWizardLevels) {
        const blk = window.SoloWizardLevels.renderChoiceBlock(ch, {
          answers: luState.answers,
          sheet: c && c.sheet,
          draft: d,
          wizDesc,
          sourceLabel: `Уровень ${toL}`,
          onChange: () => refreshLevelUpPreview(),
        });
        body.append(blk);
      }
    }

    // 3. New spells / cantrips if cap increased
    const magic = byId('magic');
    if (magic) {
      const lim = {};
      for (const r of magic.limits || []) lim[r.name] = Number(r.value || 0);
      const pSet = new Set(d.prepared_spells || []);
      const addSpellBlk = (title, list, cap) => {
        if (!list || !list.length || !cap) return;
        const cnt = list.filter((x) => pSet.has(x.id)).length;
        if (cnt >= cap) return;
        const blk = document.createElement('div'); blk.className = 'wiz-choice-block';
        blk.innerHTML = `<div class="wiz-choice-head"><h3>${esc(title)} · ${cnt} из ${cap}</h3><span class="wiz-source-pill">Магия</span></div>`;
        const grid = document.createElement('div'); grid.className = 'wiz-options';
        for (const opt of list) {
          const picked = pSet.has(opt.id);
          const btn = document.createElement('button'); btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.disabled = Boolean(opt.disabled_reason) || (!picked && cnt >= cap);
          btn.innerHTML = `<div><span class="wiz-opt-title">${esc(opt.name)}</span></div><span class="wiz-badge">${picked ? '✓' : '+'}</span>`;
          btn.addEventListener('click', () => {
            const next = new Set(d.prepared_spells || []);
            if (next.has(opt.id)) next.delete(opt.id);
            else if (cnt < cap) next.add(opt.id);
            d.prepared_spells = Array.from(next);
            refreshLevelUpPreview();
          });
          grid.append(btn);
        }
        blk.append(grid);
        body.append(blk);
      };
      addSpellBlk('Новые заговоры', magic.cantrips || [], lim['cantrips-known'] || 0);
      addSpellBlk('Новые заклинания', magic.spells || [], lim['max-prepared'] || 0);
    }

    const applyBtn = document.createElement('button');
    applyBtn.type = 'button';
    applyBtn.className = 'btn-primary';
    applyBtn.textContent = `Применить повышение (${toL}-й уровень)`;
    applyBtn.addEventListener('click', async () => {
      applyBtn.disabled = true;
      try {
        await api('/campaigns/' + state.campaignId + '/level-up', {
          request_id: crypto.randomUUID(),
          expected_version: luState.version,
          draft: luState.draft,
          answers: luState.answers,
        });
        const dlg = $('levelup-dlg');
        if (dlg && dlg.open) dlg.close();
        showToast(`Поздравляем! Герой достиг ${toL}-го уровня!`);
        await openActiveCampaign();
      } catch (e) {
        showToast(e.message);
        applyBtn.disabled = false;
      }
    });
    foot.append(applyBtn);
  }

  async function openLevelUpModal() {
    if (!state.campaignId) return;
    const dlg = $('levelup-dlg');
    if (!dlg) return;
    luState = { data: null, draft: null, answers: {}, version: 0 };
    renderLevelUpBody();
    if (!dlg.open) dlg.showModal();
    try {
      const data = await api('/campaigns/' + state.campaignId + '/level-up');
      luState.data = data;
      luState.draft = data && data.draft ? JSON.parse(JSON.stringify(data.draft)) : null;
      luState.version = Number((data && data.version) || (state.campaign && state.campaign.version) || 0);
      luState.answers = {};
      renderLevelUpBody();
    } catch (e) {
      showToast(e.message);
    }
  }

  if ($('levelup-close-btn')) {
    $('levelup-close-btn').addEventListener('click', () => {
      const dlg = $('levelup-dlg');
      if (dlg && dlg.open) dlg.close();
    });
  }

})();
