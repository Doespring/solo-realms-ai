/* Solo Realms AI — BG3-style Multi-Level Wizard, Skills (+1/+3/+5), Expertise & ASI (r366).
   100% CSP-clean, zero inline styles, uses official app.css theme tokens.
*/
(function () {
  'use strict';

  const AB_LIST = [
    ['strength', 'СИЛ', 'Сила'],
    ['dexterity', 'ЛОВ', 'Ловкость'],
    ['constitution', 'ТЕЛ', 'Телосложение'],
    ['intelligence', 'ИНТ', 'Интеллект'],
    ['wisdom', 'МУД', 'Мудрость'],
    ['charisma', 'ХАР', 'Харизма'],
  ];

  const SKILL_META = {
    athletics:       { ru: 'Атлетика',            ab: 'strength',     abShort: 'СИЛ' },
    acrobatics:      { ru: 'Акробатика',          ab: 'dexterity',    abShort: 'ЛОВ' },
    sleight_of_hand: { ru: 'Ловкость рук',        ab: 'dexterity',    abShort: 'ЛОВ' },
    stealth:         { ru: 'Скрытность',          ab: 'dexterity',    abShort: 'ЛОВ' },
    arcana:          { ru: 'Магия',               ab: 'intelligence', abShort: 'ИНТ' },
    history:         { ru: 'История',             ab: 'intelligence', abShort: 'ИНТ' },
    investigation:   { ru: 'Анализ',              ab: 'intelligence', abShort: 'ИНТ' },
    nature:          { ru: 'Природа',             ab: 'intelligence', abShort: 'ИНТ' },
    religion:        { ru: 'Религия',             ab: 'intelligence', abShort: 'ИНТ' },
    animal_handling: { ru: 'Уход за животными',   ab: 'wisdom',       abShort: 'МУД' },
    insight:         { ru: 'Проницательность',    ab: 'wisdom',       abShort: 'МУД' },
    medicine:        { ru: 'Медицина',            ab: 'wisdom',       abShort: 'МУД' },
    perception:      { ru: 'Внимательность',      ab: 'wisdom',       abShort: 'МУД' },
    survival:        { ru: 'Выживание',           ab: 'wisdom',       abShort: 'МУД' },
    deception:       { ru: 'Обман',               ab: 'charisma',     abShort: 'ХАР' },
    intimidation:    { ru: 'Запугивание',         ab: 'charisma',     abShort: 'ХАР' },
    performance:     { ru: 'Выступление',         ab: 'charisma',     abShort: 'ХАР' },
    persuasion:      { ru: 'Убеждение',           ab: 'charisma',     abShort: 'ХАР' },
  };

  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function normSkill(id) {
    return String(id || '').trim().toLowerCase().replace(/-/g, '_');
  }

  function fmtMod(n) {
    const v = Number(n || 0);
    return (v >= 0 ? '+' : '−') + Math.abs(v);
  }

  function extractAbilityScores(sheet, draft) {
    const out = { strength: 10, dexterity: 10, constitution: 10, intelligence: 10, wisdom: 10, charisma: 10 };
    if (draft && draft.ability_scores) {
      for (const [k] of AB_LIST) {
        if (draft.ability_scores[k] != null) out[k] = Number(draft.ability_scores[k]);
      }
    }
    if (sheet) {
      if (Array.isArray(sheet.ability_scores)) {
        for (const row of sheet.ability_scores) {
          if (row && row.id && row.score != null) out[row.id] = Number(row.score);
        }
      } else if (sheet.abilities) {
        for (const [k, v] of Object.entries(sheet.abilities)) {
          if (v != null) out[k] = Number(v);
        }
      }
    }
    return out;
  }

  function computeSkillMap(sheet, draft) {
    const scores = extractAbilityScores(sheet, draft);
    const pb = Number((sheet && sheet.proficiency_bonus) || (Number(draft && draft.level || 1) >= 5 ? 3 : 2));
    const profSet = new Set(((sheet && (sheet.skill_proficiencies || sheet.skills)) || []).map(normSkill));
    const expSet = new Set(((sheet && sheet.skill_expertise) || []).map(normSkill));

    const map = {};
    for (const [id, meta] of Object.entries(SKILL_META)) {
      const score = Number(scores[meta.ab] ?? 10);
      const abMod = Math.floor((score - 10) / 2);
      const isExp = expSet.has(id);
      const isProf = isExp || profSet.has(id);
      const tier = isExp ? 2 : (isProf ? 1 : 0);
      const cur = abMod + tier * pb;
      const profTotal = abMod + pb;
      const expTotal = abMod + 2 * pb;
      const formula = tier === 2
        ? `${meta.abShort} ${fmtMod(abMod)} + 2×${pb} БМ (экспертность) = ${fmtMod(cur)}`
        : tier === 1
          ? `${meta.abShort} ${fmtMod(abMod)} + ${pb} БМ (владение) = ${fmtMod(cur)}`
          : `${meta.abShort} ${fmtMod(abMod)} (без владения)`;
      map[id] = {
        id, ru: meta.ru, ab: meta.ab, abShort: meta.abShort,
        abMod, pb, tier, isProf, isExp,
        baseTotal: abMod, profTotal, expTotal, current: cur, formula,
      };
    }
    return { map, pb, scores, profSet, expSet };
  }

  function renderSkillsLegend(pb) {
    const p = Number(pb || 2);
    const exBase = 1;
    const exProf = exBase + p;
    const exExp = exBase + p * 2;
    const el = document.createElement('div');
    el.className = 'wiz-skill-legend tabular-nums';
    el.innerHTML =
      `<span class="wleg-item"><span class="wleg-mark is-base">○</span> Обычный = мод. (напр. +${exBase})</span>` +
      `<span class="wleg-item"><span class="wleg-mark is-prof">●</span> Владение = мод +${p} БМ (+${exBase} → +${exProf})</span>` +
      `<span class="wleg-item"><span class="wleg-mark is-exp">◆◆</span> Экспертность = мод +${p * 2} (2×БМ, +${exProf} → +${exExp})</span>`;
    return el;
  }

  function renderSheetSkills(el, sheet, draft) {
    if (!el) return;
    const { map, pb } = computeSkillMap(sheet, draft);
    const all = Object.values(map);
    const trained = all.filter((s) => s.tier > 0).sort((a, b) => (b.tier - a.tier) || (b.current - a.current) || a.ru.localeCompare(b.ru, 'ru'));

    const chips = trained.length
      ? `<div class="wiz-sheet-skill-chips tabular-nums">` +
        trained.map((s) => {
          const cls = s.tier === 2 ? 'is-exp' : 'is-prof';
          const mark = s.tier === 2 ? '◆◆' : '●';
          return `<span class="wiz-sk-chip ${cls}" title="${esc(s.formula)}"><span class="wiz-sk-mark">${mark}</span><span>${esc(s.ru)}</span><strong>${fmtMod(s.current)}</strong></span>`;
        }).join('') +
        `</div>`
      : '<span class="muted">Пока не выбраны</span>';

    const tableRows = all.sort((a, b) => a.ru.localeCompare(b.ru, 'ru')).map((s) => {
      const cls = s.tier === 2 ? 'is-exp' : (s.tier === 1 ? 'is-prof' : 'is-base');
      const mark = s.tier === 2 ? '◆◆' : (s.tier === 1 ? '●' : '○');
      return (
        `<div class="wiz-sk-row ${cls}" title="${esc(s.formula)}">` +
          `<span class="wiz-sk-mark">${mark}</span>` +
          `<span class="wiz-sk-name">${esc(s.ru)}</span>` +
          `<span class="wiz-sk-ab muted">${esc(s.abShort)}</span>` +
          `<strong class="wiz-sk-val tabular-nums">${fmtMod(s.current)}</strong>` +
        `</div>`
      );
    }).join('');

    el.innerHTML =
      chips +
      `<details class="wiz-all-skills-det">` +
        `<summary>Все 18 навыков (БМ +${pb})</summary>` +
        `<div class="wiz-sk-table">${tableRows}</div>` +
      `</details>`;
  }

  function renderAsiBlock(st, ctx) {
    const { answers, sheet, draft, onChange, setInfo, sourceLabel } = ctx;
    const key = st.choice_key;
    const rawCur = answers[key] && !Array.isArray(answers[key]) ? answers[key] : (st.increases || {});
    const curInc = {};
    for (const [k, v] of Object.entries(rawCur || {})) {
      if (Number(v) > 0) curInc[k] = Number(v);
    }
    const spent = Object.values(curInc).reduce((a, b) => a + b, 0);
    const budget = Number(st.points || 2);
    const allowed = new Set((st.options || []).map((o) => o.id));
    const scores = extractAbilityScores(sheet, draft);

    const block = document.createElement('div');
    block.className = 'wiz-choice-block wiz-asi-block';
    const head = document.createElement('div');
    head.className = 'wiz-choice-head';
    head.innerHTML =
      `<h3>★ ${esc(st.title || 'Повышение характеристик (ASI)')} · распределено ${spent} из ${budget}</h3>` +
      `<span class="wiz-source-pill">${esc(sourceLabel || ('Уровень ' + (st.level || '')))}</span>`;
    block.append(head);

    const hint = document.createElement('p');
    hint.className = 'muted wiz-asi-hint';
    hint.textContent = 'Распределите +2 очка: выберите +2 к одной характеристике либо +1 к двум разным (максимум 20).';
    block.append(hint);

    const list = document.createElement('div');
    list.className = 'wiz-asi-grid tabular-nums';

    for (const [abKey, shortLbl, ruName] of AB_LIST) {
      if (allowed.size && !allowed.has(abKey)) continue;
      const curBonus = Number(curInc[abKey] || 0);
      const serverBonus = Number((st.increases && st.increases[abKey]) || 0);
      const curScore = Number(scores[abKey] ?? 10);
      const baseBeforeThis = curScore - serverBonus;
      const total = Math.min(20, baseBeforeThis + curBonus);
      const mod = Math.floor((total - 10) / 2);

      const canPlus1 = curBonus === 1 || (spent - curBonus + 1 <= budget && baseBeforeThis + 1 <= 20);
      const canPlus2 = curBonus === 2 || (spent - curBonus + 2 <= budget && baseBeforeThis + 2 <= 20);

      const row = document.createElement('div');
      row.className = 'wiz-asi-row' + (curBonus > 0 ? ' is-boosted' : '');
      row.innerHTML =
        `<div class="wiz-asi-name"><strong>${esc(ruName)}</strong><span class="muted">${esc(shortLbl)} · база ${baseBeforeThis}${curBonus ? ' +' + curBonus : ''}</span></div>` +
        `<div class="wiz-asi-btns">` +
          `<button type="button" class="bg3-bonus-btn ${curBonus === 1 ? 'is-on' : ''}" data-asi="${abKey}:1" ${canPlus1 ? '' : 'disabled'}>+1</button>` +
          `<button type="button" class="bg3-bonus-btn ${curBonus === 2 ? 'is-on' : ''}" data-asi="${abKey}:2" ${canPlus2 ? '' : 'disabled'}>+2</button>` +
        `</div>` +
        `<div class="wiz-asi-tot"><strong>${total}</strong><small>${fmtMod(mod)}</small></div>`;
      list.append(row);
    }

    list.querySelectorAll('[data-asi]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const [k, valStr] = btn.dataset.asi.split(':');
        const val = Number(valStr);
        const next = { ...curInc };
        if (next[k] === val) {
          delete next[k];
        } else {
          if (val === 2) {
            for (const x of Object.keys(next)) delete next[x];
            next[k] = 2;
          } else {
            // Setting +1: clear any +2 elsewhere, keep at most one other +1
            for (const x of Object.keys(next)) {
              if (next[x] >= 2) delete next[x];
            }
            const others = Object.keys(next).filter((x) => x !== k);
            while (others.length >= budget) {
              delete next[others.shift()];
            }
            next[k] = 1;
          }
        }
        answers[key] = next;
        if (setInfo) setInfo('Увеличение характеристик', `Выбрано: ${Object.entries(next).map(([ak, av]) => `${ak} +${av}`).join(', ') || 'ничего'}.`);
        onChange();
      });
    });

    block.append(list);
    return block;
  }

  function renderChoiceBlock(st, ctx) {
    if (st.kind === 'asi') return renderAsiBlock(st, ctx);

    const { answers, sheet, draft, onChange, setInfo, wizDesc, sourceLabel } = ctx;
    const key = st.choice_key;
    const need = Number(st.count || 1);
    const curPicked = Array.isArray(answers[key]) ? answers[key].map(String) : (Array.isArray(st.chosen) ? st.chosen.map(String) : []);
    const pickedSet = new Set(curPicked);
    const { map: skillMap, pb } = computeSkillMap(sheet, draft);
    const isSkill = st.kind === 'skill';
    const isExp = st.kind === 'expertise';

    const block = document.createElement('div');
    block.className = 'wiz-choice-block' + (isExp ? ' is-expertise-block' : '');

    const headRow = document.createElement('div');
    headRow.className = 'wiz-choice-head';
    const titlePrefix = isExp ? '◆◆ ' : (isSkill ? '● ' : '');
    const titleText = isExp ? 'Экспертность (2×БМ)' : (st.title || 'Выбор');
    headRow.innerHTML =
      `<h3>${titlePrefix}${esc(titleText)} · выбрано ${pickedSet.size} из ${need}</h3>` +
      `<span class="wiz-source-pill ${isExp ? 'is-exp-pill' : ''}">${esc(sourceLabel || '')}</span>`;
    block.append(headRow);

    if (isExp) {
      const exHint = document.createElement('p');
      exHint.className = 'muted wiz-asi-hint';
      exHint.textContent = `Удваивает бонус мастерства (+${pb} → +${pb * 2}) для навыка, которым герой уже владеет.`;
      block.append(exHint);
    }

    const opts = st.options || [];
    if (!opts.length && isExp) {
      const emp = document.createElement('p');
      emp.className = 'muted';
      emp.textContent = 'Сначала выберите базовые навыки владения выше — тогда они станут доступны для экспертности.';
      block.append(emp);
      return block;
    }

    const grid = document.createElement('div');
    grid.className = 'wiz-options';
    for (const opt of opts) {
      const oid = String(opt.id);
      const picked = pickedSet.has(oid);
      const desc = wizDesc ? wizDesc(opt) : (opt.detail || '');
      const sk = (isSkill || isExp) ? skillMap[normSkill(oid)] : null;
      const alreadyOwnedElsewhere = Boolean(isSkill && !picked && ((sk && sk.isProf) || opt.disabled_reason));
      const ownedReason = opt.disabled_reason ? String(opt.disabled_reason) : 'Уже получено из другого источника';
      const disabled = Boolean(opt.disabled_reason) || alreadyOwnedElsewhere || (!picked && pickedSet.size >= need);

      let rightBadge = picked ? '✓' : (opt.disabled_reason && !isSkill ? '🔒' : '+');
      let subMeta = desc;
      if (sk) {
        if (isExp) {
          rightBadge = picked
            ? `◆◆ ${fmtMod(sk.expTotal)}`
            : `${fmtMod(sk.profTotal)} → ${fmtMod(sk.expTotal)}`;
          subMeta = `${sk.abShort} (${fmtMod(sk.abMod)}) · владение ${fmtMod(sk.profTotal)} → экспертность ${fmtMod(sk.expTotal)}`;
        } else if (isSkill) {
          if (picked) {
            rightBadge = sk.isExp ? `◆◆ ${fmtMod(sk.expTotal)}` : `● ${fmtMod(sk.profTotal)}`;
          } else if (alreadyOwnedElsewhere) {
            rightBadge = `● ${fmtMod(sk.profTotal)}`;
          } else {
            rightBadge = `${fmtMod(sk.baseTotal)} → ${fmtMod(sk.profTotal)}`;
          }
          subMeta = `${sk.abShort} (${fmtMod(sk.abMod)}) · ${alreadyOwnedElsewhere ? (ownedReason.charAt(0).toLowerCase() + ownedReason.slice(1)) : ('без владения ' + fmtMod(sk.baseTotal) + ', с владением ' + fmtMod(sk.profTotal))}`;
        }
      }

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'wiz-option' + (picked ? ' is-selected' : '') + (alreadyOwnedElsewhere ? ' is-owned-elsewhere' : '') + (isExp && picked ? ' is-expertise-picked' : '');
      btn.disabled = disabled;
      btn.title = sk ? sk.formula : (desc || opt.name);
      const enSub = (!sk && opt.name_en) ? `<span class="wiz-opt-en">${esc(opt.name_en)}</span>` : '';
      const reqLine = (!sk && !picked && opt.disabled_reason) ? `<span class="wiz-opt-meta">${esc(opt.disabled_reason)}</span>` : '';
      const rawDescClean = (!sk && subMeta) ? String(subMeta).replace(/\s+/g, ' ').trim() : '';
      const descHtml = sk
        ? (subMeta ? `<span class="wiz-opt-desc">${esc(subMeta)}</span>` : '')
        : (reqLine + (rawDescClean ? `<span class="wiz-opt-snippet">${esc(rawDescClean.slice(0, 150) + (rawDescClean.length > 150 ? '…' : ''))}</span>` : ''));
      const hasLongDesc = Boolean(!sk && (opt.description || (desc && desc.length > 20)));
      btn.innerHTML =
        `<div class="wiz-opt-body"><span class="wiz-opt-title">${esc(opt.name)}</span>${enSub}${descHtml}` +
        `</div><div class="wiz-opt-right">${hasLongDesc ? '<span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span>' : ''}<span class="wiz-badge tabular-nums">${esc(rightBadge)}</span></div>`;

      if (setInfo) {
        const titleFull = (!sk && opt.name_en) ? `${opt.name} (${opt.name_en})` : opt.name;
        const infoText = sk
          ? `${sk.ru} (${sk.abShort}): ${sk.formula}. ${desc || ''}`.trim()
          : (desc || 'Особенность героя.');
        btn.addEventListener('mouseenter', () => setInfo(titleFull, infoText));
        btn.addEventListener('focus', () => setInfo(titleFull, infoText));
      }
      if (hasLongDesc) attachInfoBtn(btn, opt, titleFull, opt.disabled_reason || '', opt.description || desc, setInfo);
      btn.addEventListener('click', () => {
        const next = new Set(curPicked);
        if (next.has(oid)) next.delete(oid);
        else if (next.size < need) next.add(oid);
        answers[key] = Array.from(next);
        onChange();
      });
      grid.append(btn);
    }
    block.append(grid);
    return block;
  }

  function attachInfoBtn(btn, opt, titleFull, metaLine, fullText, setInfo) {
    const infoBtn = btn.querySelector('.wiz-info-btn');
    if (!infoBtn) return;
    infoBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      if (setInfo) setInfo(titleFull, fullText);
      if (window.openWizDetailDialog) {
        window.openWizDetailDialog(opt.name, opt.name_en || '', metaLine || '', opt.description || fullText);
      }
    });
  }

  function parseSpellCircle(opt) {
    if (opt && opt.spell_meta && opt.spell_meta.level !== undefined && opt.spell_meta.level !== null) {
      return Number(opt.spell_meta.level);
    }
    const det = String((opt && opt.detail) || '');
    const m = det.match(/(\d+)/);
    return m ? Number(m[1]) : 1;
  }

  function renderSpellsByCircle(magic, d, curLevel, ctx) {
    const { onChange, setInfo, wizDesc } = ctx;
    const container = document.createDocumentFragment();
    const lim = {};
    for (const r of (magic.limits || [])) lim[r.name] = Number(r.value || 0);
    const pickedSet = new Set(d.prepared_spells || []);

    const makeGroup = (title, list, cap, countInPool, pillText) => {
      if (!list || !list.length || !cap) return null;
      const block = document.createElement('div');
      block.className = 'wiz-choice-block';
      const head = document.createElement('div');
      head.className = 'wiz-choice-head';
      head.innerHTML = `<h3>${esc(title)} · ${countInPool} из ${cap}</h3><span class="wiz-source-pill">${esc(pillText)}</span>`;
      block.append(head);

      const grid = document.createElement('div');
      grid.className = 'wiz-options';
      for (const opt of list) {
        const picked = pickedSet.has(opt.id);
        const desc = wizDesc ? wizDesc(opt) : (opt.detail || '');
        const disabled = Boolean(opt.disabled_reason) || (!picked && countInPool >= cap);
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
        btn.disabled = disabled;
        const sfmt = window.SoloSpellFmt;
        const titleFull = opt.name_en ? `${opt.name} (${opt.name_en})` : opt.name;
        const fullInfo = sfmt ? sfmt.formatSpellInspectorText(opt) : (desc || 'Заклинание класса');
        btn.innerHTML = sfmt
          ? `${sfmt.formatSpellCardBodyHtml(opt)}<div class="wiz-opt-right"><span class="wiz-info-btn" role="button" tabindex="0" title="Полное описание" aria-label="Полное описание">?</span><span class="wiz-badge">${picked ? '✓' : '+'}</span></div>`
          : `<div><span class="wiz-opt-title">${esc(opt.name)}</span>${opt.name_en ? `<span class="wiz-opt-en">${esc(opt.name_en)}</span>` : ''}${desc ? `<span class="wiz-opt-desc">${esc(desc)}</span>` : ''}</div><span class="wiz-badge">${picked ? '✓' : '+'}</span>`;
        if (setInfo) {
          btn.addEventListener('mouseenter', () => setInfo(titleFull, fullInfo));
          btn.addEventListener('focus', () => setInfo(titleFull, fullInfo));
        }
        attachInfoBtn(btn, opt, titleFull, sfmt ? sfmt.formatSpellMetaLine(opt) : (opt.detail || ''), fullInfo, setInfo);
        btn.addEventListener('click', () => {
          const next = new Set(d.prepared_spells || []);
          if (next.has(opt.id)) next.delete(opt.id);
          else if (countInPool < cap) next.add(opt.id);
          d.prepared_spells = Array.from(next);
          onChange();
        });
        grid.append(btn);
      }
      block.append(grid);
      return block;
    };

    // 1. Cantrips
    const cantrips = magic.cantrips || [];
    const cantCap = lim['cantrips-known'] || 0;
    if (cantrips.length && cantCap) {
      const pickedC = cantrips.filter((x) => pickedSet.has(x.id)).length;
      const b = makeGroup('Фокусы (заговоры, 0 круг)', cantrips, cantCap, pickedC, `Магия · ур. ${curLevel}`);
      if (b) container.append(b);
    }

    // 2. Leveled spells grouped by spell circle (highest circle first — BG3 style!)
    const spells = magic.spells || [];
    const spellCap = lim['max-prepared'] || 0;
    if (spells.length && spellCap) {
      const pickedTotal = spells.filter((x) => pickedSet.has(x.id)).length;
      const byCircle = new Map();
      for (const sp of spells) {
        const cir = parseSpellCircle(sp);
        if (!byCircle.has(cir)) byCircle.set(cir, []);
        byCircle.get(cir).push(sp);
      }
      const circles = Array.from(byCircle.keys()).sort((a, b) => b - a);
      const wrap = document.createElement('div');
      wrap.className = 'wiz-choice-block';
      const head = document.createElement('div');
      head.className = 'wiz-choice-head';
      head.innerHTML =
        `<h3>Подготовленные заклинания · ${pickedTotal} из ${spellCap}</h3>` +
        `<span class="wiz-source-pill">Круги: ${circles.slice().reverse().join(', ')}</span>`;
      wrap.append(head);

      circles.forEach((cir, ci) => {
        const list = byCircle.get(cir);
        const pickedInCir = list.filter((x) => pickedSet.has(x.id)).length;
        const det = document.createElement('details');
        det.className = 'wiz-spell-circle-det';
        det.open = (ci === 0 || pickedInCir > 0 || circles.length <= 2);
        const sum = document.createElement('summary');
        sum.className = 'wiz-spell-circle-sum';
        sum.innerHTML = `<span>${cir}-й круг заклинаний${ci === 0 && cir >= 2 && curLevel >= cir * 2 - 1 ? ' ★ новый круг' : ''}</span><span class="muted tabular-nums">выбрано ${pickedInCir}</span>`;
        det.append(sum);

        const grid = document.createElement('div');
        grid.className = 'wiz-options';
        for (const opt of list) {
          const picked = pickedSet.has(opt.id);
          const desc = wizDesc ? wizDesc(opt) : '';
          const disabled = Boolean(opt.disabled_reason) || (!picked && pickedTotal >= spellCap);
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.disabled = disabled;
          btn.innerHTML = `<div><span class="wiz-opt-title">${esc(opt.name)}</span>${desc ? `<span class="wiz-opt-desc">${esc(desc)}</span>` : ''}</div><span class="wiz-badge">${picked ? '✓' : '+'}</span>`;
          if (setInfo) {
            btn.addEventListener('mouseenter', () => setInfo(opt.name, desc || `${cir}-й круг`));
            btn.addEventListener('focus', () => setInfo(opt.name, desc || `${cir}-й круг`));
          }
          btn.addEventListener('click', () => {
            const next = new Set(d.prepared_spells || []);
            if (next.has(opt.id)) next.delete(opt.id);
            else if (pickedTotal < spellCap) next.add(opt.id);
            d.prepared_spells = Array.from(next);
            onChange();
          });
          grid.append(btn);
        }
        det.append(grid);
        wrap.append(det);
      });
      container.append(wrap);
    }

    return container;
  }

  function renderLevelUpLayer(stage, ctx) {
    const { contract, draft, answers, curLevel, targetLevel, setInfo, wizDesc, onChange } = ctx;
    const steps = (contract && contract.steps) || [];
    const sheet = (contract && contract.sheet) || {};
    const byId = (id) => steps.find((s) => s.id === id);

    // 1. BG3-style "What this level grants" summary banner
    const pb = Number(sheet.proficiency_bonus || 2);
    const pbUp = [5, 9, 13, 17].includes(curLevel);
    const hdObj = sheet.hit_dice || {};
    const hdSize = Object.keys(hdObj)[0] || '8';
    const slots = sheet.spell_slots || {};
    const slotBadges = Object.entries(slots)
      .filter(([, cnt]) => Number(cnt) > 0)
      .map(([cir, cnt]) => `${cir} кр.: <strong>${cnt}</strong>`)
      .join(' · ');

    const gainCard = document.createElement('div');
    gainCard.className = 'wiz-lvl-summary tabular-nums';
    gainCard.innerHTML =
      `<div class="wiz-lvl-sum-grid">` +
        `<div class="wiz-lvl-stat"><small>Слой уровня</small><strong>${curLevel} из ${targetLevel}</strong></div>` +
        `<div class="wiz-lvl-stat"><small>Макс. HP (d${esc(hdSize)})</small><strong>${esc(sheet.hp_max ?? '—')}</strong></div>` +
        `<div class="wiz-lvl-stat${pbUp ? ' is-highlight' : ''}"><small>Бонус мастерства</small><strong>+${pb}${pbUp ? ' ↑' : ''}</strong></div>` +
        (slotBadges ? `<div class="wiz-lvl-stat"><small>Ячейки заклинаний</small><span class="wiz-lvl-slots">${slotBadges}</span></div>` : '') +
      `</div>`;
    stage.insertBefore(gainCard, stage.lastElementChild);

    let renderedChoice = false;

    // 2. Subclass: full picker on its unlock level (lv 3 in D&D 2024) OR if still not chosen; compact pill on later levels
    const subStep = byId('subclass');
    if (subStep && Array.isArray(subStep.options) && subStep.options.length) {
      const subPicked = subStep.options.find((o) => o.id === draft.subclass_slug);
      const showFullSub = !subPicked || curLevel === 3 || ctx.forceExpandSubclass;
      if (showFullSub) {
        renderedChoice = true;
        const block = document.createElement('div');
        block.className = 'wiz-choice-block';
        block.innerHTML = `<div class="wiz-choice-head"><h3>★ Подкласс (${esc(draft.class_slug || 'класс')})</h3><span class="wiz-source-pill">Уровень ${curLevel}</span></div>`;
        const grid = document.createElement('div');
        grid.className = 'wiz-options';
        for (const opt of subStep.options) {
          const picked = draft.subclass_slug === opt.id;
          const desc = wizDesc ? wizDesc(opt) : (opt.detail || '');
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'wiz-option' + (picked ? ' is-selected' : '');
          btn.innerHTML = `<div><span class="wiz-opt-title">${esc(opt.name)}</span>${desc ? `<span class="wiz-opt-desc">${esc(desc)}</span>` : ''}</div><span class="wiz-badge">${picked ? '✓' : 'Выбрать'}</span>`;
          btn.addEventListener('mouseenter', () => setInfo(opt.name, desc || 'Подкласс героя'));
          btn.addEventListener('focus', () => setInfo(opt.name, desc || 'Подкласс героя'));
          btn.addEventListener('click', () => {
            draft.subclass_slug = opt.id;
            onChange();
          });
          grid.append(btn);
        }
        block.append(grid);
        stage.insertBefore(block, stage.lastElementChild);
      } else {
        const subNote = document.createElement('div');
        subNote.className = 'wiz-sub-picked-bar';
        subNote.innerHTML = `<span>Подкласс: <strong>${esc(subPicked.name)}</strong> (выбран на 3-м ур.)</span><button type="button" class="play-micro-btn" id="wiz-change-sub-btn">Сменить</button>`;
        subNote.querySelector('#wiz-change-sub-btn').addEventListener('click', () => {
          ctx.onExpandSubclass && ctx.onExpandSubclass();
        });
        stage.insertBefore(subNote, stage.lastElementChild);
      }
    }

    // 3. Choices strictly belonging to THIS level (level === curLevel)
    const allChoiceSteps = steps.filter((st) => st.choice_key && st.kind !== 'increase');
    const thisLevelSteps = allChoiceSteps.filter((st) => Number(st.level || 0) === curLevel || String(st.choice_key).includes(':' + curLevel + ':'));
    const overdueSteps = allChoiceSteps.filter((st) => {
      if (thisLevelSteps.includes(st)) return false;
      if (st.kind === 'asi') {
        const raw = answers[st.choice_key] && !Array.isArray(answers[st.choice_key]) ? answers[st.choice_key] : (st.increases || {});
        const sum = Object.values(raw || {}).reduce((a, b) => a + Number(b || 0), 0);
        return sum < Number(st.points || 2);
      }
      const cur = Array.isArray(answers[st.choice_key]) ? answers[st.choice_key].length : (Array.isArray(st.chosen) ? st.chosen.length : 0);
      return cur < Number(st.count || 1);
    });

    if (thisLevelSteps.some((s) => s.kind === 'skill' || s.kind === 'expertise')) {
      stage.insertBefore(renderSkillsLegend(pb), stage.lastElementChild);
    }

    for (const st of thisLevelSteps) {
      renderedChoice = true;
      const blk = renderChoiceBlock(st, {
        answers, sheet, draft, onChange, setInfo, wizDesc,
        sourceLabel: `Уровень ${curLevel}`,
      });
      stage.insertBefore(blk, stage.lastElementChild);
    }

    // 4. Spells unlocked/prepared at this level (grouped by circle, never disappears!)
    const magic = byId('magic');
    if (magic && ((magic.cantrips || []).length || (magic.spells || []).length)) {
      const frag = renderSpellsByCircle(magic, draft, curLevel, { onChange, setInfo, wizDesc });
      if (frag.childNodes.length) {
        renderedChoice = true;
        stage.insertBefore(frag, stage.lastElementChild);
      }
    }

    // 5. Overdue choices from earlier levels in a clean collapsible block (never mixed into current level)
    if (overdueSteps.length) {
      const det = document.createElement('details');
      det.className = 'wiz-overdue-det';
      det.open = true;
      det.innerHTML = `<summary>Незавершённые выборы с прошлых уровней (${overdueSteps.length})</summary>`;
      for (const st of overdueSteps) {
        const blk = renderChoiceBlock(st, {
          answers, sheet, draft, onChange, setInfo, wizDesc,
          sourceLabel: st.level ? `Уровень ${st.level}` : 'База (1 ур.)',
        });
        det.append(blk);
      }
      stage.insertBefore(det, stage.lastElementChild);
    }

    if (!renderedChoice) {
      const p = document.createElement('p');
      p.className = 'muted';
      p.textContent = `На ${curLevel}-м уровне герой автоматически получил прирост хитов и классовые умения. Проверьте лист справа и переходите к следующему уровню!`;
      stage.insertBefore(p, stage.lastElementChild);
    }
  }

  window.SoloWizardLevels = {
    SKILL_META,
    computeSkillMap,
    renderSkillsLegend,
    renderSheetSkills,
    renderChoiceBlock,
    renderSpellsByCircle,
    renderLevelUpLayer,
    fmtMod,
  };
})();
