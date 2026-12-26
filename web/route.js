// Calcul de prix : tarif direct s'il existe, sinon tronçons payants enchaînés
// par des liaisons sans péage déclarées (sources/liaisons_libres.csv).

// ponytail: l'itinéraire est approché par la distance à vol d'oiseau entre gares,
// avec 30 km de pénalité par tronçon. Passer à un vrai routeur routier si des
// trajets composés s'avèrent faux.
const LEG_PENALTY = 30;
// Au-delà de ce détour par rapport à la ligne droite, l'enchaînement trouvé n'est
// pas un itinéraire crédible (tronçon manquant) : mieux vaut aucun prix qu'un faux.
const MAX_DETOUR = 1.5;
const DETOUR_MARGIN_KM = 60;
const MAX_EXITS = 3;
// Tracé : deux gares ne sont reliées directement qu'à moins de cette distance, et
// l'exposant > 1 préfère une suite de petits bonds (la route) à un grand saut.
const MAX_HOP_KM = 80;
const HOP_EXPONENT = 1.5;

export function createRouter(data) {
  const pos = data.gates.map((g) => (g[2] === null ? null : [g[2], g[3]]));
  const fares = data.gates.map(() => new Map());
  for (const [a, b, ...p] of data.fares) fares[a].set(b, p);
  for (const [a, b, ...p] of data.fares) if (!fares[b].has(a)) fares[b].set(a, p);
  const links = data.gates.map(() => []);
  for (const [a, b] of data.links) { links[a].push(b); links[b].push(a); }

  function km(a, b) {
    if (!pos[a] || !pos[b]) return Infinity;
    const x = pos[a][0] - pos[b][0];
    const y = (pos[a][1] - pos[b][1]) * Math.cos((pos[a][0] * Math.PI) / 180);
    return 111 * Math.hypot(x, y);
  }

  const roadKm = (a, b, p) => Math.max(km(a, b), (p[0] ?? 0) / 16);

  // c : index de classe 0..4. Retourne { cents, legs, direct } ou null.
  route.splits = splits;
  route.trace = trace;
  return route;

  // Gares longées entre deux gares, pour dessiner le trajet sur la carte.
  // ponytail: polyligne de gare en gare, pas le tracé réel de l'autoroute ;
  // il faudrait un service d'itinéraire pour ça.
  function trace(from, to) {
    const n = data.gates.length;
    const cost = new Array(n).fill(Infinity);
    const prev = new Array(n);
    const done = new Uint8Array(n);
    cost[from] = 0;
    for (;;) {
      let u = -1;
      for (let i = 0; i < n; i++) if (!done[i] && cost[i] < Infinity && (u < 0 || cost[i] < cost[u])) u = i;
      if (u < 0) return [from, to];
      if (u === to) break;
      done[u] = 1;
      const relax = (v, d) => {
        const next = cost[u] + d ** HOP_EXPONENT;
        if (next < cost[v]) { cost[v] = next; prev[v] = u; }
      };
      for (const [v, p] of fares[u]) if (km(u, v) <= MAX_HOP_KM) relax(v, roadKm(u, v, p));
      for (const v of links[u]) relax(v, km(u, v));
    }
    const path = [to];
    while (path[0] !== from) path.unshift(prev[path[0]]);
    return path;
  }

  // Moins cher en sortant puis rentrant à des échangeurs sur la route ?
  // Retourne { verified, options: [{ exits, cents }] }, une option par nombre de sorties.
  function splits(from, to, c) {
    const whole = fares[from].get(to);
    if (whole?.[c] == null) return { verified: true, options: [] };
    const D = whole[5];
    const L = km(from, to);
    let verified = true;
    // « Sur la route » : les distances tarifaires s'additionnent quand elles sont
    // publiées, sinon estimation à vol d'oiseau, signalée comme à vérifier.
    const cands = [];
    for (const [x, head] of fares[from]) {
      const tail = fares[x].get(to);
      if (x === to || data.gates[x][5] !== "diffuseur" || head[c] == null || tail?.[c] == null) continue;
      if (D && head[5] && tail[5]) {
        if (head[5] < D && Math.abs(head[5] + tail[5] - D) <= Math.max(2, 0.01 * D)) cands.push({ x, at: head[5], exact: true });
      } else if (km(from, x) + km(x, to) <= 1.05 * L + 5 && head[c] + tail[c] >= 0.85 * whole[c]) {
        cands.push({ x, at: km(from, x), exact: false });
      }
    }
    cands.sort((a, b) => a.at - b.at);

    const hop = (u, v) => {
      const p = fares[u.x].get(v.x);
      if (p?.[c] == null || v.at <= u.at) return null;
      const span = v.at - u.at;
      if (u.exact && v.exact && p[5]) return Math.abs(p[5] - span) <= Math.max(2, 0.01 * D) ? p[c] : null;
      return km(u.x, v.x) <= 1.15 * span + 5 ? p[c] : null;
    };

    // best[i] = prix le plus bas jusqu'au candidat i avec k sorties (i compris).
    let best = cands.map((v) => ({ cents: fares[from].get(v.x)[c], path: [v] }));
    const options = [];
    let record = whole[c];
    for (let k = 1; k <= MAX_EXITS; k++) {
      let win = null;
      for (const b of best) {
        if (!b) continue;
        const v = b.path.at(-1);
        const cents = b.cents + fares[v.x].get(to)[c];
        if (cents < record) { record = cents; win = { cents, path: b.path }; }
      }
      if (win) {
        options.push({ cents: win.cents, exits: win.path.map((s) => s.x) });
        verified &&= win.path.every((s) => s.exact);
      }
      best = cands.map((v) => {
        let found = null;
        cands.forEach((u, i) => {
          const price = best[i] && hop(u, v);
          if (price != null && price !== false && (!found || best[i].cents + price < found.cents)) {
            found = { cents: best[i].cents + price, path: [...best[i].path, v] };
          }
        });
        return found;
      });
    }
    return { verified, options };
  }

  function route(from, to, c) {
    const direct = fares[from].get(to)?.[c];
    if (direct != null) return { cents: direct, direct: true, legs: [{ from, to, cents: direct }] };

    // Dijkstra sur les gares ; les liaisons sans péage peuvent s'enchaîner.
    const n = data.gates.length;
    const cost = new Array(n).fill(Infinity);
    const prev = new Array(n);
    const done = new Uint8Array(n);
    cost[from] = 0;
    for (;;) {
      let u = -1;
      for (let i = 0; i < n; i++) if (!done[i] && cost[i] < Infinity && (u < 0 || cost[i] < cost[u])) u = i;
      if (u < 0) return null;
      done[u] = 1;
      if (u === to) return rebuild();
      const relax = (v, d, cents) => {
        if (cost[u] + d < cost[v]) { cost[v] = cost[u] + d; prev[v] = [u, cents]; }
      };
      // Le prix d'un tronçon trahit sa longueur réelle (en voiture, 0,16 €/km au plus cher) :
      // on l'utilise (toujours en classe 1) quand il dépasse le vol d'oiseau.
      for (const [v, p] of fares[u]) if (p[c] != null) relax(v, roadKm(u, v, p) + LEG_PENALTY, p[c]);
      for (const v of links[u]) relax(v, km(u, v), null);
    }

    function rebuild() {
      const legs = [];
      for (let v = to; prev[v]; v = legs[0].from) {
        const [u, cents] = prev[v];
        legs.unshift({ from: u, to: v, cents });
      }
      if (legs.every((l) => l.cents === null)) return null;
      const driven = legs.reduce((d, l) => d + km(l.from, l.to), 0);
      if (driven > MAX_DETOUR * km(from, to) + DETOUR_MARGIN_KM) return null;
      return { cents: legs.reduce((t, l) => t + (l.cents ?? 0), 0), direct: false, legs };
    }
  }
}
