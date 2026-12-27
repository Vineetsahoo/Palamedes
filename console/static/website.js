/* Scroll-velocity physics, artboard scaling (1440x900, or 780x1400 on phones), wireframe & hyperframe lab */
(() => {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const stages = [...document.querySelectorAll(".scene-stage")];
  const railLinks = [...document.querySelectorAll(".scene-rail a")];

  // Scale each artboard to the screen. website.css lays the scenes out again for phones.
  const phone = window.matchMedia("(max-width: 760px)");
  function fitArtboards() {
    const [boardWidth, boardHeight] = phone.matches ? [780, 1400] : [1440, 900];
    for (const stage of stages) {
      const canvas = stage.querySelector(".scene-canvas");
      if (!canvas) continue;
      const vw = stage.clientWidth || window.innerWidth;
      const scale = vw / boardWidth;
      canvas.style.transform = `scale(${scale})`;
      stage.style.height = `${Math.max(240, Math.round(boardHeight * scale))}px`;
      stage.style.minHeight = "0";
    }
  }

  fitArtboards();
  window.addEventListener("resize", fitArtboards);

  // Play a scene's movement once enough of it is on the screen
  const player = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) entry.target.classList.add("is-active");
      }
    },
    { threshold: 0.38 }
  );

  // Mark the scene that crosses a line just above the middle of the screen in the bottom rail
  const marker = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        for (const link of railLinks) {
          if (link.getAttribute("href") !== `#${entry.target.id}`) {
            link.removeAttribute("aria-current");
            continue;
          }
          link.setAttribute("aria-current", "true");
          const rail = link.parentElement;
          rail.scrollTo({ left: link.offsetLeft - (rail.clientWidth - link.offsetWidth) / 2 });
        }
      }
    },
    { rootMargin: "-40% 0px -60% 0px" }
  );

  for (const st of stages) {
    player.observe(st);
    marker.observe(st);
  }
  const labEl = document.getElementById("wireframe");
  if (labEl) marker.observe(labEl);

  // Scroll-velocity & multi-layer parallax ticker (0.2, 0.4, 0.6, 1.0, 1.6)
  if (!reducedMotion) {
    let lastY = window.scrollY;
    let smoothedVel = 0;
    let settleTimer = null;

    function tick() {
      const curY = window.scrollY;
      const rawDelta = curY - lastY;
      lastY = curY;

      const instant = Math.min(1, Math.abs(rawDelta) / 48);
      smoothedVel = smoothedVel * 0.86 + instant * 0.14;
      const dir = rawDelta >= 0 ? 1 : -1;

      // Quantized 3-step blur for scene 2 coins (avoid per-frame blur recomputation cost)
      const blurStep = smoothedVel > 0.65 ? 9 : smoothedVel > 0.25 ? 4 : 0;

      for (const stage of stages) {
        const rect = stage.getBoundingClientRect();
        if (rect.bottom < -120 || rect.top > window.innerHeight + 120) continue;

        const progress = (window.innerHeight * 0.5 - (rect.top + rect.height * 0.5)) / window.innerHeight;
        const offset = Math.max(-1, Math.min(1, progress)) * 75;

        stage.style.setProperty("--p1", `${(offset * 0.2).toFixed(1)}px`);
        stage.style.setProperty("--p2", `${(offset * 0.4).toFixed(1)}px`);
        stage.style.setProperty("--p3", `${(offset * 0.6).toFixed(1)}px`);
        stage.style.setProperty("--p4", `${(offset * 1.0).toFixed(1)}px`);
        stage.style.setProperty("--p5", `${(offset * 1.6).toFixed(1)}px`);

        // Scene 4 (Stop the clock): scroll speed has no effect on the frozen clock hand
        if (stage.id !== "scene-04") {
          const leanDeg = (dir * smoothedVel * 6).toFixed(2);
          stage.style.setProperty("--lean", `${leanDeg}deg`);
        }

        // Scene 2 coins: spin up to 6x faster with velocity
        if (stage.id === "scene-02") {
          const spinOffset = (curY * 0.18 + smoothedVel * 90) % 360;
          stage.querySelectorAll(".coin-spin").forEach((coin, idx) => {
            const baseRot = Number(coin.dataset.rot || 0);
            const baseScale = Number(coin.dataset.sx || 1);
            const dirMul = idx % 2 === 0 ? 1 : -1;
            coin.style.transform = `rotate(${(baseRot + spinOffset * dirMul * 0.35).toFixed(1)}deg) scaleX(${baseScale})`;
            if (coin.dataset.blurrable === "1") {
              coin.style.filter = blurStep > 0 ? `blur(${blurStep}px) brightness(.92)` : "drop-shadow(26px 34px 26px rgba(0,0,0,.42))";
            }
          });
        }

        // Scene 6 parcels tumble faster down stairs with scroll velocity
        if (stage.id === "scene-06") {
          stage.querySelectorAll(".parcel-tumble").forEach((box, idx) => {
            const baseRot = Number(box.dataset.rot || 0);
            const tumble = offset * (0.4 + idx * 0.12);
            box.style.transform = `translate3d(${(tumble * -0.3).toFixed(1)}px, ${(tumble * 0.7).toFixed(1)}px, 0) rotate(${(baseRot + tumble * 0.4).toFixed(1)}deg)`;
          });
        }

        // Scene 9 film strip runs backwards
        if (stage.id === "scene-09") {
          const strip = stage.querySelector(".film-rewind");
          if (strip) {
            strip.style.transform = `translate3d(${(-offset * 1.4).toFixed(1)}px, 0, 0) rotate(-4deg)`;
          }
        }
      }

      if (smoothedVel > 0.02) {
        clearTimeout(settleTimer);
        settleTimer = setTimeout(() => {
          for (const st of stages) st.style.setProperty("--lean", "0deg");
        }, 700);
      }

      requestAnimationFrame(tick);
    }

    requestAnimationFrame(tick);
  }

  // ---- Interactive Wireframe Inspector ----
  const wfTitle = document.getElementById("wf-detail-title");
  const wfRole = document.getElementById("wf-detail-role");
  const wfHealth = document.getElementById("wf-detail-health");
  const wfFail = document.getElementById("wf-detail-fail");
  const wfButtons = [...document.querySelectorAll(".wf-node")];

  wfButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      wfButtons.forEach((b) => b.setAttribute("aria-pressed", "false"));
      btn.setAttribute("aria-pressed", "true");
      wfTitle.textContent = btn.dataset.name;
      wfRole.textContent = btn.dataset.role;
      wfHealth.textContent = `Health signal: ${btn.dataset.health}`;
      wfFail.textContent = `If it fails: ${btn.dataset.fail}`;
    });
  });

  // ---- Interactive 13-Step Hyperframe Scrubber ----
  const hfSteps = [...document.querySelectorAll(".hf-step")];
  const hfTitle = document.getElementById("hf-detail-title");
  const hfText = document.getElementById("hf-detail-text");
  const hfCheck = document.getElementById("hf-detail-check");

  hfSteps.forEach((btn) => {
    btn.addEventListener("click", () => {
      hfSteps.forEach((b) => b.setAttribute("aria-pressed", "false"));
      btn.setAttribute("aria-pressed", "true");
      hfTitle.textContent = btn.dataset.step;
      hfText.textContent = btn.dataset.what;
      hfCheck.textContent = `Proof: ${btn.dataset.check}`;
    });
  });

  // ---- Live Interactive Incident Simulator ----
  const labForm = document.getElementById("lab-sim-form");
  const labOut = document.getElementById("lab-sim-result");

  // The public website has no server behind it, so it reads recorded answers from a file.
  async function showRecorded(url) {
    const type = document.getElementById("lab-type").value;
    const level = document.getElementById("lab-sev").value;
    let result;
    try {
      const resp = await fetch(url);
      if (!resp.ok) throw new Error(String(resp.status));
      result = (await resp.json()).results[`${type}-${level}`];
    } catch {
      labOut.textContent = "The recorded results did not load. Check your connection and try again.";
      return;
    }
    const verdict = document.createElement("strong");
    verdict.textContent = `${result.verdict} (${result.priority})`;
    const list = document.createElement("ul");
    for (const line of result.lines) {
      const item = document.createElement("li");
      item.textContent = line;
      list.append(item);
    }
    labOut.replaceChildren(verdict, list);
  }

  labForm?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (labForm.dataset.results) return showRecorded(labForm.dataset.results);
    labOut.textContent = "Running injector -> validator -> scorer -> SAMM -> classifier...";
    const runButton = labForm.querySelector('button[type="submit"]');
    runButton.disabled = true;
    let data;
    try {
      const resp = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          incident_type: document.getElementById("lab-type").value,
          severity: document.getElementById("lab-sev").value,
          seed: Number(document.getElementById("lab-seed").value || 7),
          es_down: document.getElementById("lab-es").checked,
        }),
      });
      if (!resp.ok) {
        labOut.textContent = "Simulation failed. Check the recipe and the seed.";
        return;
      }
      data = await resp.json();
    } catch {
      labOut.textContent = "The console did not answer. Try again.";
      return;
    } finally {
      runButton.disabled = false;
    }
    labOut.replaceChildren();
    const h = document.createElement("strong");
    h.textContent = `${data.verdict_display} (${data.priority})`;
    const p = document.createElement("p");
    p.style.margin = "8px 0";
    p.textContent = data.summary;
    const links = document.createElement("div");
    links.style.display = "flex";
    links.style.gap = "12px";
    links.style.flexWrap = "wrap";
    const a1 = document.createElement("a");
    a1.href = data.console_url;
    a1.className = "btn btn-main";
    a1.textContent = "Open in Console";
    links.append(a1);
    if (data.repair_url) {
      const a2 = document.createElement("a");
      a2.href = data.repair_url;
      a2.className = "btn btn-replay";
      a2.textContent = "Inspect Replay Gate";
      links.append(a2);
    }
    labOut.append(h, p, links);
  });
})();
