import { createRouter } from "./route.js";
import { I18N } from "./i18n.js";

const MAX = 20;
const ICONS = ["🚗", "🚐", "🚚", "🚛", "🏍️"];
const $ = (s) => document.querySelector(s);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const fold = (s) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

const data = await (await fetch("data.json")).json();
const route = createRouter(data);
const gates = data.gates.map(([slug, name, lat, lon, ops, type, approx], i) =>
  ({ i, slug, name, lat, lon, ops, type, approx, key: fold(name) }));
const bySlug = new Map(gates.map((g) => [g.slug, g.i]));

// --- État (partagé via le hash de l'URL) ---
const params = new URLSearchParams(location.hash.slice(1));
const stops = (params.get("g") ?? "").split(",").slice(0, MAX).map((s) => bySlug.get(s) ?? null);
while (stops.length < 2) stops.push(null);
let vehicle = Math.min(4, Math.max(0, (Number(params.get("c")) || 1) - 1));
const nav = navigator.language.slice(0, 2);
let lang = [params.get("l"), localStorage.getItem("lang"), nav, "en"].find((l) => Object.hasOwn(I18N, l ?? ""));
let t = I18N[lang];

// --- Carte ---
const map = L.map("map", { zoomControl: false, preferCanvas: true }).setView([46.6, 2.4], 6);
L.control.zoom({ position: "bottomright" }).addTo(map);
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 18, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
}).addTo(map);
const line = L.polyline([], { color: "#4f46e5", weight: 4, opacity: 0.8, interactive: false }).addTo(map);
const coarse = matchMedia("(pointer: coarse)").matches;
// Points plus petits vue de loin, plus faciles à toucher une fois zoomé.
const radius = () => (map.getZoom() < 7 ? 4 : coarse ? 8 : 6);
const markers = gates.map((g) => g.lat === null ? null
  : L.circleMarker([g.lat, g.lon], { radius: radius(), weight: 1.5, color: "#fff", fillOpacity: 0.95 })
    .bindPopup(() => popup(g)).addTo(map));

function popup(g) {
  const act = (label, fn) => el("button", { type: "button", textContent: label, onclick: () => { fn(); map.closePopup(); update(); } });
  return el("div", { className: "popup" },
    el("strong", { textContent: g.name }),
    el("p", { textContent: [t.types[g.type], `${t.operators} : ${g.ops.join(", ").toUpperCase()}`].filter(Boolean).join(" · ") }),
    ...(g.approx ? [el("p", { textContent: t.approx })] : []),
    act(t.setStart, () => (stops[0] = g.i)),
    act(t.setStop, () => addStop(g.i)),
    act(t.setEnd, () => (stops[stops.length - 1] = g.i)),
  );
}

function addStop(i) {
  const empty = stops.indexOf(null);
  if (empty >= 0) stops[empty] = i;
  else if (stops.length < MAX) stops.splice(stops.length - 1, 0, i);
}

// --- Recherche avec suggestions ---
const list = $("#suggest");
let current = null; // { input, index, matches, active }

function suggest(input, index) {
  const q = fold(input.value);
  const matches = q ? gates.filter((g) => g.key.includes(q))
    .sort((a, b) => b.key.startsWith(q) - a.key.startsWith(q) || a.name.localeCompare(b.name)).slice(0, 8) : [];
  current = { input, index, matches, active: 0 };
  drawSuggestions(q !== "");
}

function drawSuggestions(show) {
  list.hidden = !show;
  current.input.setAttribute("aria-expanded", show);
  if (!show) return;
  const r = current.input.getBoundingClientRect();
  Object.assign(list.style, { top: `${r.bottom + 4}px`, left: `${r.left}px`, width: `${r.width}px` });
  list.replaceChildren(...(current.matches.length ? current.matches.map((g, n) => el("li", {
    role: "option", id: `opt${n}`, textContent: g.name, ariaSelected: String(n === current.active),
    onpointerdown: (e) => { e.preventDefault(); choose(n); },
  })) : [el("li", { textContent: t.noResult })]));
  current.input.setAttribute("aria-activedescendant", `opt${current.active}`);
}

function choose(n) {
  const g = current.matches[n];
  if (!g) return;
  stops[current.index] = g.i;
  list.hidden = true;
  update();
}

function keydown(e) {
  if (list.hidden || !current) return;
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (step) { e.preventDefault(); const n = current.matches.length || 1; current.active = (current.active + step + n) % n; drawSuggestions(true); }
  else if (e.key === "Enter") { e.preventDefault(); choose(current.active); }
  else if (e.key === "Escape") list.hidden = true;
}

// --- Rendu ---
function renderStops() {
  $("#stops").replaceChildren(...stops.map((value, n) => {
    const label = n === 0 ? t.start : n === stops.length - 1 ? t.end : `${t.stop} ${n}`;
    const input = el("input", {
      type: "search", value: value === null ? "" : gates[value].name, placeholder: t.search,
      autocomplete: "off", role: "combobox", ariaLabel: label, ariaExpanded: "false",
      oninput: () => suggest(input, n), onkeydown: keydown, onfocus: () => input.select(),
      onblur: () => { list.hidden = true; input.value = stops[n] === null ? "" : gates[stops[n]].name; },
    });
    input.setAttribute("aria-controls", "suggest");
    const li = el("li", { className: n === 0 ? "start" : n === stops.length - 1 ? "end" : "" },
      el("label", {}, el("span", { textContent: label }), input));
    if (stops.length > 2) li.append(el("button", {
      type: "button", className: "icon", textContent: "✕", title: t.remove, ariaLabel: `${t.remove} : ${label}`,
      onclick: () => { stops.splice(n, 1); update(); },
    }));
    return li;
  }));
  $("#add").disabled = stops.length >= MAX;
}

function renderMap() {
  markers.forEach((m, i) => {
    if (!m) return;
    const n = stops.indexOf(i);
    const color = n < 0 ? "#4f46e5" : n === 0 ? "#16a34a" : n === stops.length - 1 ? "#dc2626" : "#f59e0b";
    m.setStyle({ fillColor: color }).setRadius(radius() + (n < 0 ? 0 : 3));
    if (n >= 0) m.bringToFront();
  });
}

let fitted = "";
function renderResult() {
  const box = $("#result");
  const chosen = stops.filter((s) => s !== null);
  const segments = chosen.slice(1).map((to, n) => ({ from: chosen[n], to, r: route(chosen[n], to, vehicle) }))
    .filter((s) => s.from !== s.to);
  // Le trait suit les gares longées sur chaque tronçon.
  const path = segments.flatMap((s) => (s.r ? s.r.legs : [s]).flatMap((l) => route.trace(l.from, l.to)));
  const points = path.map((i) => gates[i]).filter((g) => g.lat !== null).map((g) => [g.lat, g.lon]);
  line.setLatLngs(points);
  box.hidden = segments.length === 0 || stops[0] === null || stops.at(-1) === null;
  if (box.hidden) return;

  const money = new Intl.NumberFormat(lang, { style: "currency", currency: "EUR" });
  const complete = segments.every((s) => s.r);
  const total = segments.reduce((sum, s) => sum + (s.r?.cents ?? 0), 0);
  let saved = 0;
  // Comparaison « d'une traite » / avec sorties, pour chaque tronçon payant.
  const compare = (from, to) => {
    const { options, verified } = route.splits(from, to, vehicle);
    if (!options.length) return [];
    const whole = route(from, to, vehicle).cents;
    saved += whole - options.at(-1).cents;
    const row = (label, cents) => el("div", { className: "leg" },
      el("span", { textContent: label }), el("b", { textContent: money.format(cents / 100) }));
    return [el("div", { className: "split" },
      el("p", { textContent: `${t.cheaper} (${gates[from].name} → ${gates[to].name})` }),
      row(t.direct, whole),
      ...options.map((o) => el("button", {
        type: "button", title: t.apply, disabled: stops.length + o.exits.length > MAX,
        onclick: () => { stops.splice(stops.indexOf(to, stops.indexOf(from)), 0, ...o.exits); update(); },
      }, row(`${t.exit(o.exits.length)} : ${o.exits.map((x) => gates[x].name).join(", ")}`, o.cents))),
      ...(verified ? [] : [el("p", { className: "warn", textContent: t.check })]))];
  };
  const items = segments.map((s) => {
    const li = el("li", {},
      el("div", { className: "leg" },
        el("span", { textContent: `${gates[s.from].name} → ${gates[s.to].name}` }),
        el("b", { textContent: s.r ? money.format(s.r.cents / 100) : "—" })));
    if (!s.r) li.append(el("p", { className: "warn", textContent: t.unavailable }));
    else if (!s.r.direct) li.append(el("ul", {}, ...s.r.legs.map((l) => el("li", { className: "leg" },
      el("span", { textContent: `${gates[l.from].name} → ${gates[l.to].name}` }),
      el("span", { textContent: l.cents === null ? t.free : money.format(l.cents / 100) })))));
    for (const l of s.r?.legs ?? []) if (l.cents !== null) li.append(...compare(l.from, l.to));
    return li;
  });

  const share = el("button", { type: "button", textContent: t.share, onclick: async () => {
    try {
      if (navigator.share) await navigator.share({ title: t.title, url: location.href });
      else { await navigator.clipboard.writeText(location.href); share.textContent = t.copied; }
    } catch { /* partage annulé */ }
  } });
  box.replaceChildren(
    el("header", {},
      el("div", {}, el("small", { textContent: `${t.total} · ${ICONS[vehicle]} ${t.classes[vehicle][0]}` }),
        el("output", { textContent: complete ? money.format(total / 100) : "—" }),
        ...(saved ? [el("p", { className: "saving", textContent: `${t.saving} : ${money.format(saved / 100)}` })] : [])),
      el("button", { type: "button", className: "icon", textContent: "✕", ariaLabel: t.close, onclick: () => (box.hidden = true) })),
    el("ol", {}, ...items),
    ...(segments.some((s) => s.r && !s.r.direct) ? [el("p", { className: "hint", textContent: t.composed })] : []),
    el("div", { className: "row" }, share, el("button", { type: "button", textContent: t.print, onclick: () => print() })),
    el("p", { className: "legal print-only", textContent: legal() }),
  );

  // Recadre seulement quand le trajet change.
  if (points.length > 1 && fitted !== path.join()) {
    fitted = path.join();
    const wide = innerWidth > 700;
    if (!wide) collapse(true); // le prix et la carte d'abord, la saisie reste à un clic
    map.fitBounds(points, wide ? { paddingTopLeft: [420, 40], paddingBottomRight: [400, 40] } : { padding: [30, 30] });
  }
}

function collapse(yes) {
  $("#panel").classList.toggle("collapsed", yes);
  $("#collapse").ariaExpanded = String(!yes);
}

function legal() {
  return t.legal(Object.values(data.dates).sort().at(-1).slice(0, 4));
}

function renderTexts() {
  t = I18N[lang];
  document.documentElement.lang = lang;
  document.title = t.title;
  $("#lang").value = lang;
  for (const n of document.querySelectorAll("[data-i18n]")) n.textContent = t[n.dataset.i18n];
  for (const n of document.querySelectorAll("[data-i18n-label]")) n.ariaLabel = t[n.dataset.i18nLabel];
  $("#classes").replaceChildren(...t.classes.map(([short, long], i) => el("label", { title: long },
    el("input", { type: "radio", name: "class", checked: i === vehicle, onchange: () => { vehicle = i; update(); } }),
    el("span", { className: "emoji", textContent: ICONS[i], ariaHidden: "true" }),
    el("span", { textContent: short }))));
  $("#legal").textContent = legal();
}

function update() {
  const q = new URLSearchParams({ g: stops.map((s) => (s === null ? "" : gates[s].slug)).join(","), c: vehicle + 1, l: lang });
  history.replaceState(null, "", `#${q}`);
  $("#classHint").textContent = t.classes[vehicle][1];
  renderStops();
  renderMap();
  renderResult();
}

map.on("zoomend", renderMap);
$("#lang").onchange = (e) => { lang = e.target.value; localStorage.setItem("lang", lang); map.closePopup(); renderTexts(); update(); };
$("#add").onclick = () => { stops.splice(stops.length - 1, 0, null); update(); };
$("#reverse").onclick = () => { stops.reverse(); update(); };
$("#reset").onclick = () => { stops.splice(0, stops.length, null, null); update(); map.setView([46.6, 2.4], 6); };
$("#collapse").onclick = () => collapse(!$("#panel").classList.contains("collapsed"));
$("#panel .body").onscroll = () => (list.hidden = true);
addEventListener("hashchange", () => location.reload());

renderTexts();
update();
