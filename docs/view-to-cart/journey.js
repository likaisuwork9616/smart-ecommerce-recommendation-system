"use strict";

const element = id => document.getElementById(id);
const panels = ["funnel", "rankings", "replay", "purchase", "next-order"];
const orderBasis = {current: "現行購買榜", same: "同類購買補位榜", cart: "共同加購榜"};
const comparisons = {
  cart_vs_purchase: ["共同加購榜", "現行購買榜"],
  cross_vs_purchase: ["跨類購買榜", "現行購買榜"],
  cross_vs_cart: ["跨類購買榜", "共同加購榜"]
};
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
    case: query.get("case") === "cart_only" ? "cart_only" : "browse_only",
    order_case: query.get("order_case") === "loss" ? "loss" : "gain",
    order_basis: Object.hasOwn(orderBasis, query.get("order_basis")) ? query.get("order_basis") : "current",
    contrast: Object.hasOwn(comparisons, query.get("contrast")) ? query.get("contrast") : "cart_vs_purchase"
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

function signed(value, digits) {
  return (value > 0 ? "+" : "") + (value === 0 ? 0 : value).toFixed(digits);
}

function renderPurchase(state, data, extra) {
  const {month, contrast} = state;
  const study = data?.months?.[month];
  element("purchase-results").hidden = !study;
  if (!study) {
    element("purchase-scope").textContent = "交易結果載入失敗。可重新整理，或開啟下方的對照圖與報告。";
    return;
  }
  const n = study.scored;
  const cross = extra?.months?.[month];
  element("purchase-scope").textContent = monthNames[month] + "有 " + integer.format(study.first_carts) +
    " 位訪客加購商品，" + integer.format(study.eligible) + " 人的首次單件加購可追滿 30 分鐘。" +
    "下一筆交易買了其他商品的 " + integer.format(n) + " 人是各榜共同的評分分母。";
  const arms = [["熱門購買", "popular_purchase"], ["共同購買＋熱門購買補位", "purchase_fill"],
    ["共同加購＋熱門加購補位", "cart_fill"]];
  if (cross) arms.push(["跨類購買優先補位", "cross_purchase"]);
  element("purchase-arms").replaceChildren(...arms.map(([label, key]) => {
    const arm = key === "cross_purchase" ? cross : study.arms[key];
    return row(label, [integer.format(arm.hits), percent.format(arm.hits / n), arm.mrr.toFixed(4)]);
  }));
  element("purchase-coverage").textContent = "全部可追蹤者中，" + integer.format(study.covered_eligible) +
    " 人能拿到十件推薦。可評分的 " + integer.format(n) + " 人中，" + integer.format(study.covered_scored) +
    " 人各榜都有十件，其餘空榜計為未命中。";
  const pair = contrast === "cart_vs_purchase" ? study.cart_vs_purchase :
    cross?.vs_reference[contrast === "cross_vs_cart" ? "cart_fill" : "purchase_fill"];
  element("contrast").value = contrast;
  element("purchase-effects-table").hidden = !pair;
  element("purchase-concentration").hidden = !pair || contrast === "cart_vs_purchase";
  if (pair) {
    const [candidate, baseline] = comparisons[contrast];
    const net = pair.gained - pair.lost;
    element("purchase-paired").textContent = "只有" + candidate + "猜中 " + integer.format(pair.gained) +
      " 人，只有" + baseline + "猜中 " + integer.format(pair.lost) + " 人，淨" + (net < 0 ? "減 " : "增 ") +
      integer.format(Math.abs(net)) + " 人。";
    const bounds = (interval, digits) => interval.map(value => signed(value, digits)).join(" 至 ");
    element("purchase-effects").replaceChildren(
      row("命中率差", [signed(100 * net / n, 2), bounds(pair.hit_rate_ci_pp, 2)]),
      row("MRR@10 差", [signed(pair.mrr_delta, 4), bounds(pair.mrr_ci, 4)])
    );
    if (contrast !== "cart_vs_purchase") {
      element("purchase-concentration").textContent = "新增命中分布在 " + pair.distinct_gained_products +
        " 件首先猜中的商品，單件最多占 " + pair.most_gained_from_one +
        " 人。輪流從答案中拿掉任一件實際購買商品，最少仍淨增 " + pair.worst_net_without_one + " 人。";
    }
  } else {
    element("purchase-paired").textContent = "跨類榜資料未能載入。請重新整理，或開啟下方的跨類成效圖。";
  }
  const groups = [
    ["首次加購同時有多件", "multiple_first_cart_items", false],
    ["月底前不足完整 30 分鐘", "incomplete_follow_up", false],
    ["30 分鐘內沒有下一筆交易", "no_next_transaction", false],
    ["多筆交易同時開始", "tied_first_transactions", false],
    ["第一筆交易的末件跨過觀察窗", "transaction_extends_past_horizon", false],
    ["只買加購原商品", "only_seed", false],
    ["原商品與其他商品一起買", "seed_and_other", true],
    ["只買其他商品", "other_only", true]
  ];
  element("purchase-roster").replaceChildren(...groups.map(([label, key, scored]) =>
    row(label, [integer.format(study.outcomes[key]), scored ? "是" : "否"])));
}

function productLink(item, arm, state, position, rank = null) {
  const url = new URL("../products/", location.href);
  url.search = new URLSearchParams({
    item, mode: arm === "browse" ? "browse" : "cart", from: "view-to-cart",
    case: state.case, arm, month: state.month, window: state.window
  }).toString();
  if (rank === null) url.searchParams.set("position", position);
  else url.searchParams.set("rank", String(rank));
  return linkedItem(item, position, url);
}

function nextOrderLink(item, mode, state, position) {
  const url = new URL("../products/", location.href);
  url.search = new URLSearchParams({item, mode, from: "next-order", order_case: state.order_case,
    order_basis: state.order_basis, position}).toString();
  return linkedItem(item, position, url);
}

function linkedItem(item, position, url) {
  const link = document.createElement("a");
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

function renderNextOrder(state, data) {
  const name = state.order_case, basis = state.order_basis;
  const example = data?.cases?.[name], comparison = data?.comparisons?.[basis];
  element("order_case").value = name;
  element("order_basis").value = basis;
  element("order-content").hidden = !example || !comparison;
  if (!example || !comparison) {
    element("order-scope").textContent = "案例載入失敗。請重新整理，或從下方開啟整月成效。";
    return;
  }
  const {rankings, other_purchased, next_order_after_ms} = example;
  const elapsed = Math.floor(next_order_after_ms / 1000);
  const elapsedText = Math.floor(elapsed / 60) + " 分 " + elapsed % 60 + " 秒";
  const scope = element("order-scope");
  scope.replaceChildren("訪客先將", nextOrderLink(example.cart_item, "cart", state, "order-seed"),
    " 加入購物車，約 " + elapsedText + " 後下單。下一筆交易" +
    (example.also_bought_cart_item ? "買了原商品，還買了 " : "買了其他商品 "));
  other_purchased.forEach((item, index) => {
    if (index) scope.append("、");
    scope.append(nextOrderLink(item, "purchase", state, "order-target-" + (index + 1)));
  });
  scope.append("。");
  const left = rankings[basis], right = rankings.cross;
  const outcome = rank => rank === null ? "前十名未命中" : "第 " + rank + " 名命中";
  element("order-hit").textContent = orderBasis[basis] + outcome(left.first_hit) + "，跨類購買補位榜" +
    outcome(right.first_hit) + "。";
  element("order-basis-title").textContent = orderBasis[basis];
  function cell(td, seat, arm) {
    const labels = {coadd: "共同加購", cobuy: "共同購買", category: "同類熱門購買",
      cross_category: "跨類共同購買", popular: arm === "cart" ? "熱門加購" : "熱門購買"};
    const side = arm === "cross" ? "after" : "before";
    td.append(nextOrderLink(seat.item, arm === "cart" ? "cart" : "purchase", state, "order-" + side + "-" + seat.rank));
    const source = document.createElement("small");
    source.textContent = labels[seat.source] + (seat.source === "cross_category" ?
      " · " + seat.supporting_visitors + " 位訓練訪客" : "");
    td.append(source);
    if (seat.hit) {
      td.className = "hit";
      const hit = document.createElement("strong");
      hit.textContent = "實際買入";
      td.append(hit);
    }
  }
  element("order-rows").replaceChildren(...left.seats.map((seat, index) => {
    const tr = row(String(seat.rank), []);
    cell(tr.insertCell(), seat, basis);
    cell(tr.insertCell(), right.seats[index], "cross");
    return tr;
  }));
  element("order-population").textContent = "八月 " + data.population.scored + " 位可評分訪客中，" +
    orderBasis[basis] + "命中 " + comparison.baseline_hits + " 人，跨類購買補位榜命中 " +
    comparison.candidate_hits + " 人。逐人比較，跨類新增 " + comparison.gained + " 人、失去 " + comparison.lost + " 人。";
}

function activate(data, purchases, crossPurchase, nextOrders) {
  function render() {
    const state = currentState();
    const month = data.months[state.month];
    element("month").value = state.month;
    element("window").value = state.window;
    element("case").value = state.case;
    element("month-filters").hidden = ["replay", "next-order"].includes(state.panel);
    element("window-filter").hidden = state.panel !== "funnel";
    for (const button of document.querySelectorAll("[data-panel]")) {
      const selected = button.dataset.panel === state.panel;
      button.setAttribute("aria-pressed", String(selected));
      element(button.dataset.panel).hidden = !selected;
    }
    if (state.panel === "funnel") renderFunnel(state, month);
    if (state.panel === "rankings") renderRankings(state, month);
    if (state.panel === "purchase") renderPurchase(state, purchases, crossPurchase);
    if (state.panel === "next-order") renderNextOrder(state, nextOrders);
    if (state.panel === "replay") renderReplay(data.cases[state.case], state);
    if (state.panel === "replay" || state.panel === "next-order") {
      const seat = location.hash.slice(1);
      const position = state.panel === "replay" ? /^((browse|cart_fill)-(10|[1-9])|seed|target-\d+)$/ :
        /^order-((before|after)-(10|[1-9])|seed|target-[1-9]\d*)$/;
      if (position.test(seat)) {
        requestAnimationFrame(() => {
          const link = element(seat);
          if (!link) return;
          link.focus({ preventScroll: true });
          link.scrollIntoView({ block: "center" });
        });
      }
    }
    const title = element(state.panel + "-title").textContent;
    element("announcement").textContent = state.panel === "next-order" ? element("order-hit").textContent :
      state.panel === "replay" ? element("replay-hit").textContent :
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
  for (const key of ["month", "window", "case", "contrast", "order_case", "order_basis"]) {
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

async function readSummary(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("Could not load development results");
  const data = await response.json();
  if (data.schema_version !== 1) throw new Error("Unsupported data version");
  return data;
}

async function load() {
  try {
    const [data, purchases, crossPurchase, nextOrders] = await Promise.all([
      readSummary("../recommendation-demo/view-cart-journey.json"), readSummary("./purchase-summary.json").catch(() => null),
      readSummary("./cross-purchase-summary.json").catch(() => null),
      readSummary("./next-order-replays.json").catch(() => null)
    ]);
    activate(data, purchases, crossPurchase, nextOrders);
  } catch {
    element("load-message").textContent = "無法載入開發結果。請重新整理，或從頁尾開啟 GitHub 報告。";
  } finally {
    element("study").setAttribute("aria-busy", "false");
  }
}

load();
