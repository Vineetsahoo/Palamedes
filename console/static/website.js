/* The case study page: scales the four scenes, runs the worked example, the seal and the key demo. */
(() => {
  document.documentElement.classList.add("js");
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const phone = window.matchMedia("(max-width: 760px)");
  const token = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const stages = [...document.querySelectorAll(".scene-stage")];

  // Scenes are drawn on a fixed board and scaled to the screen. Phones use a taller board.
  function fitScenes() {
    const [width, height] = phone.matches ? [780, 1400] : [1440, 900];
    for (const stage of stages) {
      const scale = stage.clientWidth / width;
      stage.querySelector(".scene-canvas").style.transform = `scale(${scale})`;
      stage.style.height = `${Math.round(height * scale)}px`;
      stage.style.minHeight = "0";
    }
  }
  fitScenes();
  window.addEventListener("resize", fitScenes);

  const player = new IntersectionObserver(
    (entries) => entries.forEach((e) => e.isIntersecting && e.target.classList.add("is-active")),
    { threshold: 0.38 }
  );
  stages.forEach((stage) => player.observe(stage));

  // Layers slide a little with the scroll, and only while a scene is on the screen.
  if (!calm.matches) {
    let waiting = false;
    const slide = () => {
      waiting = false;
      for (const stage of stages) {
        const box = stage.getBoundingClientRect();
        if (box.bottom < 0 || box.top > innerHeight) continue;
        const place = (innerHeight / 2 - (box.top + box.height / 2)) / innerHeight;
        const offset = Math.max(-1, Math.min(1, place)) * 75;
        [0.2, 0.4, 0.6, 1, 1.6].forEach((speed, i) =>
          stage.style.setProperty(`--p${i + 1}`, `${(offset * speed).toFixed(1)}px`)
        );
      }
    };
    window.addEventListener("scroll", () => {
      if (!waiting) requestAnimationFrame(slide);
      waiting = true;
    }, { passive: true });
  }

  document.querySelectorAll(".dial, .live").forEach((el) => (el.hidden = false));
  const byId = (id) => document.getElementById(id);

  /* Worked example */
  const dial = document.querySelector(".dial");
  const attack = Number(dial.dataset.attack);
  const limit = Number(dial.dataset.limit);
  const most = Number(dial.dataset.most);
  const section = byId("hidden");
  const canvas = byId("dots");
  const pen = canvas.getContext("2d");
  const noise = byId("noise");
  const look = byId("look");

  // A fixed list of made-up order numbers, so the picture is the same on every visit.
  let state = 7;
  const next = () => (state = (state * 48271) % 2147483647) / 2147483647;
  const dots = Array.from({ length: attack + most }, (_, i) => ({
    real: i < attack, rank: next(), x: 450, y: 450, tx: 450, ty: 450, seen: i < attack ? 1 : 0, show: 0,
  }));
  const order = [...dots].sort((a, b) => a.rank - b.rank);

  function place() {
    const looked = look.getAttribute("aria-pressed") === "true";
    const count = Number(noise.value);
    let spot = 0;
    const total = attack + (looked ? 0 : count);
    const step = Math.min(27, 425 / Math.sqrt(total));
    const added = new Set(dots.slice(attack, attack + count));
    for (const dot of order) {
      dot.show = dot.real || (added.has(dot) && !looked) ? 1 : 0;
      if (dot.show) {
        const r = step * Math.sqrt(spot + 0.5);
        const angle = spot * 2.399963;
        dot.tx = 450 + r * Math.cos(angle);
        dot.ty = 450 + r * Math.sin(angle);
        spot += 1;
      } else if (looked && added.has(dot)) {
        dot.ty = 980; // false alerts fall away
      }
    }
    place.size = Math.max(6, step * 0.72);
  }

  let frame = 0;
  function draw() {
    const looked = section.classList.contains("looked");
    const colours = looked ? [token("--bone"), token("--blue-deep")] : [token("--red"), token("--ink")];
    pen.clearRect(0, 0, 900, 900);
    let moving = false;
    const ease = calm.matches ? 1 : 0.14;
    for (const dot of order) {
      dot.x += (dot.tx - dot.x) * ease;
      dot.y += (dot.ty - dot.y) * ease;
      dot.seen += (dot.show - dot.seen) * ease;
      if (Math.abs(dot.tx - dot.x) + Math.abs(dot.ty - dot.y) > 0.5 || Math.abs(dot.show - dot.seen) > 0.02) moving = true;
      if (dot.seen < 0.02) continue;
      pen.globalAlpha = dot.seen;
      pen.fillStyle = dot.real ? colours[0] : colours[1];
      pen.beginPath();
      pen.arc(dot.x, dot.y, place.size, 0, 7);
      pen.fill();
    }
    frame = moving ? requestAnimationFrame(draw) : 0;
  }

  function show() {
    const looked = look.getAttribute("aria-pressed") === "true";
    const count = Number(noise.value);
    // One account sits in every attack alert, and no false alert repeats an account.
    // tests/unit/test_public_site.py checks this against the numbers from the Python code.
    const share = looked ? Number(dial.dataset.left) : attack / (attack + count);
    const missed = !looked && share < limit;
    section.classList.toggle("looked", looked);
    byId("noise-count").textContent = String(count);
    byId("share").textContent = `${Math.round(share * 100)}%`;
    byId("share-label").textContent = looked
      ? `of what is left. Chance alone gives ${Math.round(Number(dial.dataset.chance) * 100)}%`
      : "of all alerts touch the same ten accounts";
    const verdict = byId("verdict");
    const text = missed
      ? "Palamedes says: bad release. The attack is missed"
      : looked && count > 0 ? "Palamedes says: bad release and possible attack"
      : "Palamedes says: attack";
    if (verdict.textContent !== text) verdict.textContent = text;
    verdict.classList.toggle("missed", missed);
    look.textContent = looked ? "Bring the false alerts back" : "Look twice";
    place();
    if (!frame) frame = requestAnimationFrame(draw);
  }
  noise.addEventListener("input", () => {
    look.setAttribute("aria-pressed", "false");
    show();
  });
  look.addEventListener("click", () => {
    look.setAttribute("aria-pressed", String(look.getAttribute("aria-pressed") !== "true"));
    show();
  });
  show();

  /* The seal: a real fingerprint of the text in the box */
  const record = byId("record");
  const original = record.value;
  const fingerprint = async (text) => {
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
  };
  async function check() {
    const text = record.value;
    const [sealed, now] = await Promise.all([fingerprint(original), fingerprint(text)]);
    if (text !== record.value) return; // a newer check is on its way
    const seal = byId("seal");
    const words = sealed === now ? "Seal intact" : "Seal broken. This record was changed";
    if (seal.textContent !== words) seal.textContent = words;
    seal.classList.toggle("broken", sealed !== now);
    byId("print").textContent = now;
  }
  record.addEventListener("input", check);
  byId("restore").addEventListener("click", () => {
    record.value = original;
    check();
  });
  check();

  /* Which forgeries pass when methods break. The answers were measured by evaluation/quantum_safe.py. */
  const policies = byId("policies");
  const rows = JSON.parse(policies.dataset.rows);
  const methods = [...document.querySelectorAll("[data-method]")];

  function showPolicies() {
    const broken = methods.filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.dataset.method);
    const row = rows.find((r) => r.broken.length === broken.length && r.broken.every((m) => broken.includes(m)));
    policies.querySelectorAll("[data-policy]").forEach((el) => {
      const accepted = row.accepted[el.dataset.policy] > 0;
      const answer = el.querySelector("dd");
      answer.textContent = accepted ? "Forgery accepted" : "Forgery refused";
      answer.classList.toggle("broken", accepted);
    });
  }

  methods.forEach((button) =>
    button.addEventListener("click", () => {
      button.setAttribute("aria-pressed", String(button.getAttribute("aria-pressed") !== "true"));
      showPolicies();
    }),
  );

  /* BB84: a listener guesses the wrong way to measure half of the time */
  const listen = byId("listen");
  const bits = byId("bits").getContext("2d");
  const coin = () => Math.random() < 0.5;
  function exchange() {
    const listening = listen.getAttribute("aria-pressed") === "true";
    const wrong = [];
    while (wrong.length < 1280) {
      const bit = coin(), sentAs = coin();
      let travelling = bit, way = sentAs;
      if (listening) {
        const guess = coin();
        if (guess !== way) travelling = coin();
        way = guess;
      }
      const measuredAs = coin();
      const received = measuredAs === way ? travelling : coin();
      if (measuredAs === sentAs) wrong.push(received !== bit);
    }
    byId("errors").textContent = `${Math.round((wrong.filter(Boolean).length / wrong.length) * 100)}%`;
    listen.textContent = listening ? "Stop listening" : "Start listening";
    bits.clearRect(0, 0, 640, 160);
    wrong.slice(0, 256).forEach((bad, i) => {
      bits.fillStyle = bad ? token("--red") : token("--bone");
      bits.fillRect((i % 32) * 20, Math.floor(i / 32) * 20, 16, 16);
    });
  }
  listen.addEventListener("click", () => {
    listen.setAttribute("aria-pressed", String(listen.getAttribute("aria-pressed") !== "true"));
    exchange();
  });
  exchange();
})();
