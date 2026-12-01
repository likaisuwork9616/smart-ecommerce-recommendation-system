"use strict";

const element = id => document.getElementById(id);
const panels = ["funnel", "rankings", "replay"];
const monthNames = { "2015-07": "七月", "2015-08": "八月" };
const windowNames = { "30_minutes": "30 分鐘", "24_hours": "24 小時" };
const sourceNames = {
  co_browse: "直接共同瀏覽", popular_browse: "熱門瀏覽補位",
  co_add: "直接共同加購", popular_cart: "熱門加購補位"
};
const integer = new Intl.NumberFormat("zh-TW");
const percent = new Intl.NumberFormat("zh-TW", { style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2 });

function currentState() {
  const query = new URLSearchParams(location.search);
  return {
    panel: panels.includes(query.get("panel")) ? query.get("panel") : "funnel",
    month: query.get("month") === "2015-07" ? "2015-07" : "2015-08",
    window: query.get("window") === "30_minutes" ? "30_minutes" : "24_hours",
    case: query.get("case") === "cart_only" ? "cart_only" : "browse_only"
  };
}

function row(label, values) {
  const tr = document.createElement("tr");
  const th = document.createElement("th");
  th.scope = "row";
  th.textContent = label;
  tr.append(th);
  for (const value of values) {
    const td = tr.insertCell();
    td.textContent = value;
  }
  return tr;
}

function renderFunnel(state, month) {
  const stage = month.funnel[state.window];
  element("funnel-scope").textContent = monthNames[state.month] + "共有 " + integer.format(stage.view) +
    " 組「訪客 × 商品」可完整觀察。從首次瀏覽起追蹤 " + windowNames[state.window] + "。";
  element("funnel-rows").replaceChildren(...[
    ["首次瀏覽", stage.view], ["瀏覽後加購", stage.cart_after_view], ["加購後再購買", stage.purchase_after_cart]
  ].map(([label, count]) => row(label, [integer.format(count), percent.format(count / stage.view)])));
  element("funnel-interpretation").textContent = "在已加購的組合中，" +
    percent.format(stage.purchase_after_cart / stage.cart_after_view) + " 接著購買。同一期間另外有 " +
    integer.format(stage.purchase_without_ordered_cart) + " 組出現購買，但沒有觀察到先加購再購買的順序。";
}

function renderRankings(state, month) {
  const cohort = month.first_view;
  element("rankings-scope").textContent = monthNames[state.month] + "共有 " + integer.format(cohort.eligible) +
    " 位訪客可從首看追滿 30 分鐘，其中 " + integer.format(cohort.next_cart_contains_other_items) +
    " 人的下一次加購含其他商品。下表以這些人為分母。";
  element("arm-rows").replaceChildren(...[
    ["共同瀏覽＋熱門瀏覽補位", month.arms.browse], ["共同加購＋熱門加購補位", month.arms.cart_fill],
    ["純熱門加購", month.arms.cart_popular]
  ].map(([label, arm]) => row(label, [integer.format(arm.hits), percent.format(arm.hr_at_10), arm.mrr_at_10.toFixed(4)])));
  element("rankings-partition").textContent = "其餘人當中，" + integer.format(cohort.no_observed_next_cart) +
    " 人在觀察時間內沒有加購，" + integer.format(cohort.next_cart_only_seed) + " 人只加購首看商品。";
}

function productLink(item, arm, state, position, rank = null) {
  const link = document.createElement("a");
  const url = new URL("../products/", location.href);
  url.search = new URLSearchParams({
    item, mode: arm === "browse" ? "browse" : "cart", from: "view-to-cart",
    case: state.case, arm, month: state.month, window: state.window
  }).toString();
  if (rank === null) url.searchParams.set("position", position);
  else url.searchParams.set("rank", String(rank));
  link.href = url.href;
  link.id = position;
  link.textContent = "商品 " + item;
  link.addEventListener("click", event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const here = new URL(location.href);
    here.hash = link.id;
    history.replaceState(null, "", here);
  });
  return link;
}

function rankCell(td, slot, targets, arm, state) {
  td.append(productLink(slot.item, arm, state, arm + "-" + slot.rank, slot.rank));
  const source = document.createElement("small");
  source.textContent = sourceNames[slot.source];
  td.append(source);
  if (targets.includes(slot.item)) {
    td.className = "hit";
    const hit = document.createElement("strong");
    hit.textContent = "命中";
    td.append(hit);
  }
}

function renderReplay(example, state) {
  const scope = element("replay-scope");
  scope.replaceChildren("訪客首看", productLink(example.seed, "browse", state, "seed"), "，下一次加購");
  example.targets.forEach((item, index) => {
    if (index) scope.append("、");
    scope.append(productLink(item, "cart_fill", state, "target-" + index));
  });
  scope.append("。");
  function outcome(arm) {
    if (arm.hit_rank === null) return "前十名未命中";
    return "第 " + arm.hit_rank + " 名命中（" + sourceNames[arm.slots[arm.hit_rank - 1].source] + "）";
  }
  element("replay-hit").textContent = "瀏覽榜" + outcome(example.browse) +
    "，加購榜" + outcome(example.cart_fill) + "。";
  element("replay-rows").replaceChildren(...example.browse.slots.map((slot, index) => {
    const tr = row(String(slot.rank), []);
    rankCell(tr.insertCell(), slot, example.targets, "browse", state);
    rankCell(tr.insertCell(), example.cart_fill.slots[index], example.targets, "cart_fill", state);
    return tr;
  }));
}

function activate(data) {
  function render() {
    const state = currentState();
    const month = data.months[state.month];
    element("month").value = state.month;
    element("window").value = state.window;
    element("case").value = state.case;
    element("month-filters").hidden = state.panel === "replay";
    element("window-filter").hidden = state.panel !== "funnel";
    for (const button of document.querySelectorAll("[data-panel]")) {
      const selected = button.dataset.panel === state.panel;
      button.setAttribute("aria-pressed", String(selected));
      element(button.dataset.panel).hidden = !selected;
    }
    if (state.panel === "funnel") renderFunnel(state, month);
    if (state.panel === "rankings") renderRankings(state, month);
    if (state.panel === "replay") {
      renderReplay(data.cases[state.case], state);
      const seat = location.hash.slice(1);
      if (/^((browse|cart_fill)-(10|[1-9])|seed|target-\d+)$/.test(seat)) {
        requestAnimationFrame(() => {
          const link = element(seat);
          if (!link) return;
          link.focus({ preventScroll: true });
          link.scrollIntoView({ block: "center" });
        });
      }
    }
    const title = element(state.panel + "-title").textContent;
    element("announcement").textContent = state.panel === "replay" ? element("replay-hit").textContent :
      monthNames[state.month] + "，" + title + (state.panel === "funnel" ? "，" + windowNames[state.window] : "");
  }

  function setChoice(key, value) {
    if (currentState()[key] === value) return;
    const url = new URL(location.href);
    url.searchParams.set(key, value);
    url.hash = "";
    history.pushState(null, "", url);
    render();
  }
  for (const button of document.querySelectorAll("[data-panel]")) {
    button.addEventListener("click", () => setChoice("panel", button.dataset.panel));
  }
  for (const key of ["month", "window", "case"]) {
    element(key).addEventListener("change", event => setChoice(key, event.target.value));
  }
  window.addEventListener("popstate", render);
  window.addEventListener("pageshow", event => {
    if (event.persisted) render();
  });
  render();
  element("load-message").hidden = true;
  element("interactive").hidden = false;
}

async function load() {
  try {
    const response = await fetch("../recommendation-demo/view-cart-journey.json");
    if (!response.ok) throw new Error("Could not load development results");
    const data = await response.json();
    if (data.schema_version !== 1) throw new Error("Unsupported data version");
    activate(data);
  } catch {
    element("load-message").textContent = "無法載入開發結果。請重新整理，或從頁尾開啟 GitHub 報告。";
  } finally {
    element("study").setAttribute("aria-busy", "false");
  }
}

load();
