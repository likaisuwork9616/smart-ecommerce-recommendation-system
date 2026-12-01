"use strict";

const element = (id) => document.getElementById(id);
const modeInfo = {
  browse: {
    title: "其他人也看了", shared: "共同瀏覽", popular: "熱門瀏覽榜",
    method: "兩件商品在越多次造訪中一起被瀏覽，這組配對的排名就越前面。",
  },
  cart: {
    title: "其他人也加入購物車", shared: "共同加購", popular: "熱門加購榜",
    method: "至少兩位訪客曾在各自的一次造訪中將這兩件商品加入購物車，才會列入共同加購榜。",
  },
  purchase: {
    title: "其他人也買了", shared: "共同購買", popular: "熱門購買榜",
    method: "至少兩位訪客曾在各自的一筆交易中買下這兩件商品，才會列入共同購買榜。",
  },
};
const sourceLabels = {
  cooccurrence: "共同瀏覽",
  coadd: "共同加購",
  cobuy: "共同購買",
  popular: "熱門補位",
};
const caseButtons = [...element("case-buttons").querySelectorAll("button")];
const modeButtons = [...element("mode-buttons").querySelectorAll("button")];
const params = new URLSearchParams(window.location.search);
const isProduct = params.has("item");
const from = params.get("from");
let selectedMode = [params.get("mode"), from, "browse"].find((mode) => Object.hasOwn(modeInfo, mode));
let comparePurchase = selectedMode === "purchase" && params.get("compare") === "coadd";
const originMode = Object.hasOwn(modeInfo, from) ? from : selectedMode;
const productOrigin = ["home-first-view", "returning-home", "returning-promotion", "view-to-cart"].includes(from) ? from : originMode;
let selectedKey = isProduct ? params.get("item") :
  caseButtons.find((button) => button.dataset.case === params.get("case"))?.dataset.case ?? "paired";
let entries;

if (isProduct) {
  element("demo").classList.add("product-detail");
  element("case-picker").hidden = true;
  element("examples-link").removeAttribute("aria-current");
  element("intro-label").hidden = true;
  element("title").textContent = "商品推薦";
  element("intro-copy").textContent = "切換瀏覽、加購與購買，查看這件商品的相關推薦。";
  element("selected-product").hidden = true;
  if (productOrigin === "home-first-view") {
    const url = new URL("../home-first-view/", location.href);
    if (params.get("changes") === "1") url.searchParams.set("changes", "1");
    const arm = params.get("arm");
    if (["baseline", "candidate"].includes(arm) && /^\d+$/.test(selectedKey)) url.hash = arm + "-" + selectedKey;
    const link = element("back-to-first-view");
    link.href = url.href;
    link.textContent = "回新訪客雙榜";
  } else if (productOrigin === "view-to-cart") {
    const url = new URL("../view-to-cart/", location.href);
    url.searchParams.set("panel", "replay");
    const caseId = params.get("case") === "cart_only" ? "cart_only" : "browse_only";
    url.searchParams.set("case", caseId);
    if (params.get("month") === "2015-07") url.searchParams.set("month", "2015-07");
    if (params.get("window") === "30_minutes") url.searchParams.set("window", "30_minutes");
    const arm = params.get("arm");
    const rank = params.get("rank");
    const back = element("back-to-view-to-cart");
    back.textContent = "回八月加購案例";
    if (["browse", "cart_fill"].includes(arm) && /^(?:[1-9]|10)$/.test(rank)) {
      url.hash = arm + "-" + rank;
      back.textContent += " · " + (arm === "browse" ? "瀏覽榜" : "加購榜") + "第 " + rank + " 名";
    } else if (/^(seed|target-\d+)$/.test(params.get("position"))) {
      url.hash = params.get("position");
      back.textContent += params.get("position") === "seed" ? " · 首看商品" : " · 實際加購商品";
    }
    back.href = url.href;
  } else if (productOrigin === "returning-home" || productOrigin === "returning-promotion") {
    const promotion = productOrigin === "returning-promotion";
    const url = new URL("../" + productOrigin + "/", location.href);
    const caseId = params.get("case");
    const arm = params.get("arm");
    const stage = params.get("stage");
    const rank = params.get("rank");
    const link = element("back-to-" + productOrigin);
    if (["gained", "lost"].includes(caseId)) {
      url.searchParams.set("case", caseId);
      const change = caseId === "gained" ? "新增" : "失去";
      link.textContent = `回${change}${promotion ? "首位" : ""}命中案例`;
      if (["baseline", "candidate"].includes(arm)) {
        const armName = arm === "baseline" ? "純熱門" : "共同瀏覽";
        if (promotion) url.searchParams.set("arm", arm);
        if (/^(?:[1-9]|10)$/.test(rank) && (!promotion || ["before", "after"].includes(stage))) {
          url.hash = (promotion ? stage : arm) + "-" + rank;
          const column = promotion ? (stage === "before" ? "榜前移前" : "榜前移後") : "";
          link.textContent += ` · ${armName}${column}第 ${rank} 名`;
        }
      }
    }
    link.href = url.href;
  } else {
    element("back-to-ranking").href = "../?ranking=" + originMode;
    element("back-to-ranking").textContent = "回" + modeInfo[originMode].popular;
  }
}

function make(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function purchaseWithCoadd(seed, purchase, cart) {
  const used = new Set([seed]);
  const result = [];
  for (const [rows, wanted] of [[purchase, "cobuy"], [cart, "coadd"], [purchase, "popular"]]) {
    for (const [item, source] of rows) {
      if (result.length === 10) return result;
      if (source !== wanted || used.has(item)) continue;
      used.add(item);
      result.push([item, source]);
    }
  }
  return result;
}

function renderPurchaseComparison(item, rankings) {
  const available = selectedMode === "purchase" && /^(?:[0-9]+|A|B)$/.test(item);
  const active = available && comparePurchase;
  element("purchase-compare-action").hidden = !available;
  const toggle = element("purchase-compare-toggle");
  toggle.setAttribute("aria-pressed", String(active));
  element("single-ranking").hidden = active;
  element("purchase-comparison").hidden = !active;
  if (!active) return;

  const original = rankings.purchase;
  const candidate = purchaseWithCoadd(item, original, rankings.cart);
  const originalItems = new Set(original.map(([id]) => id));
  const newItems = candidate.filter(([id]) => !originalItems.has(id)).length;
  const coadd = candidate.filter(([, source]) => source === "coadd").length;
  const same = original.every(([id, source], i) => candidate[i][0] === id && candidate[i][1] === source);
  const summary = same ? "兩榜十席的商品、名次與來源完全相同。"
    : `右榜有 ${coadd} 席來自直接共同加購配對，${newItems} 件商品原本沒有進入前十名。`;
  element("purchase-compare-summary").textContent = summary;
  const body = document.createDocumentFragment();
  original.forEach((slot, i) => {
    const row = document.createElement("tr");
    const rank = make("th", "rank-number", String(i + 1).padStart(2, "0"));
    rank.scope = "row";
    row.append(rank);
    for (const [id, source] of [slot, candidate[i]]) {
      const cell = row.insertCell();
      cell.append(make("span", "rank-item", "商品 " + id),
        make("span", "source " + source, source === "popular" ? "熱門購買" : sourceLabels[source]));
    }
    body.append(row);
  });
  element("purchase-compare-rows").replaceChildren(body);
  element("ranking-title").textContent = "購買補位對照";
  element("announcement").textContent = "商品 " + item + " 的兩張購買榜已顯示。" + summary;
}

function render() {
  const mode = modeInfo[selectedMode];
  const { item, rankings } = entries[selectedKey];
  const rows = rankings[selectedMode];
  const fallbackCount = rows.filter(([, source]) => source === "popular").length;
  const product = "商品 " + item;

  for (const button of caseButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.case === selectedKey));
  }
  for (const button of modeButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === selectedMode));
  }
  element("selected-product").textContent = product;
  if (isProduct) {
    element("title").textContent = product + " 的相關推薦";
    document.title = product + " 的相關推薦｜Retailrocket";
    element("method-copy").textContent = mode.method;
    element("product-method").hidden = false;
  }
  element("ranking-title").textContent = mode.title;
  element("ranking-caption").textContent = product + "的" + mode.title + "前十名";
  element("shared-count").textContent = mode.shared + " " + (rows.length - fallbackCount) + " 席";
  element("popular-count").textContent = "熱門補位 " + fallbackCount + " 席";

  const mix = document.createDocumentFragment();
  const body = document.createDocumentFragment();
  rows.forEach(([alias, source], index) => {
    const cssClass = source === "popular" ? "popular" : "shared";
    mix.append(make("span", cssClass, ""));
    const row = document.createElement("tr");
    row.insertCell().append(make("span", "rank-number", String(index + 1).padStart(2, "0")));
    row.insertCell().append(make("span", "rank-item", "商品 " + alias));
    row.insertCell().append(make("span", "source " + cssClass, sourceLabels[source]));
    body.append(row);
  });
  element("mix-track").replaceChildren(mix);
  element("ranking-rows").replaceChildren(body);

  let note = "前十名都有" + mode.shared + "支持。";
  if (!rows.length) {
    note = "這件商品缺少該榜所需的訓練紀錄，沒有可顯示的推薦。";
  } else if (fallbackCount === rows.length) {
    note = "這件商品的" + mode.shared + "榜為空，十席都依該情境的熱門榜補位。";
  } else if (fallbackCount > 0) {
    note = "先保留" + mode.shared + "的名次，再從該情境的熱門榜補滿十席。";
  }
  element("ranking-note").textContent = note;
  element("announcement").textContent = product + "的" + mode.title + "已顯示，" + note;
  renderPurchaseComparison(item, rankings);
}

function syncAddress() {
  const url = new URL(window.location.href);
  if (isProduct) {
    url.searchParams.set("from", productOrigin);
  } else {
    url.searchParams.set("case", selectedKey);
  }
  url.searchParams.set("mode", selectedMode);
  if (selectedMode === "purchase" && comparePurchase) url.searchParams.set("compare", "coadd");
  else url.searchParams.delete("compare");
  window.history.replaceState(null, "", url);
}
element("purchase-compare-toggle").addEventListener("click", () => {
  comparePurchase = !comparePurchase;
  render();
  syncAddress();
});

for (const button of caseButtons) {
  button.addEventListener("click", () => {
    selectedKey = button.dataset.case;
    render();
    syncAddress();
  });
}
for (const button of modeButtons) {
  button.addEventListener("click", () => {
    if (selectedMode !== button.dataset.mode) comparePurchase = false;
    selectedMode = button.dataset.mode;
    render();
    syncAddress();
  });
}

async function readEntries(filename) {
  const response = await fetch("../recommendation-demo/" + filename);
  if (!response.ok) throw new Error("Could not load rankings");
  return response.json();
}

async function load() {
  try {
    const extraFiles = ["returning-home-products.json", "returning-home-promotion-products.json"];
    if (productOrigin === "returning-promotion") extraFiles.reverse();
    const isOriginalCase = isProduct && ["A", "B"].includes(selectedKey);
    const files = !isProduct || isOriginalCase ? ["cases.json"] :
      (/^[AB]\d{2,}$/.test(selectedKey) ? ["view-cart-products.json"] : ["popular-products.json", ...extraFiles]);
    for (const file of files) {
      entries = await readEntries(file);
      if (isOriginalCase) entries = Object.fromEntries(Object.values(entries).map(card => [card.item, card]));
      if (Object.hasOwn(entries, selectedKey)) break;
    }
    if (!Object.hasOwn(entries, selectedKey)) {
      element("message").textContent = "找不到這件商品的公開推薦。請回到榜單選擇商品。";
      element("results").querySelector(".results-header").hidden = true;
      return;
    }
    render();
    element("ranking-content").hidden = false;
    element("message").hidden = true;
    for (const button of [...caseButtons, ...modeButtons]) button.disabled = false;
  } catch {
    element("message").textContent = "暫時無法載入展示榜單。請重新整理，或點開八月成效對照圖。";
  } finally {
    element("results").setAttribute("aria-busy", "false");
  }
}

load();
