/* ── Solo Realms AI v2 · Конструктор мира, карты, раздатки и Библия кампании (r336) ── */
(() => {
  'use strict';

  const LS_KEY = 'solo-v2-wb-owner';
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function getOwnerId() {
    let id = localStorage.getItem(LS_KEY);
    if (!id || !/^[a-zA-Z0-9_.-]{6,80}$/.test(id)) {
      id = 'wb-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
      localStorage.setItem(LS_KEY, id);
    }
    return id;
  }

  function resetOwnerId() {
    const id = 'wb-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
    localStorage.setItem(LS_KEY, id);
    return id;
  }

  function openLightbox(asset) {
    let dlg = document.getElementById('solo-asset-lightbox');
    if (!dlg) {
      dlg = document.createElement('dialog');
      dlg.id = 'solo-asset-lightbox';
      dlg.className = 'wb-lightbox';
      dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
      document.body.append(dlg);
    }
    dlg.innerHTML =
      `<div class="wb-lb-inner">` +
        `<div class="wb-lb-head">` +
          `<div><span class="gm-preset-badge">${esc(asset.kind_label || '')}</span><h3 class="font-book">${esc(asset.title || 'Материал')}</h3></div>` +
          `<button type="button" class="btn-secondary btn-sm wb-lb-close">Закрыть</button>` +
        `</div>` +
        `<img class="wb-lb-img" src="${esc(asset.url)}" alt="${esc(asset.title || '')}" />` +
        (asset.player_caption ? `<p class="muted wb-lb-cap">${esc(asset.player_caption)}</p>` : '') +
      `</div>`;
    const closeBtn = dlg.querySelector('.wb-lb-close');
    if (closeBtn) closeBtn.addEventListener('click', () => dlg.close());
    if (!dlg.open) dlg.showModal();
  }

  function renderGallery(container, ownerId, assets, { allowDelete = true, onChanged = null } = {}) {
    if (!container) return;
    container.replaceChildren();
    if (!assets || !assets.length) {
      container.innerHTML = '<p class="muted wb-empty">Пока нет карт и раздаток. Загрузите PDF книги или добавьте свои изображения выше.</p>';
      return;
    }
    assets.forEach((a) => {
      const card = document.createElement('div');
      card.className = 'wb-asset-card';
      card.innerHTML =
        `<button type="button" class="wb-thumb-btn" title="Открыть крупно">` +
          `<img src="${esc(a.url)}" alt="${esc(a.title || '')}" loading="lazy" />` +
        `</button>` +
        `<div class="wb-asset-meta">` +
          `<span class="wb-asset-badge">${esc(a.kind_label || a.kind)}${a.page ? ` · стр. ${a.page}` : ''}</span>` +
          `<strong class="wb-asset-title">${esc(a.title || 'Материал')}</strong>` +
          (a.player_caption ? `<span class="wb-asset-cap">${esc(a.player_caption)}</span>` : '') +
        `</div>`;
      card.querySelector('.wb-thumb-btn').addEventListener('click', () => openLightbox(a));
      if (allowDelete) {
        const del = document.createElement('button');
        del.type = 'button';
        del.className = 'wb-del-btn';
        del.title = 'Удалить';
        del.textContent = '✕';
        del.addEventListener('click', async () => {
          try {
            await fetch(`/api/world-builder/${encodeURIComponent(ownerId)}/assets/${encodeURIComponent(a.id)}`, {
              method: 'DELETE', credentials: 'same-origin',
            });
            if (onChanged) onChanged();
          } catch (e) {}
        });
        card.append(del);
      }
      container.append(card);
    });
  }

  function applyDetectedStartLevel(lvl, fromPdf) {
    const n = Number(lvl || 0);
    if (!Number.isFinite(n) || n < 1 || n > 20) return;
    const sel = $('prep-start-level');
    if (sel) {
      if (!Array.from(sel.options).some((o) => Number(o.value) === n)) {
        const opt = document.createElement('option');
        opt.value = String(n);
        opt.textContent = `${n}-й уровень`;
        sel.append(opt);
      }
      sel.value = String(n);
    }
    const note = $('prep-start-level-note');
    if (note && fromPdf) {
      note.textContent = `Определено автоматически из PDF: ${n}-й уровень`;
    }
    window.dispatchEvent(new CustomEvent('solo:starting-level-detected', { detail: { level: n, fromPdf: Boolean(fromPdf) } }));
  }

  async function refreshDraftGallery() {
    const ownerId = getOwnerId();
    const gallery = $('wb-assets-gallery');
    const badge = $('prep-bible-badge');
    try {
      const r = await fetch(`/api/world-builder/${encodeURIComponent(ownerId)}/assets`, { credentials: 'same-origin' });
      if (!r.ok) return;
      const data = await r.json();
      renderGallery(gallery, ownerId, data.assets || [], { allowDelete: true, onChanged: refreshDraftGallery });
      if (badge) badge.hidden = !data.bible;
      if (data.starting_level && Number(data.starting_level) > 1) applyDetectedStartLevel(data.starting_level, true);
    } catch (e) {}
  }

  async function analyzePdfForDraft(file) {
    const ownerId = getOwnerId();
    const statusEl = $('prep-file-status');
    const barWrap = $('prep-book-progress');
    const barFill = $('prep-book-bar');
    if (barWrap) barWrap.hidden = false;
    if (barFill) barFill.value = 25;
    if (statusEl) statusEl.textContent = `Извлекаем карты, раздатки и план Мастера из «${file.name}»…`;

    const fd = new FormData();
    fd.append('file', file);
    fd.append('title', ($('prep-title') && $('prep-title').value) || '');
    fd.append('description', ($('prep-description') && $('prep-description').value) || '');
    fd.append('gm_notes', ($('prep-gm-notes') && $('prep-gm-notes').value) || '');
    fd.append('run_vision', '1');
    fd.append('run_bible', '1');

    try {
      const r = await fetch(`/api/world-builder/${encodeURIComponent(ownerId)}/analyze-pdf`, {
        method: 'POST', credentials: 'same-origin', body: fd,
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({}));
        throw new Error((err.detail && err.detail.message) || (typeof err.detail === 'string' ? err.detail : '') || `HTTP ${r.status}`);
      }
      const res = await r.json();
      if (barFill) barFill.value = 100;
      if (res && res.starting_level) applyDetectedStartLevel(res.starting_level, true);
      const msg = `PDF разобран (${res.pages || 1} стр.): найдено карт/раздаток — ${res.extracted_count || 0}` + (res.bible ? ', план Мастера собран.' : '.');
      if (statusEl) statusEl.textContent = msg;
      await refreshDraftGallery();
      return res;
    } catch (e) {
      if (statusEl) statusEl.textContent = 'Ошибка извлечения PDF: ' + e.message;
      return null;
    }
  }

  function wireWorldBuilder() {
    const assetInput = $('wb-asset-input');
    if (assetInput) {
      assetInput.addEventListener('change', async (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        const ownerId = getOwnerId();
        const fd = new FormData();
        fd.append('file', file);
        fd.append('kind', ($('wb-asset-kind') && $('wb-asset-kind').value) || 'handout');
        fd.append('title', ($('wb-asset-title') && $('wb-asset-title').value.trim()) || file.name.replace(/\.[^.]+$/, ''));
        fd.append('description', '');
        try {
          const r = await fetch(`/api/world-builder/${encodeURIComponent(ownerId)}/assets`, {
            method: 'POST', credentials: 'same-origin', body: fd,
          });
          if (!r.ok) throw new Error('Не удалось загрузить картинку');
          if ($('wb-asset-title')) $('wb-asset-title').value = '';
          assetInput.value = '';
          await refreshDraftGallery();
        } catch (err) {
          alert(err.message);
        }
      });
    }

    const bibleBtn = $('wb-build-bible-btn');
    if (bibleBtn) {
      bibleBtn.addEventListener('click', async () => {
        const ownerId = getOwnerId();
        const title = ($('prep-title') && $('prep-title').value.trim()) || '';
        const description = ($('prep-description') && $('prep-description').value.trim()) || '';
        const gmNotes = ($('prep-gm-notes') && $('prep-gm-notes').value.trim()) || '';
        if (!title && !description && !gmNotes) {
          if ($('prep-file-status')) $('prep-file-status').textContent = 'Сначала заполните название или завязку мира.';
          return;
        }
        bibleBtn.disabled = true;
        bibleBtn.textContent = 'Собираем план Мастера…';
        try {
          const r = await fetch(`/api/world-builder/${encodeURIComponent(ownerId)}/build-bible`, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ title, description, gm_notes: gmNotes }),
          });
          if (!r.ok) throw new Error(`HTTP ${r.status}`);
          if ($('prep-file-status')) $('prep-file-status').textContent = 'Скрытый план повествования для Мастера готов!';
          await refreshDraftGallery();
        } catch (err) {
          if ($('prep-file-status')) $('prep-file-status').textContent = 'Ошибка: ' + err.message;
        } finally {
          bibleBtn.disabled = false;
          bibleBtn.textContent = 'Собрать план Мастера без книги';
        }
      });
    }

    refreshDraftGallery();
  }

  async function transferToCampaign(campaignId) {
    if (!campaignId) return;
    const ownerId = getOwnerId();
    try {
      await fetch(`/api/world-builder/${encodeURIComponent(ownerId)}/transfer/${encodeURIComponent(campaignId)}`, {
        method: 'POST', credentials: 'same-origin',
      });
    } catch (e) {}
    resetOwnerId();
  }

  async function openCampaignMaterials(campaignId) {
    if (!campaignId) return;
    let dlg = document.getElementById('solo-materials-dialog');
    if (!dlg) {
      dlg = document.createElement('dialog');
      dlg.id = 'solo-materials-dialog';
      dlg.className = 'wb-materials-dlg';
      dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });
      document.body.append(dlg);
    }
    const reload = async () => {
      const r = await fetch(`/api/world-builder/${encodeURIComponent(campaignId)}/assets`, { credentials: 'same-origin' });
      const data = r.ok ? await r.json() : { assets: [] };
      dlg.innerHTML =
        `<div class="wb-mat-inner">` +
          `<div class="wb-lb-head">` +
            `<h3 class="font-book">Карты и раздатки кампании</h3>` +
            `<button type="button" class="btn-secondary btn-sm wb-mat-close">Закрыть</button>` +
          `</div>` +
          `<div class="wb-upload-row">` +
            `<select id="wb-live-kind" class="field-select wb-kind-select">` +
              `<option value="tactical_map">Тактическая карта</option>` +
              `<option value="world_map">Карта мира</option>` +
              `<option value="handout">Раздатка</option>` +
            `</select>` +
            `<input id="wb-live-title" class="field-input wb-title-input" type="text" maxlength="100" placeholder="Название" />` +
            `<label class="btn-secondary btn-sm">+ Загрузить<input id="wb-live-file" type="file" accept="image/png,image/jpeg,image/webp" hidden /></label>` +
          `</div>` +
          `<div id="wb-live-gallery" class="wb-gallery"></div>` +
        `</div>`;
      dlg.querySelector('.wb-mat-close').addEventListener('click', () => dlg.close());
      renderGallery(dlg.querySelector('#wb-live-gallery'), campaignId, data.assets || [], { allowDelete: true, onChanged: reload });
      const liveInp = dlg.querySelector('#wb-live-file');
      liveInp.addEventListener('change', async (ev) => {
        const f = ev.target.files && ev.target.files[0];
        if (!f) return;
        const fd = new FormData();
        fd.append('file', f);
        fd.append('kind', dlg.querySelector('#wb-live-kind').value || 'handout');
        fd.append('title', dlg.querySelector('#wb-live-title').value.trim() || f.name.replace(/\.[^.]+$/, ''));
        await fetch(`/api/world-builder/${encodeURIComponent(campaignId)}/assets`, { method: 'POST', credentials: 'same-origin', body: fd });
        await reload();
      });
    };
    await reload();
    if (!dlg.open) dlg.showModal();
  }

  document.addEventListener('DOMContentLoaded', wireWorldBuilder);
  window.soloWorldBuilder = {
    openLightbox, getOwnerId, refreshDraftGallery, analyzePdfForDraft, transferToCampaign, openCampaignMaterials, openLightbox };
})();
