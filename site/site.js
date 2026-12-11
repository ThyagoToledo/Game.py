(function () {
  "use strict";

  const bridge = window.tensuraSaveBridge;
  if (!bridge) {
    throw new Error("tensuraSaveBridge nao carregado antes de site.js.");
  }

  const CUTSCENE_STEPS = [
    { src: "media/start_anim_01.png", caption: "Rimuru desperta entre os cristais da Caverna do Selo..." },
    { src: "media/start_anim_02.png", caption: "Salto pela trilha ancestral rumo a superficie..." },
    { src: "media/start_anim_03.png", caption: "A Floresta de Jura aguarda alem da saida!" },
  ];

  const menuCard = document.getElementById("menu-card");
  const stageWrap = document.getElementById("stage-wrap");
  const canvasShell = document.getElementById("canvas-shell");
  const gameFrame = document.getElementById("game-frame");
  const startCutscene = document.getElementById("start-cutscene");
  const cutsceneFrame = document.getElementById("cutscene-frame");
  const cutsceneCaption = document.getElementById("cutscene-caption");
  const btnSkipIntro = document.getElementById("btn-skip-intro");
  const btnBackMenu = document.getElementById("btn-back-menu");
  const btnFullscreen = document.getElementById("btn-fullscreen");
  const btnMute = document.getElementById("btn-mute");
  const volumeSlider = document.getElementById("volume-slider");
  const volumeLabel = document.getElementById("volume-label");
  const loaderOverlay = document.getElementById("loader-overlay");
  const loaderBar = document.getElementById("loader-bar");
  const loaderStatus = document.getElementById("loader-status");
  const loaderPercent = document.getElementById("loader-percent");
  const btnContinue = document.getElementById("btn-continue");
  const btnPlay = document.getElementById("btn-play");
  const btnExport = document.getElementById("btn-export-save");
  const inputImport = document.getElementById("input-import-save");
  const saveStatus = document.getElementById("save-status");
  const rankingBody = document.getElementById("ranking-body");
  const rankingArc = document.getElementById("ranking-arc");
  const rankingStatus = document.getElementById("ranking-status");

  let rankingLoaded = false;
  let cutsceneTimer = 0;
  let cutsceneDone = false;
  let runtimeReady = false;
  let audioMuted = false;
  let audioVolume = 100;

  async function refreshContinueButton() {
    const exists = await bridge.hasLocalSave();
    btnContinue.disabled = !exists;
    saveStatus.textContent = exists
      ? "Save local detectado neste navegador."
      : "Nenhum save local ainda — clique em Iniciar Jogo.";
  }

  function renderRankingRows(items) {
    rankingBody.textContent = "";
    if (!items.length) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 6;
      cell.textContent = "Nenhum registro disponivel ainda.";
      row.appendChild(cell);
      rankingBody.appendChild(row);
      return;
    }
    items.forEach((item, idx) => {
      const row = document.createElement("tr");
      const values = [
        String(idx + 1),
        String(item.nickname || "Slime"),
        String(item.arco || "-"),
        `${Number(item.tempo_segundos || 0)}s`,
        String(item.magiaules || 0),
        String(item.nivel || 1),
      ];
      for (const value of values) {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.appendChild(cell);
      }
      rankingBody.appendChild(row);
    });
  }

  async function loadRankingOnDemand() {
    rankingStatus.textContent = "Consultando ranking...";
    const rankingResponse = await bridge.fetchRanking(rankingArc.value, 20);
    if (!rankingResponse.ok) {
      rankingStatus.textContent =
        "Ranking online sera conectado ao Neon Postgres no Estagio 5.";
      renderRankingRows([]);
      return;
    }
    rankingStatus.textContent = `Exibindo top ${rankingResponse.items.length} do arco selecionado.`;
    renderRankingRows(rankingResponse.items);
  }

  function pushAudioToFrame() {
    volumeLabel.textContent = `${audioMuted ? 0 : audioVolume}%`;
    btnMute.textContent = audioMuted ? "Som: Mudo" : "Som: Ativo";
    btnMute.setAttribute("aria-pressed", String(audioMuted));
    if (gameFrame.contentWindow) {
      try {
        gameFrame.contentWindow.postMessage(
          { type: "tensura:audio", volume: audioVolume / 100, muted: audioMuted },
          window.location.origin
        );
      } catch (err) {
        console.warn("pushAudioToFrame:", err);
      }
    }
  }

  function finishCutscene() {
    window.clearTimeout(cutsceneTimer);
    cutsceneDone = true;
    startCutscene.classList.add("hidden");
    cutsceneFrame.classList.remove("zooming");
    if (runtimeReady) {
      loaderOverlay.classList.add("hidden");
    }
  }

  function runStartCutscene() {
    const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduceMotion) {
      finishCutscene();
      return;
    }
    cutsceneDone = false;
    startCutscene.classList.remove("hidden");
    let stepIndex = 0;

    function advanceStep() {
      if (cutsceneDone) {
        return;
      }
      if (stepIndex >= CUTSCENE_STEPS.length) {
        finishCutscene();
        return;
      }
      const step = CUTSCENE_STEPS[stepIndex];
      cutsceneFrame.src = step.src;
      cutsceneFrame.classList.toggle("zooming", stepIndex === CUTSCENE_STEPS.length - 1);
      cutsceneCaption.textContent = step.caption;
      stepIndex += 1;
      cutsceneTimer = window.setTimeout(advanceStep, 850);
    }

    advanceStep();
  }

  function startGameFrame() {
    menuCard.classList.add("hidden");
    stageWrap.classList.remove("hidden");
    if (!runtimeReady) {
      loaderOverlay.classList.remove("hidden");
      loaderBar.style.width = "5%";
      loaderPercent.textContent = "5%";
      loaderStatus.textContent = "Carregando bundle WebAssembly...";
    }
    runStartCutscene();
    const currentSrc = gameFrame.getAttribute("src");
    if (!currentSrc || currentSrc === "about:blank") {
      gameFrame.setAttribute("src", "game.html");
    }
    gameFrame.focus();
  }

  function returnToMenu() {
    finishCutscene();
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
    stageWrap.classList.add("hidden");
    menuCard.classList.remove("hidden");
  }

  async function toggleFullscreen() {
    try {
      if (!document.fullscreenElement) {
        await canvasShell.requestFullscreen();
      } else {
        await document.exitFullscreen();
      }
    } catch (err) {
      console.warn("fullscreen:", err);
    }
  }

  function dispatchVirtualKey(type, btn) {
    const win = gameFrame.contentWindow;
    const doc = gameFrame.contentDocument;
    if (!win || !doc) {
      return;
    }
    const canvas = doc.getElementById("canvas");
    if (canvas && typeof canvas.focus === "function") {
      canvas.focus();
    }
    const key = btn.dataset.key || "";
    const code = btn.dataset.code || "";
    const keyCode = Number(btn.dataset.keycode || "0");
    // Emscripten SDL2 still inspects legacy keyCode/which alongside key/code on synthetic events.
    const evt = new KeyboardEvent(type, { key, code, keyCode, which: keyCode, bubbles: true, cancelable: true });
    (canvas || doc).dispatchEvent(evt);
    win.dispatchEvent(new KeyboardEvent(type, { key, code, keyCode, which: keyCode }));
  }

  function bindTouchControls() {
    document.querySelectorAll(".touch-btn").forEach((btn) => {
      const press = (ev) => {
        ev.preventDefault();
        btn.classList.add("active");
        dispatchVirtualKey("keydown", btn);
      };
      const release = (ev) => {
        ev.preventDefault();
        btn.classList.remove("active");
        dispatchVirtualKey("keyup", btn);
      };
      btn.addEventListener("pointerdown", press);
      btn.addEventListener("pointerup", release);
      btn.addEventListener("pointercancel", release);
      btn.addEventListener("pointerleave", release);
    });
  }

  function bindTabs() {
    const tabButtons = document.querySelectorAll(".tab-btn");
    const panels = document.querySelectorAll(".tab-panel");
    tabButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        tabButtons.forEach((b) => b.classList.toggle("active", b === btn));
        panels.forEach((p) => p.classList.toggle("active", p.id === `tab-${target}`));
        if (target === "ranking" && !rankingLoaded) {
          rankingLoaded = true;
          loadRankingOnDemand();
        }
      });
    });
  }

  window.addEventListener("message", (event) => {
    if (!event.origin || event.origin === "null" || event.origin !== window.location.origin) {
      return;
    }
    if (!gameFrame.contentWindow || event.source !== gameFrame.contentWindow) {
      return;
    }
    const bridgeMessage = event.data;
    if (!bridgeMessage || typeof bridgeMessage !== "object") {
      return;
    }
    if (bridgeMessage.type === "tensura:progress") {
      const rawMax = Number(bridgeMessage.max);
      const rawVal = Number(bridgeMessage.value);
      const max = Number.isFinite(rawMax) && rawMax > 0 ? rawMax : 100;
      const val = Number.isFinite(rawVal) ? rawVal : 0;
      const pct = Math.round((Math.max(0, Math.min(max, val)) / max) * 100);
      loaderBar.style.width = `${pct}%`;
      loaderPercent.textContent = `${pct}%`;
      if (bridgeMessage.status) {
        loaderStatus.textContent = String(bridgeMessage.status);
      }
    } else if (bridgeMessage.type === "tensura:ready") {
      runtimeReady = true;
      loaderBar.style.width = "100%";
      loaderPercent.textContent = "100%";
      pushAudioToFrame();
      if (cutsceneDone) {
        loaderOverlay.classList.add("hidden");
      }
    }
  });

  window.tensuraApi = {
    requestStoragePersistence: bridge.requestStoragePersistence,
    hasLocalSave: bridge.hasLocalSave,
    exportSavesJson: bridge.exportSavesJson,
    importSavesJson: (file) => bridge.importSavesJson(file, gameFrame),
    fetchRanking: bridge.fetchRanking,
    setAudio: (vol, muted) => {
      audioVolume = Math.max(0, Math.min(100, Math.round(Number(vol) || 0)));
      audioMuted = Boolean(muted);
      volumeSlider.value = String(audioVolume);
      pushAudioToFrame();
    },
  };

  btnPlay.addEventListener("click", startGameFrame);
  btnContinue.addEventListener("click", startGameFrame);
  btnSkipIntro.addEventListener("click", finishCutscene);
  btnBackMenu.addEventListener("click", returnToMenu);
  btnFullscreen.addEventListener("click", toggleFullscreen);
  document.addEventListener("fullscreenchange", () => {
    btnFullscreen.textContent = document.fullscreenElement ? "Sair Tela Cheia" : "Tela Cheia";
  });
  btnMute.addEventListener("click", () => {
    audioMuted = !audioMuted;
    pushAudioToFrame();
  });
  volumeSlider.addEventListener("input", () => {
    audioVolume = Number(volumeSlider.value || 0);
    if (audioVolume > 0 && audioMuted) {
      audioMuted = false;
    }
    pushAudioToFrame();
  });
  btnExport.addEventListener("click", () => {
    bridge
      .exportSavesJson()
      .then((res) => {
        saveStatus.textContent = res.exported
          ? `Backup de save exportado (${res.count} arquivo(s)).`
          : "Nenhum save local encontrado para exportar.";
      })
      .catch((err) => {
        saveStatus.textContent = `Erro ao exportar: ${err.message}`;
      });
  });
  inputImport.addEventListener("change", (ev) => {
    const file = ev.target.files && ev.target.files[0];
    bridge
      .importSavesJson(file, gameFrame)
      .then(async (res) => {
        if (!res.imported) {
          return;
        }
        await refreshContinueButton();
        saveStatus.textContent = `Save importado (${res.count} arquivo(s)).`;
      })
      .catch((err) => {
        saveStatus.textContent = `Erro ao importar: ${err.message}`;
      })
      .finally(() => {
        inputImport.value = "";
      });
  });
  rankingArc.addEventListener("change", loadRankingOnDemand);

  bindTabs();
  bindTouchControls();
  refreshContinueButton();
})();
