"use strict";

const labels = {cobuy: "共同購買", coadd: "共同加購", popular: "熱門購買", category: "同類熱門", cross_category: "跨類購買"};
const titles = {
  "served-gain": "現行榜和同類榜都漏掉的同筆商品",
  "served-loss": "現行榜第 2 名的熱門商品在哪一步離開？",
  "august-gain": "共同加購補進同筆買的商品",
  "july-loss": "原本命中的熱門商品離開前十名",
  "cross-gain": "跨類席找回三張舊榜都漏掉的商品",
  "cross-loss": "跨類清單擠掉原同類榜的命中",
};
const byId = (id) => document.getElementById(id);
const data = new Map();
let request = 0;

function slotCell(slot) {
  const cell = document.createElement("td");
  cell.append("商品 " + slot.item);
  const source = document.createElement("small");
  source.textContent = labels[slot.source];
  if (slot.source === "coadd") source.className = "cart-source";
  cell.append(source);
  if (slot.source === "cross_category") {
    const support = document.createElement("small");
    support.className = "support";
    support.textContent = "目標類 " + slot.target_training_category + " · " + slot.supporting_training_visitors + " 位訓練訪客";
    cell.append(support);
  }
  if (slot.in_transaction_targets) {
    cell.classList.add("hit");
    const hit = document.createElement("strong");
    hit.textContent = "同筆有買";
    cell.append(hit);
  }
  return cell;
}

function rankText(arm) {
  const rank = arm.first_hit_rank;
  return rank === null ? "前十名未命中" : "第 " + rank + " 名首次命中商品 " + arm.slots[rank - 1].item;
}

function draw(record, basis) {
  const served = record.comparison === "served_cross";
  const cross = served || record.comparison === "cross_category";
  const same = served && basis === "same";
  const before = same ? record.same_category : record.baseline;
  const baseTitle = served ? (same ? "同類熱門榜" : "現行購買榜") : (cross ? "原同類榜" : "原購買榜");
  const newTitle = cross ? "跨類補位榜" : "加購補位榜";
  byId("basis").hidden = !served;
  for (const button of byId("basis").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String((button.dataset.basis === "same") === same));
  }
  byId("case-title").textContent = titles[record.case];
  byId("baseline-title").textContent = baseTitle;
  byId("candidate-title").textContent = newTitle;
  byId("seed").textContent = "商品 " + record.seed + (cross ? " · 種子類 " + record.seed_query_category : "");
  byId("targets").textContent = record.transaction_targets.map(item => "商品 " + item).join("、");
  byId("finding").textContent = served
    ? "現行購買榜" + rankText(record.baseline) + "，同類熱門榜" + rankText(record.same_category) + "，跨類補位榜" + rankText(record.candidate) + "。"
    : baseTitle + rankText(before) + "，" + newTitle + rankText(record.candidate) + "。";
  if (cross) {
    const n = record.candidate.slots.filter(slot => slot.source === "cross_category").length;
    byId("layers").textContent = n
      ? "候選榜先保留直接共同購買席，再補 " + n + " 席跨類商品。每席的人數是八月前曾在同筆交易買過種子類商品及該件目標商品的不同訪客數。剩餘席位依序補同類熱門與全站熱門。"
      : "這筆交易的跨類席為零。同類熱門補位已把原先命中的全站熱門商品擠出前十，最後兩張榜的十席相同。";
  } else {
    const prefix = record.preserved_purchase_seats
      ? "兩榜都保留原本的前 " + record.preserved_purchase_seats + " 席共同購買配對。"
      : "這件商品缺少共同購買配對，原榜十席全由熱門購買補入。";
    const popularSeats = record.candidate.slots.length - record.preserved_purchase_seats - record.inserted_cart_seats;
    const suffix = popularSeats ? "，再依原熱門購買順序補 " + popularSeats + " 席。" : "，十席都由配對填滿。";
    byId("layers").textContent = prefix + "加購補位榜排入 " + record.inserted_cart_seats + " 席共同加購" + suffix;
  }
  byId("ranks").replaceChildren(...before.slots.map((slot, index) => {
    const row = document.createElement("tr");
    const rank = document.createElement("th");
    rank.scope = "row";
    rank.textContent = String(slot.rank);
    row.append(rank, slotCell(slot), slotCell(record.candidate.slots[index]));
    return row;
  }));
  const month = record.month === "2015-08" ? "八月" : "七月";
  const summary = record.development_month;
  let which;
  if (served) {
    which = record.case === "served-gain"
      ? "其中有 " + summary.eligible_examples + " 筆只有跨類榜命中。"
      : "有 " + summary.eligible_examples + " 筆原先命中、改用同類熱門或跨類優先後都漏猜。";
  } else if (cross) {
    which = record.case === "cross-gain"
      ? "其中 " + summary.rescued_three_list_misses + " 筆原本在共同購買加熱門、共同加購補位、同類熱門補位三榜都未命中。"
      : "這是原同類榜猜中、前十名改排後失去的 " + summary.eligible_examples + " 筆之一。";
  } else {
    which = record.case === "august-gain"
      ? "本例取自原共同購買短榜的 " + summary.eligible_examples + " 筆新增命中。"
      : "這是當月唯一失去原命中的查詢。";
  }
  const counts = same ? summary.same_to_cross : summary;
  const scope = served ? " 筆目錄內可評分查詢，" : " 筆可評分的查詢，";
  byId("month-result").textContent = month + "有 " + summary.scored_queries.toLocaleString("zh-TW")
    + scope + newTitle + "相較" + baseTitle + "新增 " + counts.gained + " 筆、失去 " + counts.lost + " 筆命中。" + which;
}

async function showCase() {
  const serial = ++request;
  const wanted = new URL(location.href).searchParams.get("case");
  const selected = Object.hasOwn(titles, wanted) ? wanted : "august-gain";
  for (const button of document.querySelectorAll("[data-case]")) {
    button.setAttribute("aria-pressed", String(button.dataset.case === selected));
  }
  byId("cases").setAttribute("aria-busy", "true");
  try {
    if (!data.has(selected)) {
      const response = await fetch("./" + selected + ".json");
      if (!response.ok) throw new Error(String(response.status));
      data.set(selected, await response.json());
    }
    if (serial !== request) return;
    draw(data.get(selected), new URL(location.href).searchParams.get("basis"));
    byId("viewer").hidden = false;
    byId("message").hidden = true;
  } catch {
    if (serial !== request) return;
    byId("viewer").hidden = true;
    byId("message").textContent = "案例未能載入。請重新整理，或開啟頁尾的完整成效報告。";
    byId("message").hidden = false;
  } finally {
    if (serial === request) byId("cases").setAttribute("aria-busy", "false");
  }
}

for (const button of document.querySelectorAll("[data-case]")) {
  button.addEventListener("click", () => {
    const url = new URL(location.href);
    if (button.getAttribute("aria-pressed") !== "true") {
      url.searchParams.set("case", button.dataset.case);
      if (!button.dataset.case.startsWith("served-")) url.searchParams.delete("basis");
      history.pushState(null, "", url);
    }
    showCase();
  });
}
for (const button of document.querySelectorAll("[data-basis]")) {
  button.addEventListener("click", () => {
    if (button.getAttribute("aria-pressed") === "true") return;
    const url = new URL(location.href);
    if (button.dataset.basis === "same") url.searchParams.set("basis", "same");
    else url.searchParams.delete("basis");
    history.pushState(null, "", url);
    showCase();
  });
}
window.addEventListener("popstate", showCase);
showCase();
