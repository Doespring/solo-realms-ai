/* r265 — «Живой стол»: тактильный звук стола (Web Audio), контекстные быстрые
   действия, живой индикатор Мастера, эмоции d20 (Крит 20 / Провал 1), полоска
   здоровья HP и кнопка выхода из аккаунта. 100% CSP-clean, без внешних файлов. */
(() => {
  'use strict';

  /* ── 1. Тактильный синтезатор звуков стола (Web Audio API) ──────────────── */
  const SOUND_KEY = 'solo-sound';
  let audioCtx = null;

  function soundEnabled() {
    return localStorage.getItem(SOUND_KEY) !== 'off';
  }

  function ctx() {
    if (!soundEnabled()) return null;
    const Ctor = window.AudioContext || window.webkitAudioContext;
    if (!Ctor) return null;
    if (!audioCtx) audioCtx = new Ctor();
    if (audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function tone(ac, freq, startOffset, duration, gainVal, type) {
    const now = ac.currentTime + startOffset;
    const osc = ac.createOscillator();
    const gain = ac.createGain();
    osc.type = type || 'triangle';
    osc.frequency.setValueAtTime(freq, now);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.exponentialRampToValueAtTime(gainVal, now + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
    osc.connect(gain);
    gain.connect(ac.destination);
    osc.start(now);
    osc.stop(now + duration + 0.02);
  }

  function playRoll() {
    const ac = ctx();
    if (!ac) return;
    /* 4 коротких деревянно-костяных стука с затуханием */
    const hits = [
      [0.00, 340, 0.035, 0.06],
      [0.06, 470, 0.030, 0.05],
      [0.13, 390, 0.035, 0.045],
      [0.21, 520, 0.045, 0.055],
    ];
    for (const [t, f, d, g] of hits) tone(ac, f, t, d, g, 'triangle');
  }

  function playCrit() {
    const ac = ctx();
    if (!ac) return;
    playRoll();
    /* Тёплый мажорный звон на Нат 20 */
    tone(ac, 523.25, 0.28, 0.22, 0.07, 'sine');
    tone(ac, 659.25, 0.36, 0.24, 0.07, 'sine');
    tone(ac, 783.99, 0.44, 0.36, 0.08, 'sine');
  }

  function playFumble() {
    const ac = ctx();
    if (!ac) return;
    playRoll();
    /* Низкий глухой удар на Нат 1 */
    tone(ac, 155, 0.28, 0.24, 0.08, 'sawtooth');
    tone(ac, 118, 0.42, 0.32, 0.07, 'triangle');
  }

  function playMasterReply() {
    const ac = ctx();
    if (!ac) return;
    tone(ac, 440, 0.0, 0.14, 0.03, 'sine');
    tone(ac, 554.37, 0.07, 0.18, 0.025, 'sine');
  }

  window.soloSound = {
    enabled: soundEnabled,
    setEnabled(on) {
      localStorage.setItem(SOUND_KEY, on ? 'on' : 'off');
      syncSoundButton();
    },
    playRoll,
    playCrit,
    playFumble,
    playMasterReply,
  };

  let soundBtn = null;
  function syncSoundButton() {
    if (!soundBtn) return;
    const on = soundEnabled();
    soundBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    soundBtn.setAttribute('aria-label', on ? 'Выключить звук стола' : 'Включить звук стола');
    soundBtn.title = on ? 'Звук стола включён' : 'Звук стола выключен';
    soundBtn.textContent = on ? '♪' : '✕';
  }

  function mountSoundToggle() {
    const header = document.querySelector('body > main > header');
    const themeBtn = header && header.querySelector('.themetoggle');
    if (!header || !themeBtn || header.querySelector('.solo-sound-toggle')) return;
    soundBtn = document.createElement('button');
    soundBtn.type = 'button';
    soundBtn.className = 'solo-sound-toggle';
    soundBtn.addEventListener('click', () => {
      const next = !soundEnabled();
      localStorage.setItem(SOUND_KEY, next ? 'on' : 'off');
      syncSoundButton();
      if (next) playMasterReply();
    });
    syncSoundButton();
    themeBtn.insertAdjacentElement('afterend', soundBtn);
  }

  /* ── 2. Живой индикатор «Мастер плетёт сцену…» ────────────────────────── */
  let typingNode = null;
  let wasBusy = false;

  function ensureTypingNode() {
    if (typingNode) return typingNode;
    const node = document.createElement('div');
    node.className = 'solo-typing';
    node.id = 'solo-typing';
    node.setAttribute('role', 'status');
    node.setAttribute('aria-live', 'polite');
    const sparks = document.createElement('span');
    sparks.className = 'solo-typing__sparks';
    sparks.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < 3; i++) {
      const s = document.createElement('span');
      s.className = 'solo-typing__spark';
      sparks.append(s);
    }
    const label = document.createElement('span');
    label.textContent = 'Мастер плетёт сцену…';
    node.append(sparks, label);
    typingNode = node;
    return node;
  }

  function syncTypingState() {
    const status = document.getElementById('story-status');
    const chat = document.getElementById('chat');
    if (!status || !chat) return;
    const text = (status.textContent || '').trim();
    const isBusy = /отвечает|думает|выполняет|подготавливает/i.test(text);
    const node = ensureTypingNode();
    if (isBusy) {
      if (!chat.contains(node)) {
        chat.append(node);
        chat.scrollTop = chat.scrollHeight;
      }
      wasBusy = true;
    } else {
      if (node.parentNode) node.remove();
      if (wasBusy) {
        wasBusy = false;
        playMasterReply();
      }
    }
  }

  /* ── 3. Оживление d20: перекат + Крит 20 / Провал 1 ─────────────────────── */
  const seenDice = new WeakSet();

  function enhanceDice() {
    const diceNodes = document.querySelectorAll('.die');
    for (const die of diceNodes) {
      if (seenDice.has(die)) continue;
      seenDice.add(die);
      const numEl = die.querySelector('.die__num');
      const face = numEl ? Number((numEl.textContent || '').trim()) : NaN;
      const isCrit = die.classList.contains('o-crit') || face === 20;
      const isFumble = face === 1 && die.classList.contains('o-miss');
      if (isFumble) die.classList.add('o-fumble');
      die.classList.add('solo-die-fresh');

      /* Добавляем бейдж крита/провала рядом, если его ещё нет */
      const parent = die.parentElement;
      if (parent && !parent.querySelector('.solo-roll-tag')) {
        if (isCrit) {
          const tag = document.createElement('span');
          tag.className = 'solo-roll-tag solo-roll-tag--crit';
          tag.textContent = '✦ КРИТ 20';
          parent.append(tag);
        } else if (isFumble) {
          const tag = document.createElement('span');
          tag.className = 'solo-roll-tag solo-roll-tag--fumble';
          tag.textContent = '✕ ПРОВАЛ 1';
          parent.append(tag);
        }
      }

      /* Звук только на свежие броски, появившиеся после старта страницы */
      if (performance.now() > 2500) {
        if (isCrit) playCrit();
        else if (isFumble) playFumble();
        else playRoll();
      }
    }
  }

  /* ── 4. Полоска здоровья (HP) в листе героя ─────────────────────────────── */
  function updateHpBar(snapshot) {
    const hero = snapshot && snapshot.hero;
    if (!hero || !Number.isFinite(Number(hero.max_hp)) || Number(hero.max_hp) <= 0) return;
    const hp = Math.max(0, Number(hero.hp || 0));
    const maxHp = Math.max(1, Number(hero.max_hp));
    const pct = Math.max(0, Math.min(100, Math.round((hp / maxHp) * 100)));
    const tier = pct <= 25 ? 'low' : pct <= 55 ? 'warn' : 'ok';

    const cells = document.querySelectorAll('#character-content .sheet-vitals__cell');
    const hpCell = cells[0];
    if (!hpCell) return;
    let bar = hpCell.querySelector('progress.solo-hp-bar');
    if (!bar) {
      bar = document.createElement('progress');
      bar.className = 'solo-hp-bar';
      bar.max = 100;
      hpCell.append(bar);
    }
    bar.value = pct;
    bar.dataset.tier = tier;
    bar.setAttribute('aria-label', 'Здоровье: ' + hp + ' из ' + maxHp);
  }

  /* ── 5. Контекстные быстрые действия (Action Chips) над полем ввода ────── */
  let quickbar = null;
  let lastSnapshot = null;

  function buildQuickChips(snapshot) {
    const chips = [];
    const inCombat = Boolean(snapshot && snapshot.combat && snapshot.combat.active);
    if (inCombat) {
      chips.push({ label: 'Атаковать', text: 'Атакую ближайшего врага.', cls: 'solo-quickchip--combat' });
      chips.push({ label: 'Укрыться', text: 'Ищу укрытие и оцениваю поле боя.', cls: 'solo-quickchip--combat' });
      chips.push({ label: 'Оценить врага', text: 'Внимательно изучаю противника — есть ли слабые места?', cls: '' });
      return chips;
    }

    /* Подхватываем живых NPC в текущей сцене, если сервер их прислал */
    const npcs = (snapshot && Array.isArray(snapshot.scene_npcs) && snapshot.scene_npcs)
      || (snapshot && Array.isArray(snapshot.npcs) && snapshot.npcs)
      || [];
    for (const npc of npcs.slice(0, 2)) {
      const name = typeof npc === 'string' ? npc : (npc && npc.name);
      if (name) {
        chips.push({
          label: 'Поговорить: ' + name,
          text: 'Подхожу к ' + name + ' и спрашиваю, что здесь происходит.',
          cls: 'solo-quickchip--npc',
        });
      }
    }

    chips.push({ label: 'Осмотреться', text: 'Внимательно осматриваюсь вокруг.', cls: '' });
    chips.push({ label: 'Прислушаться', text: 'Замираю и прислушиваюсь к звукам поблизости.', cls: '' });
    chips.push({ label: 'Проверить следы', text: 'Ищу следы и необычные детали в этом месте.', cls: '' });
    chips.push({ label: 'Передохнуть', text: 'Делаю короткую передышку и проверяю снаряжение.', cls: '' });
    return chips;
  }

  function renderQuickbar(snapshot) {
    const form = document.getElementById('action-form');
    if (!form) return;
    if (!quickbar) {
      quickbar = document.createElement('div');
      quickbar.className = 'solo-quickbar';
      quickbar.id = 'solo-quickbar';
      quickbar.setAttribute('aria-label', 'Быстрые действия');
      form.insertAdjacentElement('beforebegin', quickbar);
    }
    const items = buildQuickChips(snapshot);
    quickbar.replaceChildren();
    for (const item of items) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'solo-quickchip' + (item.cls ? ' ' + item.cls : '');
      btn.textContent = item.label;
      btn.addEventListener('click', () => {
        const input = document.getElementById('player-input');
        const send = document.getElementById('send');
        if (!input) return;
        const alreadySame = input.value.trim() === item.text.trim();
        input.value = item.text;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
        if (alreadySame && send && !send.disabled) {
          form.requestSubmit ? form.requestSubmit() : send.click();
        }
      });
      quickbar.append(btn);
    }
  }

  /* ── 6. Кнопка «Выйти из аккаунта» в меню при активном --web-auth ───────── */
  let authState = null;

  function mountDrawerSoundButton() {
    const drawer = document.getElementById('nav-drawer');
    if (!drawer || drawer.querySelector('.nav-sound-btn')) return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'nav-sound-btn';
    const sync = () => {
      const on = soundEnabled();
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      btn.textContent = on ? '♪ Звук стола: включён' : '✕ Звук стола: выключен';
    };
    btn.addEventListener('click', () => {
      const next = !soundEnabled();
      localStorage.setItem(SOUND_KEY, next ? 'on' : 'off');
      syncSoundButton();
      sync();
      if (next) playMasterReply();
    });
    sync();
    drawer.append(btn);
  }

  function mountLogoutButton() {
    mountDrawerSoundButton();
    if (!authState || !authState.enabled || !authState.authenticated) return;
    const drawer = document.getElementById('nav-drawer');
    if (!drawer || drawer.querySelector('.nav-logout-form')) return;
    const form = document.createElement('form');
    form.method = 'post';
    form.action = '/auth/logout';
    form.className = 'nav-logout-form';
    const btn = document.createElement('button');
    btn.type = 'submit';
    btn.className = 'nav-logout-btn';
    const who = authState.user && authState.user.username ? ' (' + authState.user.username + ')' : '';
    btn.textContent = 'Выйти из аккаунта' + who;
    form.append(btn);
    drawer.append(form);
  }

  async function checkAuth() {
    try {
      const res = await fetch('/api/auth/status', { credentials: 'same-origin' });
      if (!res.ok) return;
      authState = await res.json();
      mountLogoutButton();
    } catch (e) {
      /* Авторизация не активна или сеть недоступна — просто не показываем кнопку */
    }
  }

  /* ── 7. Инициализация и наблюдатели ─────────────────────────────────────── */
  document.addEventListener('solo:packet', (event) => {
    const snap = event && event.detail && event.detail.snapshot;
    if (!snap) return;
    lastSnapshot = snap;
    renderQuickbar(snap);
    updateHpBar(snap);
  });

  function boot() {
    mountSoundToggle();
    renderQuickbar(lastSnapshot);
    syncTypingState();
    enhanceDice();
    checkAuth();

    const status = document.getElementById('story-status');
    if (status) {
      new MutationObserver(syncTypingState).observe(status, { childList: true, characterData: true, subtree: true });
    }

    const chat = document.getElementById('chat');
    if (chat) {
      new MutationObserver(() => {
        enhanceDice();
        syncTypingState();
      }).observe(chat, { childList: true, subtree: true });
    }

    const aside = document.querySelector('body > aside.sidebar');
    if (aside) {
      new MutationObserver(mountLogoutButton).observe(aside, { childList: true, subtree: true });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
