(() => {
  'use strict';
  const rand = (sides) => Math.floor(Math.random() * sides) + 1;
  const host = document.getElementById('demo-stage-host');
  let activeCtrl = null;

  function showRoll(spec) {
    if (activeCtrl && typeof activeCtrl.destroy === 'function') activeCtrl.destroy();
    host.replaceChildren();
    const { card } = window.soloD20.buildCardNode(spec, { showDetailsButton: true });
    host.append(card);
    activeCtrl = window.soloD20.mount(card, spec, true);
  }

  function runPreset(id) {
    if (/^d(4|6|8|10|12|20|100)$/.test(id)) {
      const sides = Number(id.slice(1));
      const v = rand(sides);
      return showRoll({
        label: `Одиночный бросок d${sides}`,
        sides,
        dice: [v],
        total: v,
        success: sides === 20 ? (v >= 12) : null,
        crit: sides === 20 && v === 20,
        fumble: sides === 20 && v === 1,
      });
    }
    if (id === 'adv' || id === 'dis') {
      const a = rand(20), b = rand(20);
      const keepA = id === 'adv' ? a >= b : a <= b;
      const kept = keepA ? a : b;
      const mod = 5;
      return showRoll({
        label: id === 'adv' ? 'Проверка с преимуществом' : 'Проверка с помехой',
        sides: 20,
        dice: [a, b],
        dice_list: [
          { sides: 20, value: a, dropped: !keepA },
          { sides: 20, value: b, dropped: keepA },
        ],
        formula_label: id === 'adv' ? '2d20 (преимущество)' : '2d20 (помеха)',
        modifier: mod,
        total: kept + mod,
        dc: 15,
        success: kept + mod >= 15,
        crit: kept === 20,
        fumble: kept === 1,
      });
    }
    if (id === 'potion') {
      const a = rand(4), b = rand(4);
      const tot = a + b + 2;
      return showRoll({
        label: 'Зелье лечения',
        sides: 4,
        dice: [a, b],
        dice_list: [{ sides: 4, value: a }, { sides: 4, value: b }],
        formula_label: '2d4 + 2',
        modifier: 2,
        total: tot,
        success: true,
        outcome_title: `+${tot} HP`,
        detail: 'Два тетраэдра d4 одновременно',
      });
    }
    if (id === 'greatsword') {
      const a = rand(6), b = rand(6);
      const tot = a + b + 4;
      return showRoll({
        label: 'Урон: Двуручный меч',
        sides: 6,
        dice: [a, b],
        dice_list: [{ sides: 6, value: a }, { sides: 6, value: b }],
        formula_label: '2d6 + 4',
        modifier: 4,
        total: tot,
        success: true,
        outcome_title: `${tot} урона`,
        detail: 'Рубящий урон двуручным мечом',
      });
    }
    if (id === 'combo') {
      const atk = rand(20), dmg = rand(8);
      return showRoll({
        label: 'Атака (d20) + Урон (d8)',
        dice_list: [{ sides: 20, value: atk }, { sides: 8, value: dmg }],
        formula_label: 'd20 + d8',
        modifier: 0,
        total: atk + dmg,
        success: atk >= 12,
        outcome_title: atk >= 12 ? `Попадание (${atk}) · Урон ${dmg}` : `Промах (${atk})`,
        detail: 'Одновременный бросок разных полиэдров',
      });
    }
    if (id === 'stats') {
      const vals = [rand(6), rand(6), rand(6), rand(6)];
      const minIdx = vals.indexOf(Math.min(...vals));
      const sum = vals.reduce((s, v, i) => s + (i === minIdx ? 0 : v), 0);
      return showRoll({
        label: 'Генерация характеристики (4d6 drop lowest)',
        sides: 6,
        dice: vals,
        dice_list: vals.map((v, i) => ({ sides: 6, value: v, dropped: i === minIdx })),
        formula_label: '4d6 (минимальный отброшен)',
        modifier: 0,
        total: sum,
        outcome_title: `Итог: ${sum}`,
        detail: '4 куба d6 одновременно, наименьший приглушён',
      });
    }
    if (id === 'all6') {
      const list = [4, 6, 8, 10, 12, 20].map((s) => ({ sides: s, value: rand(s) }));
      const sum = list.reduce((acc, d) => acc + d.value, 0);
      return showRoll({
        label: 'Полный набор полиэдров D&D',
        dice_list: list,
        formula_label: 'd4 + d6 + d8 + d10 + d12 + d20',
        modifier: 0,
        total: sum,
        outcome_title: `Сумма: ${sum}`,
        detail: 'Все 6 полиэдров летят и вращаются одновременно',
      });
    }
  }

  document.querySelectorAll('[data-preset]').forEach((btn) => {
    btn.addEventListener('click', () => runPreset(btn.dataset.preset));
  });

  const themeBtn = document.getElementById('demo-theme-btn');
  themeBtn.addEventListener('click', () => {
    const html = document.documentElement;
    const next = html.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    html.setAttribute('data-theme', next);
    themeBtn.textContent = next === 'light' ? 'Тёмная тема' : 'Светлая тема';
  });

  runPreset('all6');
})();
