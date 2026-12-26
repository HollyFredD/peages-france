// node --test web/   — compare aux prix officiels (classe 1, tableau récapitulatif Cofiroute).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRouter } from "./route.js";

const data = JSON.parse(readFileSync(new URL("./data.json", import.meta.url)));
const route = createRouter(data);
const id = (s) => {
  const i = data.gates.findIndex((g) => g[0] === s);
  assert.ok(i >= 0, `gare inconnue : ${s}`);
  return i;
};
const PARIS = "paris-la-folie-bessin";

for (const [a, b, euros] of [
  [PARIS, "virsac", 60.9],
  [PARIS, "nantes", 43.3],
  [PARIS, "poitiers-sud", 40.9],
  [PARIS, "angers-corze", 32.9],
  ["vienne", "lancon", 28.1],
  ["vienne", "montpellier-st-jean", 32.8],
  ["vienne", "le-perthus", 55.5],
  ["virsac", "lancon", 63.5],
  ["nantes", "virsac", 33.2],
  ["fleury-en-biere", "villefranche-limas", 41.3],
  [PARIS, "tours-centre-monnaie", 26],
  [PARIS, "orleans-nord", 12],
  [PARIS, "bourges", 24.6],
  [PARIS, "vitre-la-gravelle", 32.3],
  ["tours-centre-saint-christophe", "alencon-sud", 14.4],
  ["montpellier-st-jean", "toulouse-sud-ouest", 27.6],
  ["montpellier-st-jean", "narbonne-est", 9.7],
  ["virsac", "clermont-barriere", 42.7],
  ["virsac", "st-romain-popey", 59], // Bordeaux → Lyon, composé
]) {
  test(`${a} → ${b} = ${euros} €`, () => {
    assert.equal(route(id(a), id(b), 0)?.cents, Math.round(euros * 100));
  });
}

test("un détour aberrant ne donne pas de prix", () => {
  // Bordeaux → Lyon : tronçon A89 absent des grilles, ne pas passer par Tours.
  assert.equal(route(id("virsac"), id("villefranche-limas"), 0)?.cents > 8000, false);
});

test("découpage : moins cher en sortant à un échangeur de la route", () => {
  const [a, b] = [id("vulaines"), id("montmarault")];
  const { verified, options } = route.splits(a, b, 0);
  assert.ok(verified);
  assert.ok(options[0].cents < route(a, b, 0).cents);
  for (const o of options) {
    const stops = [a, ...o.exits, b];
    const sum = stops.slice(1).reduce((t, to, i) => t + route(stops[i], to, 0).cents, 0);
    assert.equal(sum, o.cents);
    assert.ok(o.exits.every((x) => data.gates[x][5] === "diffuseur"));
  }
});

test("le tracé passe de gare en gare, sans grand saut", () => {
  for (const [a, b] of [["fleury-en-biere", "villefranche-limas"], ["vienne", "lancon"]]) {
    const path = route.trace(id(a), id(b));
    assert.equal(path[0], id(a));
    assert.equal(path.at(-1), id(b));
    assert.ok(path.length > 5, `${a} → ${b} : ${path.length} points`);
  }
});

test("les cinq classes ont un prix sur un trajet composé", () => {
  for (let c = 0; c < 5; c++) assert.ok(route(id(PARIS), id("lancon"), c)?.cents > 0);
});
