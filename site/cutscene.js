"use strict";

(function () {
    const REDUCED_MOTION = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const CUTSCENE_TOTAL_MS = 3550;
    const CUTSCENE_BEATS = [
        { delay: 0, layer: 0, bloom: false, caption: "Despertando nas profundezas da Caverna do Selo..." },
        { delay: 700, layer: 1, bloom: false, caption: "Rimuru abre os olhos entre os cristais azuis..." },
        { delay: 1650, layer: 2, bloom: false, caption: "Saltando pelas escadas rumo a superficie..." },
        { delay: 2600, layer: 3, bloom: true, caption: "A Floresta de Jura aguarda alem do selo!" },
    ];

    let cutsceneTimers = [];

    function clearCutsceneTimers() {
        while (cutsceneTimers.length) {
            window.clearTimeout(cutsceneTimers.pop());
        }
    }

    function setCutsceneLayer(activeIdx, bloomLit, captionText) {
        for (let i = 0; i < CUTSCENE_BEATS.length; i += 1) {
            const layer = document.getElementById("cutscene-layer-" + i);
            if (layer) {
                layer.classList.toggle("is-active", i <= activeIdx);
            }
        }
        const bloomEl = document.getElementById("cutscene-bloom");
        if (bloomEl) {
            bloomEl.classList.toggle("is-lit", bloomLit);
        }
        const capEl = document.getElementById("cutscene-caption");
        if (capEl && captionText) {
            capEl.textContent = captionText;
        }
    }

    window.tensuraCutscene = {
        stop: function () {
            clearCutsceneTimers();
            const wrap = document.getElementById("start-cutscene");
            if (wrap) {
                wrap.classList.add("hidden");
                wrap.classList.remove("is-panning");
            }
            setCutsceneLayer(0, false, CUTSCENE_BEATS[0].caption);
        },
        play: function (onDone) {
            clearCutsceneTimers();
            const wrap = document.getElementById("start-cutscene");
            if (!wrap || REDUCED_MOTION) {
                if (typeof onDone === "function") {
                    onDone();
                }
                return;
            }
            setCutsceneLayer(0, false, CUTSCENE_BEATS[0].caption);
            wrap.classList.remove("hidden", "is-panning");
            window.requestAnimationFrame(function () {
                wrap.classList.add("is-panning");
            });
            CUTSCENE_BEATS.forEach(function (beat) {
                cutsceneTimers.push(window.setTimeout(function () {
                    setCutsceneLayer(beat.layer, beat.bloom, beat.caption);
                }, beat.delay));
            });
            cutsceneTimers.push(window.setTimeout(function () {
                window.tensuraCutscene.stop();
                if (typeof onDone === "function") {
                    onDone();
                }
            }, CUTSCENE_TOTAL_MS));
        },
    };
})();
