"use strict";

const el = id => document.getElementById(id);
const modes = {
  browse: {label: "瀏覽", route: "also-viewed", heading: "其他人也看了", count: "瀏覽次數"},
  cart: {label: "加購", route: "also-added", heading: "其他人也加入購物車", count: "加購次數"},
  purchase: {label: "購買", route: "also-bought", heading: "其他人也買了", count: "包含商品的交易數"},
};
const sources = {cooccurrence: "共同瀏覽", coadd: "共同加購", cobuy: "共同購買",
  cross_category: "跨類共同購買", category: "同類熱門購買", popularity: "熱門補位", popular: "熱門補位",
  recent_view: "最近瀏覽"};
const format = new Intl.NumberFormat("zh-TW");
const viewWindow = 30 * 60 * 1000;
const historyKey = "retailrocket-recent-views";
let recentViews = [];
let activeRequest;
let catalogRequest;

try {
  const saved = JSON.parse(sessionStorage.getItem(historyKey));
  if (Array.isArray(saved)) recentViews = saved;
} catch { /* A tab without storage can still compare products already opened in this page. */ }

function rememberView(item) {
  const now = Date.now();
  recentViews = recentViews.filter(view => view.item_id !== item && view.viewed_at_ms >= now - viewWindow);
  recentViews = [...recentViews, {item_id: item, viewed_at_ms: now}].slice(-100);
  try { sessionStorage.setItem(historyKey, JSON.stringify(recentViews)); } catch { /* Keep the in-memory history. */ }
}

function cartMessage(result) {
  if (result.reason === "replaced") {
    const recent = result.candidate[result.inserted_rank - 1];
    return `最近瀏覽的商品 #${recent.item_id} 排到第 ${recent.rank} 名，換下原末席 #${result.replaced_item_id}。`;
  }
  return {
    protected_tenth: "第十名有共同購買依據，兩張榜相同。",
    already_ranked: "最近瀏覽的商品已在前十名，兩張榜相同。",
    simultaneous_last_views: "最近一刻瀏覽了多件商品，兩張榜相同。",
  }[result.reason] || "加購前 30 分鐘內沒有符合條件的其他瀏覽，兩張榜相同。";
}

function loadCatalog() {
  if (!catalogRequest) {
    catalogRequest = fetch("/api/catalog-info").then(async response => {
      if (!response.ok) throw new Error("無法讀取目前資料模式，請重新整理。");
      const info = await response.json();
      const publicDemo = info.mode === "public_demo";
      const historicalLookup = !publicDemo && info.historical_lookup !== false;
      el("visitor-link").hidden = !historicalLookup;
      el("catalog-description").textContent = publicDemo
        ? `公開作品集模式 · ${info.product_count} 張商品卡。使用 pub- 展示代號，有連結的商品可繼續點入。`
        : info.description;
      el("catalog-description").hidden = false;
      if (publicDemo) {
        el("item").inputMode = "text";
        el("item").pattern = "pub-(?:[0-9]+|A|B)";
        el("item").placeholder = "例如 pub-06";
        el("item").setAttribute("list", "public-items");
        el("public-items").replaceChildren(...info.product_ids.map(id => new Option(id, id)));
      }
      return {publicItems: publicDemo ? new Set(info.product_ids) : null,
        crossCategory: info.cross_category_lookup ?? historicalLookup, cartPreview: info.cart_preview === true};
    }).catch(error => { catalogRequest = null; throw error; });
  }
  return catalogRequest;
}

function view() {
  const params = new URLSearchParams(location.search);
  const mode = params.get("scenario");
  const comparison = params.get("compare");
  return {mode: Object.hasOwn(modes, mode) ? mode : "browse", item: params.get("item_id"),
    compare: mode === "purchase" && ["coadd", "cross-category", "recent-views"].includes(comparison) ? comparison : null,
    asOf: params.get("as_of"), cartAt: params.get("cart_at"),
    basis: params.get("basis") === "current" ? "current" : "same"};
}

function address(mode, item, compare = null, asOf = null, basis = "same") {
  const url = new URL(location.pathname, location.origin);
  if (mode !== "browse") url.searchParams.set("scenario", mode);
  if (item !== null) url.searchParams.set("item_id", item);
  if (compare && mode === "purchase" && item !== null) {
    url.searchParams.set("compare", compare);
    if (compare === "cross-category" && asOf) url.searchParams.set("as_of", asOf);
    if (compare === "cross-category" && basis === "current") url.searchParams.set("basis", basis);
  }
  return url;
}

function navigate(url, focus, state = null) {
  if (url.href !== location.href) {
    history.replaceState({...history.state, focus}, "", location.href);
    history.pushState(state, "", url);
  }
  render();
}

function productLabel(mode, slot, canOpen, id) {
  const link = document.createElement(canOpen ? "a" : "span");
  link.textContent = "#" + slot.item_id;
  if (canOpen) {
    link.id = id;
    link.href = address(mode, slot.item_id);
    link.setAttribute("aria-label", `查看商品 ${slot.item_id} 的${modes[mode].label}推薦`);
  } else {
    link.className = "snapshot-item";
  }
  return link;
}

function comparisonRows(data) {
  return data.baseline.map((slot, index) => {
    const row = document.createElement("tr");
    const rank = document.createElement("th");
    rank.scope = "row";
    rank.textContent = slot.rank;
    row.append(rank);
    for (const arm of ["baseline", "candidate"]) {
      const seat = data[arm][index];
      const cell = row.insertCell();
      const source = document.createElement("span");
      source.className = "comparison-source";
      source.textContent = seat.source === "popular" ? "熱門購買" : sources[seat.source];
      if (seat.source === "coadd") source.classList.add("coadd-source");
      if (seat.source === "recent_view") source.classList.add("recent-source");
      cell.append(productLabel("purchase", seat, true, arm + "-" + seat.rank), source);
      if (seat.source === "cross_category") {
        const detail = document.createElement("small");
        detail.className = "cross-detail";
        detail.textContent = `月初類別 ${seat.target_training_category} · ${seat.supporting_training_visitors} 位訓練訪客支持`;
        cell.append(detail);
      }
    }
    return row;
  });
}

async function render(restoreFocus) {
  const {mode, item, compare, asOf, cartAt, basis} = view();
  const config = modes[mode];
  const popular = item === null;
  activeRequest?.abort();
  const controller = new AbortController();
  activeRequest = controller;
  el("item").value = item || "";
  el("title").textContent = popular ? `熱門${config.label}榜` : `商品 #${item} · ${config.heading}`;
  document.querySelectorAll("[data-mode]").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
  });
  el("home").href = address(mode, null);
  el("basis").textContent = popular ? config.count : "推薦依據";
  el("ranking").setAttribute("aria-busy", "true");
  el("table").hidden = true;
  el("comparison").hidden = true;
  el("compare-action").hidden = true;
  el("cart-action").hidden = true;
  el("cross-clock").hidden = true;
  el("note").textContent = "";
  let endpoint = popular ? "/api/popular-products?" + new URLSearchParams({scenario: mode}) :
    "/api/recommendations/" + config.route + "/" + encodeURIComponent(item);
  el("json-link").href = endpoint;
  el("json-link").hidden = false;
  el("json-divider").hidden = false;
  el("message").textContent = "正在讀取本機榜單…";
  try {
    const {publicItems, crossCategory, cartPreview} = await loadCatalog();
    if (activeRequest !== controller) return;
    if (!popular && !publicItems && !/^[0-9]{1,20}$/.test(item)) throw new Error("商品編號須為 1 至 20 碼數字。");
    if (!popular && publicItems && !publicItems.has(item)) throw new Error("此代號未收錄在公開商品卡中，請從熱門榜選取或輸入完整 pub- 代號。");
    const canCompare = !publicItems && !popular && mode === "purchase";
    const comparing = canCompare && (compare === "coadd" || (compare === "cross-category" && crossCategory)
      || (compare === "recent-views" && cartPreview)) && compare;
    const cross = comparing === "cross-category";
    const personal = comparing === "recent-views";
    if (canCompare) {
      el("compare-link").href = address(mode, item, comparing === "coadd" ? null : "coadd");
      el("compare-link").textContent = comparing === "coadd" ? "回到這件商品的原購買榜" : "比較共同加購補位";
      el("cross-link").hidden = !crossCategory;
      el("cross-link").href = address(mode, item, cross ? null : "cross-category");
      el("cross-link").textContent = cross ? "回到這件商品的原購買榜" : "比較跨類購買補位";
      el("cross-clock").hidden = !cross;
      // Keep the date control reachable even if a hand-typed deep link returns HTTP 422.
      if (cross) {
        el("compare-action").hidden = false;
        el("cross-basis").querySelector('input[value="' + basis + '"]').checked = true;
        const clock = new Date(asOf || "2015-08-01T00:00:00Z");
        el("query-clock").value = Number.isNaN(clock.getTime()) ? "" : clock.toISOString().slice(0, -1);
      }
    }
    if (comparing) {
      endpoint += "/compare-" + comparing;
      if (cross) {
        const query = new URLSearchParams();
        if (asOf) query.set("as_of", asOf);
        if (basis === "current") query.set("basis", basis);
        if (query.size) endpoint += "?" + query;
      }
      el("json-link").href = endpoint;
      el("json-link").hidden = personal;
      el("json-divider").hidden = personal;
      const heading = personal ? "加購後個人化推薦" : cross ? "跨類購買補位" : "購買補位";
      el("title").textContent = `商品 #${item} · ${heading}對照`;
    }
    const options = {signal: controller.signal};
    if (personal) {
      const addedAt = cartAt === null ? Date.now() : Number(cartAt);
      options.method = "POST";
      options.headers = {"Content-Type": "application/json"};
      options.body = JSON.stringify({added_at_ms: addedAt, views: history.state?.cartViews ?? recentViews});
    }
    const response = await fetch(endpoint, options);
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "查詢參數有誤，請檢查商品編號。");
    }
    if (activeRequest !== controller) return;
    el("compare-action").hidden = !canCompare;
    el("cart-action").hidden = !cartPreview || popular || personal;
    el("as-of").textContent = (data.training_end_exclusive || data.as_of).slice(0, 10) + " UTC";
    if (comparing) {
      el("compare-rows").replaceChildren(...comparisonRows(data));
      el("comparison").hidden = false;
      el("baseline-title").textContent = personal || (cross && basis === "current")
        ? "現行購買榜" : cross ? "原同類熱門補位榜" : "原購買榜";
      el("candidate-title").textContent = personal ? "加購後個人化候選" : cross ? "跨類購買補位榜" : "共同加購補位榜";
      const added = data.candidate.filter(slot => slot.source === (cross ? "cross_category" : "coadd")).length;
      el("message").textContent = personal ? cartMessage(data) : cross
        ? `查詢當時的商品類別：${data.seed_query_category ?? "未知"} · 兩榜各 ${data.baseline.length} 席，${added} 席跨類補位`
        : `兩榜各 ${data.baseline.length} 席 · ${added} 席採用直接共同加購配對`;
      el("note").textContent = personal ? "使用這個分頁加購前 30 分鐘內看過的商品，直接共同購買席優先。" : cross
        ? "兩榜保留直接共同購買的名次。右榜接著選入其他類別的商品，再以同類與全站熱門購買補滿。支持人數來自八月以前的同筆交易紀錄。"
        : "兩榜保留共同購買的原名次。右榜接著放入同一工作階段的共同加購商品，再依熱門購買順序補滿。";
    } else {
      if (cartPreview && !popular) rememberView(item);
      el("rows").replaceChildren(...data.recommendations.map(slot => {
        const row = document.createElement("tr");
        const rank = document.createElement("th");
        rank.scope = "row";
        rank.textContent = slot.rank;
        const product = row.insertCell();
        const canOpen = !publicItems || publicItems.has(slot.item_id);
        product.append(productLabel(mode, slot, canOpen, "seat-" + slot.rank));
        const basis = row.insertCell();
        basis.textContent = popular ? format.format(slot.count) : sources[slot.source];
        row.prepend(rank);
        return row;
      }));
      el("message").textContent = `共 ${data.recommendations.length} 件商品`;
      el("table").hidden = false;
      el("note").textContent = popular ? "點選商品後會開啟同一種類的商品推薦。"
        : "直接配對優先，其餘依各榜訓練期熱門度補位。";
    }
    if (restoreFocus) {
      const anchor = document.getElementById(restoreFocus);
      if (anchor) {
        anchor.focus({preventScroll: true});
        anchor.scrollIntoView({block: "nearest"});
      }
    }
  } catch (error) {
    if (activeRequest === controller && error.name !== "AbortError") {
      el("message").textContent = error instanceof TypeError ? "暫時無法連到本機 API，請重新查詢。" : error.message;
    }
  } finally {
    if (activeRequest === controller) el("ranking").setAttribute("aria-busy", "false");
  }
}

document.addEventListener("click", event => {
  const link = event.target.closest("#rows a, #compare-rows a, #compare-link, #cross-link, #home");
  if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  navigate(new URL(link.href), link.id);
});
document.querySelectorAll("[data-mode]").forEach(button => {
  button.id = "mode-" + button.dataset.mode;
  button.addEventListener("click", () => navigate(address(button.dataset.mode, view().item), button.id));
});
el("lookup").addEventListener("submit", event => {
  event.preventDefault();
  const current = view();
  navigate(address(current.mode, el("item").value, current.compare, current.asOf, current.basis), "item");
});
el("cart-preview").addEventListener("click", () => {
  const url = address("purchase", view().item, "recent-views");
  const addedAt = Date.now();
  url.searchParams.set("cart_at", addedAt);
  const cartViews = recentViews.filter(view => view.viewed_at_ms >= addedAt - viewWindow && view.viewed_at_ms < addedAt);
  navigate(url, "cart-preview", {cartViews});
});
el("cross-basis").addEventListener("change", event => {
  const current = view();
  navigate(address("purchase", current.item, "cross-category", current.asOf, event.target.value), event.target.id);
});
el("cross-clock").addEventListener("submit", event => {
  event.preventDefault();
  const value = el("query-clock").value;
  if (!value || !el("query-clock").checkValidity()) return;
  const clock = new Date(value + "Z").toISOString();
  const current = view();
  navigate(address("purchase", current.item, "cross-category", clock, current.basis), "apply-clock");
});
window.addEventListener("popstate", event => render(event.state?.focus));
render();
