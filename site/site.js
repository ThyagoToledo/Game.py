(function () {
  "use strict";

  const bridge = window.tensuraSaveBridge;
  if (!bridge) {
    throw new Error("tensuraSaveBridge nao carregado antes de site.js.");
  }

  const menuCard = document.getElementById("menu-card");
  const stageWrap = document.getElementById("stage-wrap");
  const gameFrame = document.getElementById("game-frame");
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

  function startGameFrame() {
    menuCard.classList.add("hidden");
    stageWrap.classList.remove("hidden");
    loaderOverlay.classList.remove("hidden");
    loaderBar.style.width = "5%";
    loaderPercent.textContent = "5%";
    loaderStatus.textContent = "Carregando bundle WebAssembly...";
    const currentSrc = gameFrame.getAttribute("src");
    if (!currentSrc || currentSrc === "about:blank") {
      gameFrame.setAttribute("src", "game.html");
    }
    gameFrame.focus();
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
    const evt = new KeyboardEvent(type, {
      key,
      code,
      keyCode,
      which: keyCode,
      bubbles: true,
      cancelable: true,
    });
    (canvas || doc).dispatchEvent(evt);
    win.dispatchEvent(new KeyboardEvent(type, { key, code, keyCode, which: keyCode }));
  }

  function bindTouchControls() {
    const touchButtons = document.querySelectorAll(".touch-btn");
    touchButtons.forEach((btn) => {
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
      const clampedProgress = Math.max(0, Math.min(max, val));
      const pct = Math.round((clampedProgress / max) * 100);
      loaderBar.style.width = `${pct}%`;
      loaderPercent.textContent = `${pct}%`;
      if (bridgeMessage.status) {
        loaderStatus.textContent = String(bridgeMessage.status);
      }
    } else if (bridgeMessage.type === "tensura:ready") {
      loaderBar.style.width = "100%";
      loaderPercent.textContent = "100%";
      loaderOverlay.classList.add("hidden");
    }
  });

  window.tensuraApi = {
    requestStoragePersistence: bridge.requestStoragePersistence,
    hasLocalSave: bridge.hasLocalSave,
    exportSavesJson: bridge.exportSavesJson,
    importSavesJson: (file) => bridge.importSavesJson(file, gameFrame),
    fetchRanking: bridge.fetchRanking,
  };

  btnPlay.addEventListener("click", startGameFrame);
  btnContinue.addEventListener("click", startGameFrame);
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
