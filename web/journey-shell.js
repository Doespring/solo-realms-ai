/* r269 — Контекстная полоса пути (journey-bar) из макета solo_realms_ai.html.
   Показывает этапы «1 Мир и сюжет → 2 Ваш герой → 3 Первый ход» при создании
   и быстрые инструменты «Сцена / Герой и журнал / Лист» во время игры. */
(() => {
  'use strict';

  function createJourneyBar() {
    const main = document.querySelector('body > main');
    const header = main && main.querySelector('header');
    if (!main || !header || document.getElementById('journey-bar')) return null;

    const bar = document.createElement('div');
    bar.id = 'journey-bar';
    bar.className = 'journey-bar';
    bar.hidden = true;
    bar.innerHTML =
      `<div class="journey-inner">` +
        `<div><p id="journey-eyebrow" class="journey-eyebrow">Новое приключение</p><p id="journey-title" class="journey-title">Подготовьте мир вашей истории</p></div>` +
        `<nav id="journey-setup-nav" class="journey-steps" aria-label="Этапы нового приключения">` +
          `<span class="journey-step" data-jstep="creation"><span class="journey-step__num">1</span><span>Мир и сюжет</span></span>` +
          `<span class="journey-connector" aria-hidden="true"></span>` +
          `<span class="journey-step" data-jstep="wizard"><span class="journey-step__num">2</span><span>Ваш герой</span></span>` +
          `<span class="journey-connector" aria-hidden="true"></span>` +
          `<span class="journey-step" data-jstep="play"><span class="journey-step__num">3</span><span>Первый ход</span></span>` +
        `</nav>` +
        `<nav id="journey-play-nav" class="play-tools" aria-label="Инструменты приключения" hidden>` +
          `<button type="button" id="jbar-scene-btn" aria-current="page">Сцена</button>` +
          `<button type="button" id="jbar-hero-btn">Герой и журнал</button>` +
          `<button type="button" id="jbar-sheet-btn">Лист героя</button>` +
        `</nav>` +
      `</div>`;

    header.insertAdjacentElement('afterend', bar);

    bar.querySelector('#jbar-hero-btn').addEventListener('click', () => {
      if (window.soloHeroDialog) window.soloHeroDialog.open();
    });
    bar.querySelector('#jbar-sheet-btn').addEventListener('click', () => {
      const toggle = document.getElementById('sheet-toggle');
      if (toggle) toggle.click();
      else if (typeof window.view === 'function') window.view('character');
    });
    bar.querySelector('#jbar-scene-btn').addEventListener('click', () => {
      if (typeof window.view === 'function') window.view('play');
    });

    return bar;
  }

  function syncJourneyBar() {
    const bar = document.getElementById('journey-bar') || createJourneyBar();
    if (!bar) return;
    const active = document.querySelector('section.view.active');
    const id = active ? active.id : '';
    const isSetup = id === 'creation' || id === 'wizard';
    const isPlay = id === 'play' && document.body.classList.contains('tabletop');

    bar.hidden = !(isSetup || isPlay);
    if (bar.hidden) return;

    const setupNav = bar.querySelector('#journey-setup-nav');
    const playNav = bar.querySelector('#journey-play-nav');
    const eyebrow = bar.querySelector('#journey-eyebrow');
    const title = bar.querySelector('#journey-title');

    setupNav.hidden = !isSetup;
    playNav.hidden = !isPlay;

    if (isPlay) {
      eyebrow.textContent = 'Текущее приключение';
      const cname = (document.getElementById('campaign-label') || {}).textContent || 'История';
      const place = (document.getElementById('place-label') || {}).textContent || '';
      title.textContent = place && place !== cname ? `${cname} · ${place}` : cname;
    } else {
      eyebrow.textContent = 'Новое приключение';
      title.textContent = id === 'wizard' ? 'Кто станет героем этой истории?' : 'Подготовьте мир вашей истории';
      bar.querySelectorAll('[data-jstep]').forEach((el) => {
        if (el.dataset.jstep === id) el.setAttribute('aria-current', 'step');
        else el.removeAttribute('aria-current');
      });
    }
  }

  function boot() {
    createJourneyBar();
    syncJourneyBar();
    const main = document.querySelector('body > main');
    if (main) {
      new MutationObserver(syncJourneyBar).observe(main, { attributes: true, subtree: true, attributeFilter: ['class'] });
    }
    new MutationObserver(syncJourneyBar).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
