"use strict";

(function () {
    const REDUCED_MOTION = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const SAFE_MEDIA_PATH_RE = /^media\/[A-Za-z0-9_.-]+\.png$/;
    const SAGE_TIPS = [
        "Analise: Caverna do Selo e galeria de Veldora prontas para exploracao.",
        "Habilidade Unica [Grande Sabio]: progresso salvo automaticamente no IndexedDB.",
        "Controle rapido: WASD ou Setas movem; E/Enter interagem com cristais e ervas.",
        "Dica: clique no Rimuru para liberar um pulso de magicules!",
    ];
    const COLORS = ["#38bdf8", "#7dd3fc", "#22d3ee", "#fbbf24", "#a5f3fc"];
    const CUTSCENE_BEATS = [
        { delay: 0, layer: 0, bloom: false, caption: "Despertando nas profundezas da Caverna do Selo..." },
        { delay: 700, layer: 1, bloom: false, caption: "Rimuru abre os olhos entre os cristais azuis..." },
        { delay: 1650, layer: 2, bloom: false, caption: "Saltando pelas escadas rumo a superficie..." },
        { delay: 2600, layer: 3, bloom: true, caption: "A Floresta de Jura aguarda alem do selo!" },
    ];

    let canvas = null;
    let ctx = null;
    let motes = [];
    let bursts = [];
    let pointer = { x: -999, y: -999, active: false };
    let rafId = 0;
    let tipIndex = 0;
    let tipTimer = 0;
    let spriteNodes = [];
    let spriteAccum = 0;
    let lastTs = 0;
    let cutsceneTimers = [];

    const slime = {
        el: null,
        stage: null,
        x: 24,
        vx: 46,
        dir: 1,
        hopPhase: 0,
        boost: 0,
    };

    function makeMote(width, height, randomY) {
        return {
            x: Math.random() * width,
            y: randomY ? Math.random() * height : height + Math.random() * 24,
            vy: -(10 + Math.random() * 24),
            vx: (Math.random() - 0.5) * 10,
            size: Math.random() < 0.35 ? 3 : 2,
            alpha: 0.25 + Math.random() * 0.65,
            color: COLORS[Math.floor(Math.random() * COLORS.length)],
            drift: Math.random() * Math.PI * 2,
        };
    }

    function spawnBurst(x, y, count) {
        if (REDUCED_MOTION) {
            return;
        }
        for (let i = 0; i < count; i += 1) {
            const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.4;
            const speed = 42 + Math.random() * 90;
            bursts.push({
                x: x,
                y: y,
                vx: Math.cos(angle) * speed,
                vy: Math.sin(angle) * speed - 18,
                life: 0.45 + Math.random() * 0.35,
                maxLife: 0.8,
                size: Math.random() < 0.5 ? 3 : 4,
                color: i % 4 === 0 ? "#fbbf24" : "#38bdf8",
            });
        }
    }

    function resizeCanvas() {
        if (!canvas) {
            return;
        }
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        const w = window.innerWidth;
        const h = window.innerHeight;
        canvas.width = Math.floor(w * dpr);
        canvas.height = Math.floor(h * dpr);
        canvas.style.width = w + "px";
        canvas.style.height = h + "px";
        if (ctx) {
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
        if (motes.length === 0) {
            const target = Math.min(54, Math.max(24, Math.floor((w * h) / 26000)));
            for (let i = 0; i < target; i += 1) {
                motes.push(makeMote(w, h, true));
            }
        }
    }

    function isGamePlaying() {
        const stageWrap = document.getElementById("stage-wrap");
        return Boolean(stageWrap && !stageWrap.classList.contains("hidden"));
    }

    function updateSprites(dt) {
        spriteAccum += dt;
        if (spriteAccum < 0.19) {
            return;
        }
        spriteAccum = 0;
        for (let i = 0; i < spriteNodes.length; i += 1) {
            const item = spriteNodes[i];
            item.idx = (item.idx + 1) % item.frames.length;
            item.el.src = item.frames[item.idx];
        }
    }

    function updateSlimeCompanion(dt) {
        if (!slime.el || !slime.stage || REDUCED_MOTION) {
            return;
        }
        const width = slime.stage.clientWidth;
        if (width < 80) {
            return;
        }
        const maxBound = Math.max(48, width - 48);
        const speedMult = slime.boost > 0 ? 2.1 : 1.0;
        slime.boost = Math.max(0, slime.boost - dt);
        slime.x += slime.vx * speedMult * dt;
        if (slime.x >= maxBound) {
            slime.x = maxBound;
            slime.vx = -Math.abs(slime.vx);
            slime.dir = -1;
        } else if (slime.x <= 8) {
            slime.x = 8;
            slime.vx = Math.abs(slime.vx);
            slime.dir = 1;
        }

        slime.hopPhase += dt * (slime.boost > 0 ? 11.5 : 5.6);
        const wave = Math.sin(slime.hopPhase);
        const hopHeight = Math.max(0, wave) * (slime.boost > 0 ? 12 : 6);
        const squashX = wave < 0 ? 1.1 : 0.94;
        const squashY = wave < 0 ? 0.88 : 1.08;
        slime.el.style.transform =
            "translate3d(" + slime.x.toFixed(1) + "px, " + (-hopHeight).toFixed(1) + "px, 0) " +
            "scale(" + (slime.dir * squashX).toFixed(3) + ", " + squashY.toFixed(3) + ")";
    }

    function drawParticles(dt) {
        if (!ctx || !canvas) {
            return;
        }
        const w = window.innerWidth;
        const h = window.innerHeight;
        ctx.clearRect(0, 0, w, h);

        for (let i = 0; i < motes.length; i += 1) {
            const m = motes[i];
            if (!REDUCED_MOTION) {
                m.drift += dt * 1.4;
                m.x += (m.vx + Math.sin(m.drift) * 6) * dt;
                m.y += m.vy * dt;
                if (pointer.active) {
                    const dx = pointer.x - m.x;
                    const dy = pointer.y - m.y;
                    const dist = Math.hypot(dx, dy);
                    if (dist > 12 && dist < 140) {
                        m.x += (dx / dist) * 14 * dt;
                    }
                }
                if (m.y < -12 || m.x < -12 || m.x > w + 12) {
                    motes[i] = makeMote(w, h, false);
                }
            }
            ctx.globalAlpha = m.alpha;
            ctx.fillStyle = m.color;
            ctx.fillRect(Math.round(m.x), Math.round(m.y), m.size, m.size);
        }

        for (let i = bursts.length - 1; i >= 0; i -= 1) {
            const b = bursts[i];
            b.life -= dt;
            if (b.life <= 0) {
                bursts.splice(i, 1);
                continue;
            }
            b.x += b.vx * dt;
            b.y += b.vy * dt;
            b.vy += 120 * dt;
            ctx.globalAlpha = Math.max(0, b.life / b.maxLife);
            ctx.fillStyle = b.color;
            ctx.fillRect(Math.round(b.x), Math.round(b.y), b.size, b.size);
        }
        ctx.globalAlpha = 1;
    }

    function cycleSageTip(dt) {
        const tipEl = document.getElementById("sage-tip");
        if (!tipEl) {
            return;
        }
        tipTimer += dt;
        if (tipTimer < 6.5) {
            return;
        }
        tipTimer = 0;
        tipIndex = (tipIndex + 1) % SAGE_TIPS.length;
        tipEl.textContent = SAGE_TIPS[tipIndex];
    }

    function clearCutsceneTimers() {
        while (cutsceneTimers.length) { window.clearTimeout(cutsceneTimers.pop()); }
    }

    function setCutsceneLayer(activeIdx, bloomLit, captionText) {
        for (let i = 0; i < 4; i += 1) {
            const layer = document.getElementById("cutscene-layer-" + i);
            if (layer) { layer.classList.toggle("is-active", i <= activeIdx); }
        }
        const bloomEl = document.getElementById("cutscene-bloom");
        if (bloomEl) { bloomEl.classList.toggle("is-lit", bloomLit); }
        const capEl = document.getElementById("cutscene-caption");
        if (capEl && captionText) { capEl.textContent = captionText; }
    }

    window.tensuraCutscene = {
        stop: function () {
            clearCutsceneTimers();
            const wrap = document.getElementById("start-cutscene");
            if (wrap) { wrap.classList.add("hidden"); wrap.classList.remove("is-panning"); }
            setCutsceneLayer(0, false, CUTSCENE_BEATS[0].caption);
        },
        play: function (onDone) {
            clearCutsceneTimers();
            const wrap = document.getElementById("start-cutscene");
            if (!wrap || REDUCED_MOTION) {
                if (typeof onDone === "function") { onDone(); }
                return;
            }
            setCutsceneLayer(0, false, CUTSCENE_BEATS[0].caption);
            wrap.classList.remove("hidden", "is-panning");
            window.requestAnimationFrame(function () { wrap.classList.add("is-panning"); });
            CUTSCENE_BEATS.forEach(function (beat) {
                cutsceneTimers.push(window.setTimeout(function () {
                    setCutsceneLayer(beat.layer, beat.bloom, beat.caption);
                }, beat.delay));
            });
            cutsceneTimers.push(window.setTimeout(function () {
                window.tensuraCutscene.stop();
                if (typeof onDone === "function") { onDone(); }
            }, 3550));
        },
    };

    function tick(ts) {
        if (!lastTs) {
            lastTs = ts;
        }
        const dt = Math.min(0.05, Math.max(0.001, (ts - lastTs) / 1000));
        lastTs = ts;

        if (!document.hidden && !isGamePlaying()) {
            updateSprites(dt);
            updateSlimeCompanion(dt);
            drawParticles(dt);
            cycleSageTip(dt);
        }
        if (!REDUCED_MOTION) {
            rafId = window.requestAnimationFrame(tick);
        }
    }

    function collectSpriteNodes() {
        const nodes = document.querySelectorAll("[data-sprite-frames]");
        spriteNodes = [];
        for (let i = 0; i < nodes.length; i += 1) {
            const raw = nodes[i].getAttribute("data-sprite-frames") || "";
            const frames = raw.split(",").map(function (item) {
                return item.trim();
            }).filter(function (item) {
                return SAFE_MEDIA_PATH_RE.test(item);
            });
            if (frames.length > 1) {
                spriteNodes.push({ el: nodes[i], frames: frames, idx: i % frames.length });
            }
        }
    }

    function init() {
        canvas = document.getElementById("magicule-canvas");
        ctx = canvas ? canvas.getContext("2d") : null;
        slime.el = document.getElementById("rimuru-walker");
        slime.stage = document.getElementById("slime-patrol");

        collectSpriteNodes();
        resizeCanvas();
        window.addEventListener("resize", resizeCanvas);

        window.addEventListener("pointermove", function (event) {
            pointer.x = event.clientX;
            pointer.y = event.clientY;
            pointer.active = true;
        });

        if (slime.el) {
            slime.el.addEventListener("click", function (event) {
                slime.boost = 1.1;
                slime.dir = slime.vx >= 0 ? 1 : -1;
                spawnBurst(event.clientX, event.clientY, 16);
            });
        }

        const primaryBtn = document.getElementById("btn-play");
        if (primaryBtn) {
            primaryBtn.addEventListener("mouseenter", function () {
                const rect = primaryBtn.getBoundingClientRect();
                spawnBurst(rect.left + rect.width * 0.5, rect.top + 8, 8);
            });
        }

        drawParticles(0.016);
        if (!REDUCED_MOTION && !rafId) {
            rafId = window.requestAnimationFrame(tick);
        }
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
