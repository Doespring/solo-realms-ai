/* Solo Realms AI — Project 2 SaaS UI (r361): Account/BYOK, Admin & Shareable Chronicles.
   Note: welcome-page adventure template shelf removed per user request.
*/
(function () {
  'use strict';

  function esc(v) {
    return String(v == null ? '' : v)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function toast(msg) {
    if (typeof window.soloShowToast === 'function') window.soloShowToast(msg);
  }

  async function apiJson(url, method, body) {
    const opts = { method: method || 'GET', credentials: 'same-origin', headers: {} };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const r = await fetch(url, opts);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) {
      const msg = (d && d.detail && (d.detail.message || d.detail)) || d.message || ('Ошибка HTTP ' + r.status);
      throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
    }
    return d;
  }

  async function mountAccountAndAdmin() {
    const pane = document.getElementById('spane-data') || document.getElementById('spane-general');
    if (!pane || document.getElementById('saas-account-panel')) return;
    let me = null;
    try {
      me = await apiJson('/api/saas/me', 'GET');
    } catch (_e) {
      return;
    }
    const q = me.quota || {};
    const byok = q.byok || {};
    const tLim = q.turns_limit < 0 ? '∞' : q.turns_limit;
    const iLim = q.images_limit < 0 ? '∞' : q.images_limit;

    const panel = document.createElement('div');
    panel.id = 'saas-account-panel';
    panel.className = 'saas-panel';
    panel.innerHTML =
      `<h4>Аккаунт, квоты и свой API-ключ (BYOK)</h4>` +
      `<div class="saas-quota-grid">` +
        `<div class="saas-stat"><div class="saas-stat-lbl">Ходов сегодня</div><div class="saas-stat-val tabular-nums">${esc(q.turns_used || 0)} / ${esc(tLim)}</div></div>` +
        `<div class="saas-stat"><div class="saas-stat-lbl">Артов сегодня</div><div class="saas-stat-val tabular-nums">${esc(q.images_used || 0)} / ${esc(iLim)}</div></div>` +
        `<div class="saas-stat"><div class="saas-stat-lbl">Расход всего</div><div class="saas-stat-val tabular-nums">${esc(q.total_cost_rub || 0)} ₽</div></div>` +
      `</div>` +
      `<div class="muted">${byok.configured ? 'Активен проверенный личный ключ: ' + esc(byok.key_hint) : 'Подключите свой ключ RouterAI/OpenRouter — он проверится на сервере и будет использоваться вместо платформенного лимита.'}</div>` +
      `<div class="saas-row">` +
        `<input id="saas-byok-input" type="password" class="field-input" placeholder="sk-…" autocomplete="off" />` +
        `<button type="button" id="saas-byok-save" class="btn-secondary">Проверить и сохранить</button>` +
        (byok.configured ? `<button type="button" id="saas-byok-del" class="btn-secondary">Удалить</button>` : '') +
      `</div>` +
      `<div id="saas-admin-mount"></div>`;

    pane.appendChild(panel);

    const saveBtn = panel.querySelector('#saas-byok-save');
    if (saveBtn) {
      saveBtn.addEventListener('click', async () => {
        const inp = panel.querySelector('#saas-byok-input');
        const key = inp ? inp.value.trim() : '';
        if (!key) return;
        saveBtn.disabled = true;
        try {
          await apiJson('/api/saas/byok', 'POST', { api_key: key });
          toast('Свой API-ключ проверен, зашифрован и активирован.');
          panel.remove();
          mountAccountAndAdmin();
        } catch (e) {
          toast(e.message);
          saveBtn.disabled = false;
        }
      });
    }
    const delBtn = panel.querySelector('#saas-byok-del');
    if (delBtn) {
      delBtn.addEventListener('click', async () => {
        try {
          await apiJson('/api/saas/byok', 'DELETE');
          toast('Ключ BYOK удалён.');
          panel.remove();
          mountAccountAndAdmin();
        } catch (e) {
          toast(e.message);
        }
      });
    }

    if (q.is_admin) {
      renderAdminBox(panel.querySelector('#saas-admin-mount'));
    }
  }

  async function renderAdminBox(mount) {
    if (!mount) return;
    let ov = null;
    try {
      ov = await apiJson('/api/admin/overview', 'GET');
    } catch (_e) {
      return;
    }
    const set = ov.settings || {};
    const users = ov.users || [];
    const invites = ov.invites || [];

    mount.innerHTML =
      `<div class="saas-share-box">` +
        `<h4>Панель администратора</h4>` +
        `<div class="saas-row">` +
          `<label class="check-row"><input id="adm-allow-reg" type="checkbox"${set.allow_register ? ' checked' : ''} /><span>Открытая регистрация</span></label>` +
          `<label class="check-row"><input id="adm-inv-only" type="checkbox"${set.invite_only ? ' checked' : ''} /><span>Регистрация по инвайтам</span></label>` +
          `<button type="button" id="adm-new-inv" class="btn-secondary">+ Инвайт-код</button>` +
        `</div>` +
        `<table class="saas-admin-table"><thead><tr><th>ID</th><th>Имя / Почта</th><th>Кампаний</th><th>Ходов</th><th>Расход</th><th>Бонус</th></tr></thead><tbody>` +
          users.map((u) =>
            `<tr><td>${esc(u.id)}</td><td>${esc(u.name)} · <span class="muted">${esc(u.email)}</span></td><td>${esc(u.campaigns_count)}</td><td>${esc(u.turns_used)}</td><td>${esc(u.total_cost_rub)} ₽</td>` +
            `<td><button type="button" class="play-micro-btn adm-bonus-btn" data-uid="${esc(u.id)}">+50 ходов</button></td></tr>`
          ).join('') +
        `</tbody></table>` +
        (invites.length ? `<div class="muted">Инвайты: ${invites.slice(0, 6).map((i) => `${esc(i.code)} (${i.used}/${i.max_uses})`).join(' · ')}</div>` : '') +
      `</div>`;

    const syncSettings = async () => {
      try {
        await apiJson('/api/admin/settings', 'POST', {
          allow_register: mount.querySelector('#adm-allow-reg').checked,
          invite_only: mount.querySelector('#adm-inv-only').checked,
        });
        toast('Настройки регистрации обновлены.');
      } catch (e) {
        toast(e.message);
      }
    };
    mount.querySelector('#adm-allow-reg').addEventListener('change', syncSettings);
    mount.querySelector('#adm-inv-only').addEventListener('change', syncSettings);
    mount.querySelector('#adm-new-inv').addEventListener('click', async () => {
      try {
        const inv = await apiJson('/api/admin/invites', 'POST', { max_uses: 5, note: 'beta' });
        const link = window.location.origin + '/auth/setup?invite=' + encodeURIComponent(inv.code);
        if (navigator.clipboard) navigator.clipboard.writeText(link).catch(() => {});
        toast('Создан инвайт: ' + inv.code + ' (ссылка скопирована)');
        renderAdminBox(mount);
      } catch (e) {
        toast(e.message);
      }
    });
    mount.querySelectorAll('.adm-bonus-btn').forEach((b) => {
      b.addEventListener('click', async () => {
        try {
          await apiJson('/api/admin/users/' + b.dataset.uid + '/quota', 'POST', { add_bonus_turns: 50 });
          toast('Выдано +50 ходов.');
          renderAdminBox(mount);
        } catch (e) {
          toast(e.message);
        }
      });
    });
  }

  function refreshChronicleShares() {
    const dlg = document.getElementById('chronicle-dlg');
    if (!dlg) return;
    let box = dlg.querySelector('#saas-share-mount');
    if (!box) {
      box = document.createElement('div');
      box.id = 'saas-share-mount';
      box.className = 'saas-share-box';
      box.innerHTML =
        `<div class="saas-row">` +
          `<button type="button" id="saas-make-share-btn" class="btn-secondary">🔗 Создать ссылку-превью для друзей</button>` +
        `</div>` +
        `<div id="saas-share-list"></div>`;
      dlg.appendChild(box);
      const mk = box.querySelector('#saas-make-share-btn');
      mk.addEventListener('click', async () => {
        const cid = localStorage.getItem('solo-campaign');
        if (!cid) return;
        try {
          const res = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/share', 'POST', {});
          const absUrl = window.location.origin + res.url;
          if (navigator.clipboard) navigator.clipboard.writeText(absUrl).catch(() => {});
          toast('Публичная ссылка создана: ' + absUrl);
          loadShares(cid, box.querySelector('#saas-share-list'));
        } catch (e) {
          toast(e.message);
        }
      });
    }
    const cid = localStorage.getItem('solo-campaign');
    const listEl = box.querySelector('#saas-share-list');
    if (cid && listEl) loadShares(cid, listEl);
  }

  function enhanceChronicleDialogWithShare() {
    const obs = new MutationObserver(() => {
      const dlg = document.getElementById('chronicle-dlg');
      if (dlg && dlg.open) refreshChronicleShares();
    });
    obs.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open'] });
  }

  async function loadShares(cid, mount) {
    if (!mount) return;
    mount.innerHTML = '';
    try {
      const d = await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/shares', 'GET');
      const items = (d.shares || []).filter((s) => !s.revoked);
      mount.innerHTML = items.map((s) =>
        `<div class="saas-share-item"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.url)}</a>` +
        `<button type="button" class="play-micro-btn saas-rev-btn" data-tok="${esc(s.token)}">Отозвать</button></div>`
      ).join('');
      mount.querySelectorAll('.saas-rev-btn').forEach((b) => {
        b.addEventListener('click', async () => {
          await apiJson('/api/campaigns/' + encodeURIComponent(cid) + '/share/' + encodeURIComponent(b.dataset.tok), 'DELETE');
          toast('Ссылка отозвана.');
          loadShares(cid, mount);
        });
      });
    } catch (_e) {}
  }

  function init() {
    mountAccountAndAdmin();
    enhanceChronicleDialogWithShare();
  }

  window.SoloSaasUI = { refreshShares: refreshChronicleShares };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
