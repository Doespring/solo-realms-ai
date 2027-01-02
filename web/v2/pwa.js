/* Solo Realms AI — PWA Install Controller (r375).
   Handles beforeinstallprompt (Android/Chrome/Edge) and iOS Safari A2HS instructions. */
(function () {
  'use strict';

  let deferredPrompt = null;

  function isStandalone() {
    return (
      window.matchMedia('(display-mode: standalone)').matches ||
      window.navigator.standalone === true
    );
  }

  function isIOS() {
    const ua = window.navigator.userAgent || '';
    return /iPhone|iPad|iPod/i.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  }

  function isAndroid() {
    return /Android/i.test(window.navigator.userAgent || '');
  }

  function updateInstallButtons() {
    const installed = isStandalone();
    const btns = [
      document.getElementById('pwa-install-mobile-btn'),
      document.getElementById('pwa-install-menu-btn'),
      document.getElementById('pwa-install-header-btn'),
    ].filter(Boolean);

    for (const btn of btns) {
      if (installed) {
        btn.hidden = true;
      } else {
        btn.hidden = false;
      }
    }
  }

  function openInstallHelpDialog() {
    const dlg = document.getElementById('pwa-install-dlg');
    if (!dlg) return;
    const iosBox = document.getElementById('pwa-help-ios');
    const andBox = document.getElementById('pwa-help-android');
    const deskBox = document.getElementById('pwa-help-desktop');
    const ios = isIOS();
    const android = isAndroid();
    if (iosBox) iosBox.hidden = !ios;
    if (andBox) andBox.hidden = !android;
    if (deskBox) deskBox.hidden = (ios || android);
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute('open', '');
    }
  }

  async function triggerInstall() {
    // Close mobile drawer or dropdowns if open
    const drawerClose = document.getElementById('mobile-drawer-close');
    const drawer = document.getElementById('mobile-drawer');
    if (drawer && drawer.classList.contains('is-open') && drawerClose) {
      drawerClose.click();
    }
    document.querySelectorAll('.nav-dropdown[open]').forEach((d) => d.removeAttribute('open'));

    if (deferredPrompt) {
      try {
        deferredPrompt.prompt();
        const choice = await deferredPrompt.userChoice;
        if (choice && choice.outcome === 'accepted') {
          deferredPrompt = null;
          updateInstallButtons();
        }
      } catch (e) {
        openInstallHelpDialog();
      }
      return;
    }
    openInstallHelpDialog();
  }

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredPrompt = e;
    updateInstallButtons();
  });

  window.addEventListener('appinstalled', () => {
    deferredPrompt = null;
    updateInstallButtons();
  });

  document.addEventListener('DOMContentLoaded', () => {
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    }

    updateInstallButtons();

    ['pwa-install-mobile-btn', 'pwa-install-menu-btn', 'pwa-install-header-btn'].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.addEventListener('click', triggerInstall);
    });

    const closeBtn = document.getElementById('pwa-install-close');
    const dlg = document.getElementById('pwa-install-dlg');
    if (closeBtn && dlg) {
      closeBtn.addEventListener('click', () => {
        if (typeof dlg.close === 'function') dlg.close();
        else dlg.removeAttribute('open');
      });
    }
  });
})();
