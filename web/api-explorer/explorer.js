"use strict";

const el = id => document.getElementById(id);
const modes = {
  browse: {label: "瀏覽", route: "also-viewed", heading: "其他人也看了", count: "瀏覽次數"},
  cart: {label: "加購", route: "also-added", heading: "其他人也加入購物車", count: "加購次數"},
  purchase: {label: "購買", route: "also-bought", heading: "其他人也買了", count: "包含商品的交易數"},
};
const sources = {cooccurrence: "共同瀏覽", coadd: "共同加購", cobuy: "共同購買",
  popularity: "熱門補位", popular: "熱門補位"};
const format = new Intl.NumberFormat("zh-TW");
let activeRequest;
let catalogRequest;

function loadCatalog() {
  if (!catalogRequest) {
    catalogRequest = fetch("/api/catalog-info").then(async response => {
      if (!response.ok) throw new Error("無法讀取目前資料模式，請重新整理。");
      const info = await response.json();
      const publicDemo = info.mode === "public_demo";
      el("visitor-link").hidden = publicDemo;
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
      return publicDemo ? new Set(info.product_ids) : null;
    }).catch(error => { catalogRequest = null; throw error; });
  }
  return catalogRequest;
}

function view() {
  const params = new URLSearchParams(location.search);
  const mode = params.get("scenario");
  return {mode: Object.hasOwn(modes, mode) ? mode : "browse", item: params.get("item_id")};
}

function address(mode, item) {
  const url = new URL(location.pathname, location.origin);
  if (mode !== "browse") url.searchParams.set("scenario", mode);
  if (item !== null) url.searchParams.set("item_id", item);
  return url;
}

function navigate(url, focus) {
  if (url.href !== location.href) {
    history.replaceState({focus}, "", location.href);
    history.pushState(null, "", url);
  }
  render();
}

async function render(restoreFocus) {
  const {mode, item} = view();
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
  el("note").textContent = "";
  const endpoint = popular ? "/api/popular-products?" + new URLSearchParams({scenario: mode}) :
    "/api/recommendations/" + config.route + "/" + encodeURIComponent(item);
  el("json-link").href = endpoint;
  el("message").textContent = "正在讀取本機榜單…";
  try {
    const publicItems = await loadCatalog();
    if (activeRequest !== controller) return;
    if (!popular && !publicItems && !/^[0-9]{1,20}$/.test(item)) throw new Error("商品編號須為 1 至 20 碼數字。");
    if (!popular && publicItems && !publicItems.has(item)) throw new Error("此代號未收錄在公開商品卡中，請從熱門榜選取或輸入完整 pub- 代號。");
    const response = await fetch(endpoint, {signal: controller.signal});
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "查詢參數有誤，請檢查商品編號。");
    }
    if (activeRequest !== controller) return;
    el("rows").replaceChildren(...data.recommendations.map(slot => {
      const row = document.createElement("tr");
      const rank = document.createElement("th");
      rank.scope = "row";
      rank.textContent = slot.rank;
      const product = row.insertCell();
      const canOpen = !publicItems || publicItems.has(slot.item_id);
      const itemLabel = document.createElement(canOpen ? "a" : "span");
      itemLabel.textContent = "#" + slot.item_id;
      if (canOpen) {
        itemLabel.id = "seat-" + slot.rank;
        itemLabel.href = address(mode, slot.item_id);
        itemLabel.setAttribute("aria-label", `查看商品 ${slot.item_id} 的${config.label}推薦`);
      } else {
        itemLabel.className = "snapshot-item";
      }
      product.append(itemLabel);
      const basis = row.insertCell();
      basis.textContent = popular ? format.format(slot.count) : sources[slot.source];
      row.prepend(rank);
      return row;
    }));
    el("as-of").textContent = data.as_of.slice(0, 10) + " UTC";
    el("message").textContent = `共 ${data.recommendations.length} 件商品`;
    el("table").hidden = false;
    el("note").textContent = popular ? "點選商品後會開啟同一種類的商品推薦。"
      : "直接配對優先，其餘依各榜訓練期熱門度補位。";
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
  const link = event.target.closest("#rows a, #home");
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
  navigate(address(view().mode, el("item").value), "item");
});
window.addEventListener("popstate", event => render(event.state?.focus));
render();
