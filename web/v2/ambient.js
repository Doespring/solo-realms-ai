/* Solo Realms AI — Gentle Procedural Web Audio Ambient Engine (r363).
   - Strictly OPTIONAL and OFF by default (localStorage 'solo-ambient-on' === 'on').
   - Ultra-soft, warm low-pass filtered textures (zero harsh sawtooth, zero piercing crackles).
   - 100% CSP-clean, zero external assets.
*/
(function () {
  'use strict';

  const MOODS = new Set([
    'tavern', 'forest', 'rain', 'dungeon', 'tension',
    'battle', 'town', 'night', 'cave', 'sea',
  ]);

  let ctx = null;
  let masterGain = null;
  let noiseBuf = null;
  let currentMood = '';
  let currentGroup = null;
  let masterSoundOn = localStorage.getItem('solo-sound') !== 'off';
  // OFF by default unless the player explicitly opts in
  let ambientOptIn = localStorage.getItem('solo-ambient-on') === 'on';
  let volume = parseFloat(localStorage.getItem('solo-ambient-vol') || '0.25');
  if (!Number.isFinite(volume)) volume = 0.25;
  volume = Math.max(0, Math.min(1, volume));
  let userUnlocked = false;
  let timers = [];

  function isActive() {
    return masterSoundOn && ambientOptIn && volume > 0.001;
  }

  function effectiveGain() {
    // Soft ceiling so ambient stays subtle background texture
    return Math.max(0.0001, volume * 0.14);
  }

  function ensureCtx() {
    if (!isActive()) return null;
    const Ctor = window.AudioContext || window.webkitAudioContext;
    if (!Ctor) return null;
    if (!ctx) {
      ctx = new Ctor();
      masterGain = ctx.createGain();
      masterGain.gain.value = effectiveGain();
      masterGain.connect(ctx.destination);
      noiseBuf = buildBrownNoiseBuffer(ctx, 6.0);
    }
    if (ctx.state === 'suspended' && userUnlocked) {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  function buildBrownNoiseBuffer(ac, seconds) {
    // Deep, warm brownian noise (6 dB/oct roll-off) — gentle on the ears, never hissy
    const len = Math.floor(ac.sampleRate * seconds);
    const buf = ac.createBuffer(1, len, ac.sampleRate);
    const data = buf.getChannelData(0);
    let last = 0.0;
    for (let i = 0; i < len; i++) {
      const white = Math.random() * 2 - 1;
      last = (last + 0.018 * white) / 1.018;
      data[i] = last * 1.6;
    }
    // Smooth loop seam crossfade (last 0.15s -> first 0.15s)
    const fade = Math.min(Math.floor(ac.sampleRate * 0.15), Math.floor(len / 4));
    for (let i = 0; i < fade; i++) {
      const k = i / fade;
      data[len - fade + i] = data[len - fade + i] * (1 - k) + data[i] * k;
    }
    return buf;
  }

  function clearTimers() {
    while (timers.length) clearInterval(timers.pop());
  }

  function stopGroup(group, fadeSec) {
    if (!group || !ctx) return;
    const now = ctx.currentTime;
    try {
      group.gain.gain.cancelScheduledValues(now);
      group.gain.gain.setTargetAtTime(0.0001, now, Math.max(0.12, fadeSec / 3));
    } catch (_e) {}
    setTimeout(() => {
      for (const n of group.nodes) {
        try { if (n.stop) n.stop(); } catch (_e) {}
        try { if (n.disconnect) n.disconnect(); } catch (_e) {}
      }
      try { group.gain.disconnect(); } catch (_e) {}
    }, Math.ceil((fadeSec + 0.35) * 1000));
  }

  function makeNoiseLoop(ac, dest, filterType, freq, q, gainVal) {
    const src = ac.createBufferSource();
    src.buffer = noiseBuf;
    src.loop = true;
    const flt = ac.createBiquadFilter();
    flt.type = filterType;
    flt.frequency.value = freq;
    flt.Q.value = q;
    const g = ac.createGain();
    g.gain.value = gainVal;
    src.connect(flt);
    flt.connect(g);
    g.connect(dest);
    src.start();
    return [src, flt, g];
  }

  function makeSoftSine(ac, dest, freq, gainVal) {
    const osc = ac.createOscillator();
    osc.type = 'sine';
    osc.frequency.value = freq;
    const g = ac.createGain();
    g.gain.value = gainVal;
    osc.connect(g);
    g.connect(dest);
    osc.start();
    return [osc, g];
  }

  function buildMood(ac, mood) {
    const groupGain = ac.createGain();
    groupGain.gain.value = 0.0001;
    groupGain.connect(masterGain);
    const nodes = [];

    if (mood === 'tavern') {
      // Soft hearth warmth only — no sharp crackles
      nodes.push(...makeNoiseLoop(ac, groupGain, 'lowpass', 240, 0.5, 0.55));
      nodes.push(...makeSoftSine(ac, groupGain, 110, 0.035));
      nodes.push(...makeSoftSine(ac, groupGain, 165, 0.018));
    } else if (mood === 'rain') {
      // Muffled rain behind glass
      nodes.push(...makeNoiseLoop(ac, groupGain, 'bandpass', 520, 0.4, 0.55));
      nodes.push(...makeNoiseLoop(ac, groupGain, 'lowpass', 200, 0.5, 0.35));
    } else if (mood === 'forest' || mood === 'night') {
      // Gentle breeze through pines
      nodes.push(...makeNoiseLoop(ac, groupGain, 'lowpass', mood === 'night' ? 280 : 380, 0.5, 0.45));
      nodes.push(...makeSoftSine(ac, groupGain, mood === 'night' ? 98 : 130.8, 0.022));
    } else if (mood === 'dungeon' || mood === 'cave') {
      // Subtle low stone hall air
      nodes.push(...makeNoiseLoop(ac, groupGain, 'lowpass', 160, 0.6, 0.50));
      nodes.push(...makeSoftSine(ac, groupGain, 65.4, 0.035));
      nodes.push(...makeSoftSine(ac, groupGain, 98.0, 0.018));
    } else if (mood === 'sea') {
      // Slow gentle ocean swell
      const [src, flt, g] = makeNoiseLoop(ac, groupGain, 'lowpass', 320, 0.5, 0.52);
      const lfo = ac.createOscillator();
      const lfoGain = ac.createGain();
      lfo.frequency.value = 0.11;
      lfoGain.gain.value = 0.16;
      lfo.connect(lfoGain);
      lfoGain.connect(g.gain);
      lfo.start();
      nodes.push(src, flt, g, lfo, lfoGain);
    } else if (mood === 'tension' || mood === 'battle') {
      // Calm, deep low fifth — atmospheric without annoying drums or dissonance
      nodes.push(...makeNoiseLoop(ac, groupGain, 'lowpass', 220, 0.6, 0.42));
      nodes.push(...makeSoftSine(ac, groupGain, 73.4, 0.042));
      nodes.push(...makeSoftSine(ac, groupGain, 110.0, 0.024));
    } else {
      // town — barely audible warm air
      nodes.push(...makeNoiseLoop(ac, groupGain, 'lowpass', 320, 0.5, 0.30));
      nodes.push(...makeSoftSine(ac, groupGain, 146.8, 0.015));
    }

    const now = ac.currentTime;
    groupGain.gain.setTargetAtTime(1.0, now, 0.7);
    return { gain: groupGain, nodes, mood };
  }

  function applyMood(nextMood) {
    const mood = MOODS.has(String(nextMood || '').toLowerCase())
      ? String(nextMood).toLowerCase()
      : 'town';
    currentMood = mood;
    if (!isActive()) {
      clearTimers();
      if (currentGroup) {
        stopGroup(currentGroup, 0.45);
        currentGroup = null;
      }
      return;
    }
    const ac = ensureCtx();
    if (!ac) return;
    if (currentGroup && currentGroup.mood === mood) return;
    clearTimers();
    if (currentGroup) stopGroup(currentGroup, 1.0);
    currentGroup = buildMood(ac, mood);
  }

  function setEnabled(on) {
    masterSoundOn = Boolean(on);
    if (!isActive()) {
      clearTimers();
      if (currentGroup) {
        stopGroup(currentGroup, 0.35);
        currentGroup = null;
      }
    } else if (currentMood && userUnlocked) {
      applyMood(currentMood);
    }
  }

  function setAmbientOptIn(on) {
    ambientOptIn = Boolean(on);
    localStorage.setItem('solo-ambient-on', ambientOptIn ? 'on' : 'off');
    userUnlocked = true;
    if (!isActive()) {
      clearTimers();
      if (currentGroup) {
        stopGroup(currentGroup, 0.35);
        currentGroup = null;
      }
    } else if (currentMood) {
      applyMood(currentMood);
    }
  }

  function setVolume(val) {
    const n = parseFloat(val);
    if (!Number.isFinite(n)) return;
    volume = Math.max(0, Math.min(1, n));
    localStorage.setItem('solo-ambient-vol', String(Math.round(volume * 100) / 100));
    if (masterGain && ctx) {
      masterGain.gain.setTargetAtTime(effectiveGain(), ctx.currentTime, 0.12);
    }
    if (!isActive() && currentGroup) {
      clearTimers();
      stopGroup(currentGroup, 0.35);
      currentGroup = null;
    } else if (isActive() && currentMood && !currentGroup && userUnlocked) {
      applyMood(currentMood);
    }
  }

  function stop() {
    clearTimers();
    if (currentGroup) {
      stopGroup(currentGroup, 0.4);
      currentGroup = null;
    }
  }

  function unlock() {
    userUnlocked = true;
    if (isActive() && ctx && ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    if (isActive() && currentMood && !currentGroup) {
      applyMood(currentMood);
    }
  }

  document.addEventListener('pointerdown', unlock, { once: true, passive: true });
  document.addEventListener('keydown', unlock, { once: true, passive: true });

  window.SoloAmbient = {
    setMood: applyMood,
    setEnabled,
    setAmbientOptIn,
    setVolume,
    stop,
    unlock,
    getState: () => ({ enabled: masterSoundOn, ambientOn: ambientOptIn, volume, mood: currentMood }),
  };
})();
