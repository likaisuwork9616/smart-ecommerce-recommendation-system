"use strict";

const labels = {cobuy: "共同購買", coadd: "共同加購", popular: "熱門購買"};
const titles = {
  "august-gain": "共同加購補進同筆買的商品",
  "july-loss": "原本命中的熱門商品離開前十名",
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

function draw(record) {
  byId("case-title").textContent = titles[record.case];
  byId("seed").textContent = "商品 " + record.seed;
  byId("targets").textContent = record.transaction_targets.map(item => "商品 " + item).join("、");
  byId("finding").textContent = "原購買榜" + rankText(record.baseline)
    + "，加購補位榜" + rankText(record.candidate) + "。";
  const prefix = record.preserved_purchase_seats
    ? "兩榜都保留原本的前 " + record.preserved_purchase_seats + " 席共同購買配對。"
    : "這件商品缺少共同購買配對，原榜十席全由熱門購買補入。";
  const popularSeats = record.candidate.slots.length - record.preserved_purchase_seats - record.inserted_cart_seats;
  const suffix = popularSeats ? "，再依原熱門購買順序補 " + popularSeats + " 席。" : "，十席都由配對填滿。";
  byId("layers").textContent = prefix + "加購補位榜排入 " + record.inserted_cart_seats + " 席共同加購" + suffix;
  byId("ranks").replaceChildren(...record.baseline.slots.map((slot, index) => {
    const row = document.createElement("tr");
    const rank = document.createElement("th");
    rank.scope = "row";
    rank.textContent = String(slot.rank);
    row.append(rank, slotCell(slot), slotCell(record.candidate.slots[index]));
    return row;
  }));
  const month = record.case === "august-gain" ? "八月" : "七月";
  const summary = record.development_month;
  const which = record.case === "august-gain"
    ? "本例取自原共同購買短榜的 " + summary.eligible_examples + " 筆新增命中。"
    : "這是當月唯一失去原命中的查詢。";
  byId("month-result").textContent = month + "有 " + summary.scored_queries.toLocaleString("zh-TW")
    + " 筆可評分的查詢，補入共同加購後新增 " + summary.gained + " 筆、失去 " + summary.lost + " 筆命中。" + which;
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
    draw(data.get(selected));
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
      history.pushState(null, "", url);
    }
    showCase();
  });
}
window.addEventListener("popstate", showCase);
showCase();
