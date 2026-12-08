/* Vela — frontend. Plain JS, no build step. Visual first: words only where a picture can't say it. */
const state = { mode: "simple", filter: "all", radar: null, detail: null, amount: 100, selected: null };
const wide = window.matchMedia("(min-width: 1000px)");

const $ = (id) => document.getElementById(id);
const COIN = (id) => `https://s2.coinmarketcap.com/static/img/coins/64x64/${encodeURIComponent(id)}.png`;
const NETWORK_LOGO = { ethereum: COIN(1027), solana: COIN(5426) };
const ICON = {
  candle: '<svg viewBox="0 0 24 24"><path d="M12 3c2 2.4 3 4 3 5.5a3 3 0 0 1-6 0C9 7 10 5.4 12 3Z"/><rect x="8.5" y="12" width="7" height="9" rx="1.6"/></svg>',
  wait: '<svg viewBox="0 0 24 24"><path d="M7 3h10M7 21h10M8 3c0 5 8 5 8 9s-8 4-8 9M16 3c0 5-8 5-8 9s8 4 8 9"/></svg>',
  web: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
  chain: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
  x: '<svg viewBox="0 0 24 24"><path d="M4 4l16 16M20 4 4 20"/></svg>',
};

/* ---------- Helpers ---------- */
function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

function safeUrl(url) {
  if (!url) return "";
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.href : "";
  } catch {
    return "";
  }
}

function money(val) {
  const n = Number(val || 0);
  if (n === 0) return "$0";
  const a = Math.abs(n);
  const digits = a < 0.0001 ? 8 : a < 0.01 ? 6 : a < 1 ? 4 : a >= 1000 ? 0 : 2;
  return "$" + n.toLocaleString("es", { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: "always" });
}

function pct(val, digits = 1) {
  const n = Number(val || 0);
  const sign = n > 0 ? "+" : n < 0 ? "−" : "";
  return `${sign}${Math.abs(n).toLocaleString("es", { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
}

function day(iso) {
  const d = new Date(`${String(iso).slice(0, 10)}T12:00:00Z`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("es", { day: "numeric", month: "short" });
}

function toast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => el.classList.remove("show"), 2600);
}

const OFFLINE = "No pudimos conectar con el servidor.";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/* GETs retry on network errors and 5xx (the server may be waking up or redeploying). */
async function api(url, options) {
  const retries = options?.method && options.method !== "GET" ? 0 : 3;
  for (let attempt = 0; ; attempt++) {
    let res;
    try {
      res = await fetch(url, options);
    } catch {
      if (attempt < retries) {
        await sleep(1500 * (attempt + 1));
        continue;
      }
      throw new Error(OFFLINE);
    }
    if (res.status >= 500 && attempt < retries) {
      await sleep(1500 * (attempt + 1));
      continue;
    }
    if (!res.ok) {
      let msg = res.status >= 500 ? OFFLINE : `Error ${res.status}`;
      try {
        const body = await res.json();
        if (body.detail) msg = body.detail;
      } catch {}
      throw new Error(msg);
    }
    return res.json();
  }
}

/* A calm error state with a way out, instead of a raw message. */
function showError(el, err, retry, tag = "li") {
  el.innerHTML = `<${tag} class="empty error-state">${esc(err.message)} <button type="button" class="link-btn" data-retry>Reintentar</button></${tag}>`;
  el.querySelector("[data-retry]").addEventListener("click", retry);
}
const post = (url, body) =>
  api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function coinImg(id, symbol, size = "") {
  return `<span class="coin ${size}" aria-hidden="true"><img src="${COIN(id)}" alt="" loading="lazy" onerror="this.replaceWith(document.createTextNode('${String(symbol || "").replace(/[^A-Za-z0-9]/g, "").slice(0, 4)}'))" /></span>`;
}

/* ---------- Reading an asset ---------- */
function reading(a) {
  const s = a.simple || {};
  const k = Math.max(0, Math.min(10, Math.round((s.probability_pct || 0) / 10)));
  if (a.regime === "discount" && s.tone === "positive") return { cls: "cheap", word: "Barata", k, note: `Subió ${k} de cada 10 veces` };
  if (a.regime === "discount") return { cls: "cheap", word: "Barata", warn: "Sigue cayendo", k, note: `Subió solo ${k} de cada 10 veces` };
  if (a.regime === "overheated") return { cls: "pricey", word: "Cara", k, note: `Se frenó ${k} de cada 10 veces` };
  return { cls: "normal", word: "Normal", k: null, note: "En su precio de siempre" };
}

function candle(a, delay = 0) {
  const r = reading(a);
  const h = Math.max(0, Math.min(100, Number((a.technical || {}).percentile_90d ?? 50)));
  return `<span class="candle ${r.cls}" style="--h:${h}%;--d:${delay}ms" aria-hidden="true"><i></i></span>`;
}

function tenDots(r) {
  if (r.k === null) return "";
  return `<span class="ten ${r.cls}" title="${esc(r.note)}" aria-hidden="true">${Array.from({ length: 10 }, (_, i) => `<i class="${i < r.k ? "on" : ""}"></i>`).join("")}</span>`;
}

/* ---------- Navigation ---------- */
function setupNav() {
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));

  const setMode = (mode) => {
    state.mode = mode;
    $("btnSimple").setAttribute("aria-pressed", String(mode === "simple"));
    $("btnTech").setAttribute("aria-pressed", String(mode === "technical"));
    renderRows();
    if (state.detail) renderDetail();
    toast(mode === "simple" ? "Modo fácil: palabras y dibujos" : "Modo técnico: los indicadores en números");
  };
  $("btnSimple").addEventListener("click", () => setMode("simple"));
  $("btnTech").addEventListener("click", () => setMode("technical"));

  document.querySelector(".filters").addEventListener("click", (e) => {
    const b = e.target.closest("[data-filter]");
    if (!b) return;
    state.filter = b.dataset.filter;
    document.querySelectorAll(".filters button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    renderRows();
  });

  if (!localStorage.getItem("vela-explained")) $("explain").classList.remove("hidden");
  $("btnExplainOk").addEventListener("click", () => {
    localStorage.setItem("vela-explained", "1");
    $("explain").classList.add("hidden");
  });
}

function showView(view) {
  document.querySelectorAll(".tabs button").forEach((b) =>
    b.dataset.view === view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")
  );
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  window.scrollTo({ top: 0 });
  document.body.dataset.view = view;
  if (view === "home") autoOpenFirst();
  if (view === "ai") loadAI();
  if (view === "alerts") loadAlerts();
  if (view === "api") loadCalls();
  if (view === "search" && !$("searchRows").innerHTML.trim()) runSearch("");
}

/* ---------- Home ---------- */
async function loadRadar() {
  try {
    const data = await api("/api/radar?limit=12");
    state.radar = data;
    setLive(data.mode, data.warning);
    renderMood(data);
    renderAsOf(data.data_as_of);
    renderRows();
    autoOpenFirst();
  } catch (err) {
    showError($("rows"), err, () => {
      $("rows").innerHTML = `<li class="row ghost"></li><li class="row ghost"></li><li class="row ghost"></li>`;
      loadRadar();
    });
  }
}

function renderMood(data) {
  const v = Math.max(0, Math.min(100, Number((data.fear_greed || {}).value ?? 50)));
  const word = v < 25 ? "Miedo extremo" : v < 45 ? "Miedo" : v <= 55 ? "Neutral" : v <= 75 ? "Codicia" : "Codicia extrema";
  $("moodNum").textContent = v;
  $("moodWord").textContent = word;
  $("mood").setAttribute("aria-label", `Índice de miedo y codicia: ${v} de 100, ${word}`);
  $("gaugeFill").setAttribute("stroke-dasharray", `${v} 100`);
  const ang = Math.PI * (1 - v / 100);
  $("gaugePin").setAttribute("cx", (60 + 50 * Math.cos(ang)).toFixed(1));
  $("gaugePin").setAttribute("cy", (62 - 50 * Math.sin(ang)).toFixed(1));

  const assets = data.assets || [];
  const count = (r) => assets.filter((a) => a.regime === r).length;
  const t = (cls, n, label) =>
    `<span title="${label}" aria-label="${n} ${label}"><span class="candle ${cls}" style="--h:${cls === "cheap" ? 25 : cls === "pricey" ? 90 : 55}%"><i></i></span>${n}</span>`;
  $("tally").innerHTML = t("cheap", count("discount"), "baratas") + t("normal", count("neutral"), "normales") + t("pricey", count("overheated"), "caras");
}

/* On desktop the detail panel is always visible: show the top coin until the user picks one. */
function autoOpenFirst() {
  const onHome = (document.body.dataset.view || "home") === "home";
  if (wide.matches && onHome && !state.detail && !state.selected && state.radar?.assets?.length) {
    openDetail(state.radar.assets[0].id);
  }
}

function stamp(iso) {
  const d = iso ? new Date(iso) : new Date();
  return d.toLocaleString("es", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function renderAsOf(asOf) {
  $("asof").innerHTML = `<span class="live on"></span>CoinMarketCap · ${
    asOf ? `datos del ${esc(stamp(asOf))}` : `actualizado ${esc(stamp())}`
  }`;
}

function setLive(mode, warning) {
  const live = mode === "live";
  $("liveDot").classList.toggle("on", live);
  $("liveDot").title = live ? "En vivo · CoinMarketCap" : "Datos de ejemplo";
  const n = $("notice");
  n.classList.toggle("hidden", live);
  if (!live) n.textContent = warning ? `CoinMarketCap no respondió: ${warning}` : "Modo demostración: datos de ejemplo.";
}

function renderRows() {
  const list = $("rows");
  if (!state.radar) return;
  let items = state.radar.assets || [];
  if (state.filter !== "all") items = items.filter((a) => a.regime === state.filter);
  if (!items.length) {
    list.innerHTML = `<li class="empty">Ninguna por ahora.</li>`;
    return;
  }
  list.innerHTML = items.map((a, i) => rowHtml(a, i * 60)).join("");
  bindRows(list);
  markSelected();
}

function markSelected() {
  document.querySelectorAll("[data-open]").forEach((el) => {
    const on = String(el.dataset.open) === String(state.selected);
    el.classList.toggle("selected", on);
    if (on) el.setAttribute("aria-current", "true");
    else el.removeAttribute("aria-current");
  });
}

function rowHtml(a, delay) {
  const r = reading(a);
  const t = a.technical || {};
  const meta =
    state.mode === "simple"
      ? `<span class="r-meta"><span class="pill ${r.warn ? "warn" : r.cls}">${r.warn ? "Cayendo" : r.word}</span>${tenDots(r)}<span class="sr-only">${esc(r.note)}</span></span>`
      : `<span class="r-tech">Z ${esc(t.z_score_30d)}&nbsp;&nbsp;RSI ${esc(t.rsi_14)}&nbsp;&nbsp;P90 ${esc(t.percentile_90d)}%&nbsp;&nbsp;N ${esc(t.sample_events)}${a.ai ? `&nbsp;&nbsp;IA ${Math.round(a.ai.probability * 100)}%` : ""}</span>`;
  return `
    <li><button type="button" class="row" data-open="${esc(a.id)}">
      ${candle(a, delay)}
      ${coinImg(a.id, a.symbol)}
      <span class="r-main">
        <span class="r-name">${esc(a.name)}</span><span class="r-sym">${esc(a.symbol)}</span>
        ${meta}
      </span>
      <span class="r-right">
        <span class="r-price">${money(a.price)}</span>
        <span class="r-chg">${pct(a.percent_change_24h)}</span>
      </span>
    </button></li>`;
}

function bindRows(root) {
  root.querySelectorAll("[data-open]").forEach((el) => {
    const go = () => openDetail(el.dataset.open);
    el.addEventListener("click", go);
  });
}

/* ---------- Search ---------- */
function setupSearch() {
  const input = $("searchInput");
  let t = null;
  input.addEventListener("input", () => {
    clearTimeout(t);
    t = setTimeout(() => runSearch(input.value), 250);
  });
  $("chips").addEventListener("click", (e) => {
    const b = e.target.closest("[data-q]");
    if (b) openDetail(b.dataset.q);
  });
}

async function runSearch(q) {
  const list = $("searchRows");
  try {
    const { results = [] } = await api(`/api/search?q=${encodeURIComponent(q)}`);
    if (!results.length) {
      list.innerHTML = `<li class="empty">Sin resultados para “${esc(q)}”.</li>`;
      return;
    }
    list.innerHTML = results
      .map(
        (r) => `
        <li><button type="button" class="row row-search" data-open="${esc(r.id)}">
          ${coinImg(r.id, r.symbol)}
          <span class="r-main"><span class="r-name">${esc(r.name)}</span><span class="r-sym">${esc(r.symbol)}</span></span>
          <span class="r-right">
            <span class="r-price">${r.price ? money(r.price) : ""}</span>
            ${r.price ? `<span class="r-chg">${pct(r.percent_change_24h)}</span>` : ""}
          </span>
        </button></li>`
      )
      .join("");
    bindRows(list);
  } catch (err) {
    showError(list, err, () => runSearch(q));
  }
}

/* ---------- Detail sheet ---------- */
function setupSheet() {
  $("btnBack").addEventListener("click", () => history.back());
  window.addEventListener("popstate", closeSheet);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("sheet").hidden) history.back();
  });
}

function openSheet() {
  const sheet = $("sheet");
  if (!wide.matches) {
    if (sheet.hidden) history.pushState({ sheet: true }, "", "#detalle");
    document.body.style.overflow = "hidden";
  }
  sheet.hidden = false;
  sheet.scrollTop = 0;
  requestAnimationFrame(() => sheet.classList.add("open"));
}

function closeSheet() {
  const sheet = $("sheet");
  if (sheet.hidden || wide.matches) return;
  sheet.classList.remove("open");
  document.body.style.overflow = "";
  setTimeout(() => {
    if (!sheet.classList.contains("open")) sheet.hidden = true;
  }, 400);
  state.detail = null;
  state.selected = null;
  markSelected();
}

async function openDetail(query) {
  if (wide.matches && ["ai", "api"].includes(document.body.dataset.view)) showView("home");
  openSheet();
  $("dName").textContent = "";
  $("dSym").textContent = "";
  $("dPrice").textContent = "";
  $("dChange").textContent = "";
  $("dLogo").innerHTML = "";
  $("dBody").innerHTML = `<div class="row ghost tall"></div><div class="row ghost tall"></div>`;
  try {
    state.detail = await api(`/api/asset/${encodeURIComponent(query)}`);
    state.selected = state.detail.asset.id;
    markSelected();
    renderDetail();
  } catch (err) {
    showError($("dBody"), err, () => openDetail(query), "p");
  }
}

function renderDetail() {
  const d = state.detail;
  if (!d) return;
  const a = d.asset;
  const info = d.info || {};
  const logo = safeUrl(info.logo) || COIN(a.id);
  $("dLogo").innerHTML = `<img src="${esc(logo)}" alt="" />`;
  $("dName").textContent = a.name;
  $("dSym").textContent = a.symbol;
  $("dPrice").textContent = money(a.price);
  $("dChange").textContent = pct(a.percent_change_24h);

  $("dBody").innerHTML = [
    stepVerdict(a),
    stepHistory(a),
    stepAI(a),
    stepSimulator(d.simulation),
    stepMarkets(a, d),
    links(info),
  ].join("");
  const toAi = $("dBody").querySelector("[data-go-ai]");
  if (toAi) toAi.addEventListener("click", () => {
    if (!wide.matches) history.back();
    showView("ai");
  });
  drawPriceChart(a.chart_series || []);
  bindSimulator(d.simulation);
}

function stepVerdict(a) {
  const r = reading(a);
  const s = a.simple || {};
  const t = a.technical || {};
  const lo = Number(t.low_90d || 0), hi = Number(t.high_90d || 0);
  const pos = hi > lo ? Math.max(0, Math.min(100, ((a.price - lo) / (hi - lo)) * 100)) : 50;
  return `
    <section class="step">
      <h3 class="step-q"><span class="step-n">1</span>¿Está barata?</h3>
      <div class="hero">
        ${candle(a)}
        <div>
          <p class="verdict-word ${r.cls}">${r.word}</p>
          ${r.warn ? `<p class="verdict-sub">${r.warn}</p>` : ""}
          <div class="kpis">
            <div class="kpi"><strong>${pct(s.pct_vs_month_avg)}</strong><small>vs. promedio del mes</small></div>
            <div class="kpi"><strong>${pct(t.drawdown_from_90d_high_pct, 0)}</strong><small>desde su máximo</small></div>
          </div>
        </div>
      </div>
      <div class="rangebar" aria-label="Posición en el rango de 90 días">
        <div class="rb-track"><span class="rb-pin" style="left:${pos.toFixed(1)}%"></span></div>
        <div class="rb-ends"><span>${money(lo)}</span><span>90 días</span><span>${money(hi)}</span></div>
      </div>
      <div class="chart">
        <svg id="priceChart" viewBox="0 0 400 150" preserveAspectRatio="none" role="img" aria-label="Precio, últimos 45 días"></svg>
        <div class="chart-read" id="priceRead"></div>
      </div>
    </section>`;
}

function stepHistory(a) {
  const t = a.technical || {};
  const n = Number(t.sample_events || 0);
  const ups = Math.round((Number(t.win_rate_14d_pct || 0) / 100) * n);
  const h = a.history || {};
  const numbers = `
    <details class="numbers" ${state.mode === "technical" ? "open" : ""}>
      <summary>Números</summary>
      <dl class="grid">
        <div><dt>Z-score 30d</dt><dd>${esc(t.z_score_30d)}</dd></div>
        <div><dt>Z-score 90d</dt><dd>${esc(t.z_score_90d)}</dd></div>
        <div><dt>Percentil 90d</dt><dd>${esc(t.percentile_90d)}%</dd></div>
        <div><dt>RSI 14d</dt><dd>${esc(t.rsi_14)}</dd></div>
        <div><dt>Bollinger</dt><dd>${esc(t.bollinger_pos_pct)}%</dd></div>
        <div><dt>Volatilidad</dt><dd>${esc(t.volatility_annualized_pct)}%</dd></div>
        <div><dt>Subió a 7d</dt><dd>${esc(t.win_rate_7d_pct)}%</dd></div>
        <div><dt>Mediana 14d</dt><dd>${pct(t.median_return_14d_pct)}</dd></div>
        <div><dt>Puntaje</dt><dd>${esc(a.opportunity_score)}</dd></div>
      </dl>
      <p class="fineprint">${
        h.source === "cmc"
          ? `${esc(h.points)} días de histórico de CoinMarketCap.`
          : h.source === "cmc_snapshot"
            ? `${esc(h.points)} días de histórico de CoinMarketCap, hasta el ${esc(stamp(h.as_of))}.`
            : "Histórico de ejemplo."
      }</p>
    </details>`;
  if (!n) {
    return `<section class="step"><h3 class="step-q"><span class="step-n">2</span>¿Qué pasó antes?</h3><p class="hint">Sin casos parecidos en 6 meses.</p>${numbers}</section>`;
  }
  return `
    <section class="step">
      <h3 class="step-q"><span class="step-n">2</span>¿Qué pasó antes?</h3>
      <p class="hint">Momentos parecidos en los últimos 6 meses, y cómo estaba 2 semanas después:</p>
      <div class="big-ratio"><strong>${ups} de ${n}</strong><span>subieron</span></div>
      <div class="dots" aria-hidden="true">${Array.from({ length: n }, (_, i) => `<span class="dot ${i < ups ? "up" : "down"}" style="--i:${i}"></span>`).join("")}</div>
      <div class="legend"><span class="l-up">Subió</span><span class="l-down">Bajó</span></div>
      <p class="typical"><span class="pill ${Number(t.median_return_14d_pct) >= 0 ? "cheap" : "pricey"}">Lo normal: ${pct(t.median_return_14d_pct)}</span></p>
      ${numbers}
    </section>`;
}

function stepSimulator(sim) {
  if (!sim || !sim.available) {
    return `<section class="step"><h3 class="step-q"><span class="step-n">4</span>Pruébalo sin arriesgar</h3><p class="hint">Poca historia para simular.</p></section>`;
  }
  return `
    <section class="step">
      <h3 class="step-q"><span class="step-n">4</span>Pruébalo sin arriesgar</h3>
      <p class="hint">Si hubieras empezado el ${esc(day(sim.start_date))} con…</p>
      <div class="sim-amount">
        <output id="simOut" for="simRange">${"$" + state.amount}</output>
        <input type="range" id="simRange" min="10" max="1000" step="10" value="${state.amount}" aria-label="Cantidad" />
      </div>
      <div class="sim-results" id="simResults"></div>
      <div class="chart"><svg id="simChart" viewBox="0 0 400 150" preserveAspectRatio="none" role="img" aria-label="Las dos estrategias en el tiempo"></svg></div>
      <div class="legend"><span class="l-solid">Vela</span><span class="l-dash">Esperando</span><span class="l-up">Compra</span><span class="l-down">Venta</span></div>
      <div class="sim-verdict" id="simVerdict"></div>
      <details class="numbers">
        <summary>¿Cómo funciona?</summary>
        <p class="hint">Compra cuando está barata frente a su último mes y vende cuando vuelve a su promedio. Cobra ${esc(sim.rule.fee_pct)}% por operación. Son precios pasados: el futuro puede ser distinto.</p>
        <p class="hint" id="simTrades"></p>
      </details>
    </section>`;
}

function bindSimulator(sim) {
  if (!sim || !sim.available) return;
  const range = $("simRange");
  range.addEventListener("input", () => {
    state.amount = Number(range.value);
    $("simOut").textContent = "$" + state.amount;
    renderSim(sim);
  });
  renderSim(sim);
}

function renderSim(sim) {
  const amt = state.amount;
  const strat = sim.strategy_final * amt;
  const hold = sim.hold_final * amt;
  const win = strat >= hold;
  const card = (ico, title, val, isWin) => `
    <div class="sim-card ${isWin ? "win" : ""}">
      <span class="ico" aria-hidden="true">${ico}</span>
      <small>${title}</small>
      <strong>${money(val)}</strong>
      <span class="${val >= amt ? "t-cheap" : "t-pricey"}">${pct((val / amt - 1) * 100)}</span>
    </div>`;
  $("simResults").innerHTML = card(ICON.candle, "Con la vela", strat, win) + card(ICON.wait, "Esperando", hold, !win);
  $("simVerdict").innerHTML = `<span class="badge" aria-hidden="true">${win ? "✓" : "!"}</span>${
    win ? "Aquí la vela ganó." : "Aquí esperar ganó. Por eso Vela no invierte sola."
  }`;
  $("simTrades").textContent = sim.closed
    ? `${sim.trade_count} operaciones. ${sim.wins} de ${sim.closed} ventas con ganancia.${sim.in_position ? " La última compra sigue abierta." : ""}`
    : sim.trade_count
      ? "Compró una vez y no ha vendido."
      : "Nunca estuvo tan barata como para comprar.";

  const scale = (arr) => arr.map((v) => v * amt);
  drawChart(
    $("simChart"),
    [
      { values: scale(sim.curve_hold), color: "#8994A1", width: 2, dash: "4 4" },
      { values: scale(sim.curve_strategy), color: "#17202B", width: 2.6 },
    ],
    {
      markers: (sim.trades || []).map((t) => ({
        x: t.idx / Math.max(1, sim.days - 1),
        cls: t.type === "buy" ? "#1F7A6D" : "#B23A6B",
        hollow: t.type !== "buy",
      })),
    }
  );
}

function stepMarkets(a, d) {
  const markets = (d.markets || []).slice(0, 4);
  const cmc = safeUrl(d.cmc_markets_url);
  const dex = d.markets_source === "dex_api" || d.markets_source === "dex_snapshot";
  const rows = markets
    .map((m) => {
      const link = safeUrl(m.market_url);
      const logo = safeUrl(m.logo);
      const netLogo = NETWORK_LOGO[m.network];
      const net = m.network === "base"
        ? `<span class="net base" title="Base"></span>`
        : netLogo ? `<img class="net" src="${esc(netLogo)}" alt="${esc(m.network)}" title="${esc(m.network)}" />` : "";
      const diff = Number(m.diff_vs_global_pct || 0);
      const pair = String(m.market_pair || "").split(" en ")[0];
      return `
        <li>
          <span class="mlogo">${logo ? `<img src="${esc(logo)}" alt="" loading="lazy" />` : ""}${net}</span>
          <div>
            <div class="m-name">${esc(m.exchange_name)}</div>
            <div class="m-sub">${esc(pair)}</div>
            <div class="mdiff ${diff <= 0 ? "better" : "worse"}">${money(m.price)} · ${pct(diff, 2)}</div>
          </div>
          ${link ? `<a class="m-go" href="${esc(link)}" target="_blank" rel="noopener noreferrer">${dex ? "Ver" : "Comprar"}</a>` : ""}
        </li>`;
    })
    .join("");
  return `
    <section class="step">
      <h3 class="step-q"><span class="step-n">5</span>¿Dónde se compra?</h3>
      ${markets.length ? `<p class="hint">${dex ? "Exchanges descentralizados · % frente al precio de CMC" : "% frente al precio de CMC"}${
        d.markets_source === "dex_snapshot" ? ` · datos del ${esc(stamp(d.markets_as_of))}` : ""
      }</p><ul class="markets">${rows}</ul>` : `<p class="hint">Sin pares on-chain en Ethereum, Solana o Base.</p>`}
      ${cmc ? `<a class="m-go quiet" href="${esc(cmc)}" target="_blank" rel="noopener noreferrer">Más mercados en CoinMarketCap</a>` : ""}
    </section>`;
}

function links(info) {
  const items = [
    [ICON.web, "Sitio oficial", safeUrl(info.website)],
    [ICON.chain, "Explorador", safeUrl(info.explorer)],
    [ICON.x, "X", safeUrl(info.twitter)],
  ].filter(([, , u]) => u);
  if (!items.length) return "";
  return `
    <section class="step">
      <div class="icon-links">${items.map(([ico, label, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer" aria-label="${label}" title="${label}">${ico}</a>`).join("")}</div>
    </section>`;
}

/* ---------- Vela AI ---------- */
const ACTION = {
  buy: { label: "Comprar", cls: "cheap" },
  wait: { label: "Esperar", cls: "normal" },
  avoid: { label: "Evitar", cls: "pricey" },
};
const CONFIDENCE = { high: "alta", medium: "media", low: "baja" };

function ring(prob, size = 92) {
  const pctv = Math.round(prob * 100);
  const cls = prob >= 0.55 ? "cheap" : prob <= 0.45 ? "pricey" : "normal";
  return `
    <svg class="ring ${cls}" viewBox="0 0 36 36" width="${size}" height="${size}" role="img" aria-label="${pctv}% de probabilidad de subir">
      <circle cx="18" cy="18" r="15.9" class="ring-track"/>
      <circle cx="18" cy="18" r="15.9" class="ring-fill" pathLength="100" stroke-dasharray="${pctv} 100"/>
      <text x="18" y="20.5" text-anchor="middle">${pctv}%</text>
    </svg>`;
}

function stepAI(a) {
  const ai = a.ai;
  if (!ai) {
    return `<section class="step"><h3 class="step-q"><span class="step-n">3</span>¿Qué dice la IA?</h3><p class="hint">Hace falta más historia para esta cripto.</p></section>`;
  }
  const act = ACTION[ai.action];
  return `
    <section class="step">
      <h3 class="step-q"><span class="step-n">3</span>¿Qué dice la IA?</h3>
      <div class="ai-verdict">
        ${ring(ai.probability)}
        <div>
          <span class="pill big ${act.cls}">${act.label}</span>
          <p class="hint">Probabilidad de que suba en 14 días</p>
        </div>
      </div>
      <ul class="reasons">
        ${ai.reasons
          .map((r) => `<li class="${r.effect}"><span aria-hidden="true">${r.effect === "up" ? "↑" : "↓"}</span>${esc(r.text)}</li>`)
          .join("")}
      </ul>
      <button type="button" class="link-btn" data-go-ai>Ver cómo le ha ido al Piloto IA</button>
    </section>`;
}

async function loadAI() {
  const el = $("aiBody");
  if (el.querySelector(".error-state")) el.innerHTML = `<div class="row ghost tall"></div>`;
  try {
    const d = await api("/api/ai");
    el.innerHTML = renderAI(d);
    const ap = d.autopilot;
    drawChart($("aiChart"), [
      { values: ap.hold, color: "#8994A1", width: 2, dash: "4 4" },
      { values: ap.equity, color: "#17202B", width: 2.6 },
    ], {
      markers: ap.trades.map((t) => ({
        x: ap.dates.indexOf(t.date) / Math.max(1, ap.dates.length - 1),
        cls: t.type === "buy" ? "#1F7A6D" : "#B23A6B",
        hollow: t.type !== "buy",
      })),
    });
    bindRows(el);
  } catch (err) {
    showError(el, err, loadAI, "p");
  }
}

function renderAI(d) {
  const ap = d.autopilot;
  const ev = d.evaluation;
  const cap = ap.capital;
  const win = ap.final >= ap.hold_final;
  const holding = ap.holding_now || [];
  const today = (d.today || []).slice(0, 8);
  const weeks = ap.holdings_per_week || [];
  const cashFrom = (() => {
    let i = weeks.length;
    while (i > 0 && weeks[i - 1] === 0) i--;
    return i < weeks.length ? ap.dates[i * ap.rules.rebalance_days] : null;
  })();

  const status = holding.length
    ? `<div class="ai-status"><span class="pill big cheap">Invertido</span><div class="coins">${holding.map((h) => coinImg(h.id, h.symbol)).join("")}</div></div>`
    : `<div class="ai-status"><span class="pill big normal">En efectivo</span><span class="hint">Hoy ninguna cripto supera el ${Math.round(d.thresholds.buy * 100)}%</span></div>`;

  return `
    <div class="ai-grid">
      <div class="ai-main">
        <div class="ai-head">
          <h1 class="view-title">Piloto IA</h1>
          ${status}
        </div>
        <p class="hint">Con ${money(cap)} virtuales, del ${esc(day(ap.start))} al ${esc(day(ap.end))}, en semanas que no había visto:</p>
        <div class="sim-results">
          <div class="sim-card ${win ? "win" : ""}">
            <span class="ico" aria-hidden="true">${ICON_AI}</span>
            <small>Piloto IA</small><strong>${money(ap.final)}</strong>
            <span class="${ap.final >= cap ? "t-cheap" : "t-pricey"}">${pct((ap.final / cap - 1) * 100)}</span>
          </div>
          <div class="sim-card ${win ? "" : "win"}">
            <span class="ico" aria-hidden="true">${ICON.wait}</span>
            <small>Comprar y esperar</small><strong>${money(ap.hold_final)}</strong>
            <span class="${ap.hold_final >= cap ? "t-cheap" : "t-pricey"}">${pct((ap.hold_final / cap - 1) * 100)}</span>
          </div>
        </div>
        <div class="chart"><svg id="aiChart" viewBox="0 0 400 150" preserveAspectRatio="none" role="img" aria-label="Cartera del Piloto IA frente a comprar y esperar"></svg></div>
        <div class="legend"><span class="l-solid">Piloto IA</span><span class="l-dash">Esperando</span><span class="l-up">Compra</span><span class="l-down">Venta</span></div>

        <div class="weeks" aria-label="Criptos en cartera cada semana">
          ${weeks
            .map((n, i) => `<span class="${n ? "in" : "out"}" style="--n:${n / ap.rules.max_holdings}" title="${esc(day(ap.dates[i * ap.rules.rebalance_days]))}: ${n ? `${n} cripto${n > 1 ? "s" : ""}` : "efectivo"}"></span>`)
            .join("")}
        </div>
        <div class="weeks-legend"><span>${esc(day(ap.start))}</span><span>${cashFrom ? `En efectivo desde el ${esc(day(cashFrom))}` : "Cada barra es una semana"}</span><span>${esc(day(ap.end))}</span></div>
      </div>

      <div class="ai-side">
        <h2 class="sub-title">Hoy, según la IA</h2>
        <ol class="rows ai-rows">
          ${today
            .map((t) => {
              const act = ACTION[t.action];
              const pv = Math.round(t.probability * 100);
              return `
              <li><button type="button" class="row row-search" data-open="${esc(t.id)}">
                ${coinImg(t.id, t.symbol)}
                <span class="r-main">
                  <span class="r-name">${esc(t.name)}</span>
                  <span class="pbar" aria-hidden="true"><i class="${act.cls}" style="width:${pv}%"></i></span>
                </span>
                <span class="r-right"><span class="pill ${act.cls}">${act.label}</span><span class="r-chg">${pv}%</span></span>
              </button></li>`;
            })
            .join("")}
        </ol>

        <h2 class="sub-title">Boletín de la IA</h2>
        <div class="report">
          <div class="bar-row"><span>Acierta</span><div class="hbar"><i style="width:${(ev.accuracy * 100).toFixed(0)}%"></i></div><b>${Math.round(ev.accuracy * 100)}%</b></div>
          <div class="bar-row muted"><span>Decir siempre lo mismo</span><div class="hbar"><i style="width:${(ev.naive_accuracy * 100).toFixed(0)}%"></i></div><b>${Math.round(ev.naive_accuracy * 100)}%</b></div>
          <p class="hint"><span class="pill ${d.confidence === "high" ? "cheap" : d.confidence === "medium" ? "normal" : "warn"}">Confianza ${CONFIDENCE[d.confidence]}</span>
          ${d.confidence === "low" ? "Todavía no elige ganadoras mejor que el azar. Su fuerte es saber cuándo salir." : "Acierta más que una regla fija."}</p>
        </div>

        <details class="numbers">
          <summary>¿Cómo aprende?</summary>
          <p class="hint">Cada semana se vuelve a entrenar con todo lo que ya pasó: 12 meses de precios diarios de ${esc(ev.coins)} criptos de CoinMarketCap. Solo se evalúa en semanas que no había visto. Compra hasta ${esc(ap.rules.max_holdings)} criptos que superen el ${Math.round(d.thresholds.buy * 100)}% y cobra ${(ap.rules.fee * 100).toFixed(1)}% por operación.</p>
          <div class="legend"><span class="l-up">Empuja a comprar</span><span class="l-down">Empuja a evitar</span></div>
          <div class="weights">
            ${d.weights
              .slice(0, 8)
              .map((w) => `<div class="bar-row"><span>${esc(FEATURE_NAME[w.feature] || w.feature)}</span><div class="wbar ${w.weight >= 0 ? "pos" : "neg"}"><i style="width:${Math.min(100, Math.abs(w.weight) * 120)}%"></i></div></div>`)
              .join("")}
          </div>
          <p class="fineprint">Regresión logística · AUC ${esc(ev.auc.toFixed(2))} · ${esc(ev.test_rows)} predicciones evaluadas</p>
        </details>
      </div>
    </div>`;
}

const ICON_AI = '<svg viewBox="0 0 24 24"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/></svg>';
const FEATURE_NAME = {
  z30: "Distancia a su mes",
  z90: "Distancia a 3 meses",
  rsi: "RSI",
  pct90: "Posición en 90 días",
  ret1: "Ayer",
  ret7: "Última semana",
  ret30: "Último mes",
  vol30: "Volatilidad",
  dd90: "Caída desde el máximo",
  volratio: "Volumen",
  btc7: "Bitcoin, semana",
  btc30: "Bitcoin, mes",
};

/* ---------- Charts ---------- */
function drawChart(svg, lines, opts = {}) {
  const W = 400, H = 150, PX = 6, PY = 12;
  const all = lines.flatMap((l) => l.values).filter(Number.isFinite);
  if (all.length < 2) {
    svg.innerHTML = "";
    return null;
  }
  const min = Math.min(...all), max = Math.max(...all);
  const span = Math.max(max - min, Math.abs(max) * 1e-6, 1e-12);
  const x = (i, n) => PX + (i / Math.max(1, n - 1)) * (W - PX * 2);
  const y = (v) => H - PY - ((v - min) / span) * (H - PY * 2);

  const main = lines[lines.length - 1].values;
  const area = `M${x(0, main.length)},${H} ` + main.map((v, i) => `L${x(i, main.length).toFixed(1)},${y(v).toFixed(1)}`).join(" ") + ` L${x(main.length - 1, main.length)},${H} Z`;
  const paths = lines
    .map((l) => {
      const d = l.values.map((v, i) => `${i ? "L" : "M"}${x(i, l.values.length).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
      return `<path d="${d}" fill="none" stroke="${l.color}" stroke-width="${l.width || 2}" ${l.dash ? `stroke-dasharray="${l.dash}"` : ""} stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>`;
    })
    .join("");
  const markers = (opts.markers || [])
    .map((m) => {
      const i = Math.round(m.x * (main.length - 1));
      return `<circle cx="${x(i, main.length).toFixed(1)}" cy="${y(main[i]).toFixed(1)}" r="4" fill="${m.hollow ? "#fff" : m.cls}" stroke="${m.cls}" stroke-width="2.2" vector-effect="non-scaling-stroke"/>`;
    })
    .join("");

  svg.innerHTML = `
    <defs><linearGradient id="g${svg.id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#17202B" stop-opacity=".10"/><stop offset="1" stop-color="#17202B" stop-opacity="0"/></linearGradient></defs>
    <path d="${area}" fill="url(#g${svg.id})"/>${paths}${markers}
    <line class="guide" x1="0" x2="0" y1="0" y2="${H}" stroke="#17202B" stroke-opacity=".25" vector-effect="non-scaling-stroke" visibility="hidden"/>
    <circle class="pin" r="5" fill="#F5B43C" stroke="#17202B" stroke-width="2" vector-effect="non-scaling-stroke" visibility="hidden"/>`;
  return { x, y, n: main.length };
}

function drawPriceChart(series) {
  const svg = $("priceChart");
  const read = $("priceRead");
  if (!svg) return;
  if (series.length < 2) {
    read.textContent = "";
    return;
  }
  const values = series.map((p) => p.price);
  const g = drawChart(svg, [
    { values: series.map((p) => p.ma_20), color: "#8994A1", width: 1.4, dash: "3 4" },
    { values, color: "#17202B", width: 2.6 },
  ]);
  const first = series[0], last = series[series.length - 1];
  const idle = () => (read.innerHTML = `<span>${esc(day(first.date))}</span><span>☝ desliza</span><span>${esc(day(last.date))}</span>`);
  idle();
  const guide = svg.querySelector(".guide");
  const pin = svg.querySelector(".pin");
  const at = (clientX) => {
    const rect = svg.getBoundingClientRect();
    const rel = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(rect.width, 1)));
    const i = Math.round(rel * (g.n - 1));
    const cx = g.x(i, g.n), cy = g.y(values[i]);
    guide.setAttribute("x1", cx); guide.setAttribute("x2", cx); guide.setAttribute("visibility", "visible");
    pin.setAttribute("cx", cx); pin.setAttribute("cy", cy); pin.setAttribute("visibility", "visible");
    read.innerHTML = `<span>${esc(day(series[i].date))}</span><strong>${money(series[i].price)}</strong>`;
  };
  svg.addEventListener("pointermove", (e) => at(e.clientX));
  svg.addEventListener("pointerdown", (e) => at(e.clientX));
  svg.addEventListener("pointerleave", () => {
    guide.setAttribute("visibility", "hidden");
    pin.setAttribute("visibility", "hidden");
    idle();
  });
}

/* ---------- Alerts ---------- */
function setupAlerts() {
  const busy = async (btn, fn) => {
    btn.disabled = true;
    try {
      await fn();
    } catch (err) {
      toast(err.message);
    } finally {
      btn.disabled = false;
    }
  };
  $("btnSaveRules").addEventListener("click", (e) =>
    busy(e.currentTarget, async () => {
      await post("/api/alerts/rules", {
        ntfy_topic: $("ntfyTopic").value.trim(),
        drop_24h_threshold_pct: Number($("dropTh").value),
        min_probability_pct: Number($("minProb").value),
      });
      toast("Guardado");
    })
  );
  $("btnTestPush").addEventListener("click", (e) =>
    busy(e.currentTarget, async () => {
      const res = await post("/api/alerts/test-push", { ntfy_topic: $("ntfyTopic").value.trim(), symbol: "BTC" });
      browserNotify(res.title, res.body);
      const sent = (res.deliveries || []).filter((x) => x !== "in_app");
      toast(sent.length ? "Aviso enviado ✓" : "Escribe tu canal de ntfy");
      loadAlerts();
    })
  );
  $("btnEvaluate").addEventListener("click", (e) =>
    busy(e.currentTarget, async () => {
      const res = await post("/api/alerts/evaluate", { force_best_if_none: true, ntfy_topic: $("ntfyTopic").value.trim() || null });
      if (res.triggered?.length) browserNotify(res.triggered[0].title, res.triggered[0].body);
      toast(`${res.triggered_count} aviso${res.triggered_count === 1 ? "" : "s"} ✓`);
      renderHistory(res.history || []);
    })
  );
  $("btnBrowserPush").addEventListener("click", async () => {
    if (!("Notification" in window)) return toast("Este navegador no permite avisos");
    const perm = await Notification.requestPermission();
    toast(perm === "granted" ? "Activado ✓" : "Bloqueado por el navegador");
  });
}

function browserNotify(title, body) {
  if ("Notification" in window && Notification.permission === "granted") {
    new Notification(title, { body, icon: "/static/assets/icon-192.png?v=12" });
  }
}

async function loadAlerts() {
  try {
    const [data, health] = await Promise.all([api("/api/alerts"), api("/api/health")]);
    const r = data.rules || {};
    $("ntfyTopic").value = r.ntfy_topic || "";
    $("dropTh").value = r.drop_24h_threshold_pct ?? -5;
    $("minProb").value = r.min_probability_pct ?? 60;
    renderHistory(data.history || []);
    if (data.history?.[0]) $("pushPreview").textContent = data.history[0].title;
    const m = health.monitor || {};
    $("monitorStatus").innerHTML =
      m.interval_minutes > 0
        ? `<span class="live on"></span><span>Revisando cada ${esc(m.interval_minutes)} min</span>`
        : `<span class="live"></span><span>Revisión automática apagada</span>`;
  } catch (err) {
    $("monitorStatus").textContent = err.message;
  }
}

function renderHistory(items) {
  $("history").innerHTML = items
    .slice(0, 10)
    .map((h) => {
      const url = safeUrl(h.market_url);
      const when = new Date(h.timestamp).toLocaleString("es", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
      return `
        <li>
          ${coinImg(h.asset_id, h.symbol)}
          <div>
            <h3>${esc(h.title)}</h3>
            <div class="when">${esc(when)}</div>
            ${url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">Ver mercado</a>` : ""}
          </div>
        </li>`;
    })
    .join("");
}

/* ---------- API evidence ---------- */
async function loadCalls() {
  const el = $("calls");
  if (!el.children.length || el.querySelector(".error-state")) {
    el.innerHTML = `<li class="row ghost"></li><li class="row ghost"></li><li class="row ghost"></li>`;
  }
  try {
    let data = await api("/api/inspector");
    if (!(data.calls || []).length) {
      // Fresh server: load the market once so there are real calls to show.
      await api("/api/radar?limit=12");
      data = await api("/api/inspector");
    }
    const calls = data.calls || [];
    const isPlanGap = (c) => c.mode === "error" && /plan/i.test(JSON.stringify(c.sample_snippet || ""));

    // One card per endpoint: how it was answered, and its latest real response.
    const groups = new Map();
    for (const c of calls) {
      const g = groups.get(c.endpoint) || { endpoint: c.endpoint, live: 0, cache: 0, plan: 0, error: 0, credits: 0, last: null };
      if (isPlanGap(c)) g.plan++;
      else if (c.mode === "error") g.error++;
      else if (c.from_cache) g.cache++;
      else g.live++;
      g.credits += Number(c.credit_count) || 0;
      if (!g.last || (c.mode !== "error" && (g.last.mode === "error" || c.timestamp > g.last.timestamp))) g.last = c;
      groups.set(c.endpoint, g);
    }
    const cards = [...groups.values()].sort((a, b) => b.live + b.cache - (a.live + a.cache));

    const credits = calls.reduce((sum, c) => sum + (Number(c.credit_count) || 0), 0);
    $("apiStats").innerHTML = `
      <div><strong>${groups.size}</strong><small>endpoints</small></div>
      <div><strong>${calls.length}</strong><small>llamadas</small></div>
      <div><strong>${credits}</strong><small>créditos gastados</small></div>`;

    el.innerHTML = cards
      .map((g) => {
        const tags = [
          g.live ? `<span class="tag live">${g.live} en vivo</span>` : "",
          g.cache ? `<span class="tag">${g.cache} caché</span>` : "",
          g.plan ? `<span class="tag plan">${g.plan} fuera del plan</span>` : "",
          g.error ? `<span class="tag error">${g.error} error</span>` : "",
        ].join("");
        const when = g.last?.timestamp ? stamp(g.last.timestamp) : "";
        return `
          <li>
            <div class="c-top"><code>GET ${esc(g.endpoint)}</code></div>
            <div class="c-tags">${tags}</div>
            <details><summary class="c-meta">Última respuesta${when ? ` · ${esc(when)}` : ""}</summary>
              <div class="c-meta">${esc(JSON.stringify(g.last?.params || {}))}</div>
              <pre>${esc(JSON.stringify(g.last?.sample_snippet, null, 2))}</pre>
            </details>
          </li>`;
      })
      .join("") || `<li>Abre una cripto y vuelve aquí.</li>`;
  } catch (err) {
    $("apiStats").innerHTML = "";
    showError(el, err, loadCalls);
  }
}

/* ---------- Start ---------- */
wide.addEventListener("change", () => {
  const sheet = $("sheet");
  document.body.style.overflow = "";
  if (wide.matches) {
    if (state.detail) sheet.hidden = false;
    else if (state.radar?.assets?.length) openDetail(state.radar.assets[0].id);
  } else if (!sheet.classList.contains("open") || !state.detail) {
    sheet.hidden = true;
  }
});

window.addEventListener("DOMContentLoaded", () => {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  if (location.hash === "#detalle") history.replaceState(null, "", location.pathname);
  if (wide.matches) {
    // Desktop: show the detail panel's loading skeleton right away, not an empty half-screen.
    $("sheet").hidden = false;
    $("sheet").classList.add("open");
    $("dBody").innerHTML = `<div class="row ghost tall"></div><div class="row ghost tall"></div>`;
  }
  setupNav();
  setupSearch();
  setupSheet();
  setupAlerts();
  loadRadar();
  setInterval(() => document.visibilityState === "visible" && loadRadar(), 120000);
});
