"use strict";

const el = id => document.getElementById(id);
const buttons = Array.from(document.querySelectorAll("[data-case]"));
let examples;
let active;

function state() {
  const params = new URLSearchParams(location.search);
  return {visitor: params.get("visitor_id"), when: params.get("as_of")};
}

function link(visitor, when) {
  const url = new URL("./", location.href);
  url.searchParams.set("visitor_id", visitor);
  url.searchParams.set("as_of", when);
  return url;
}

function choose(visitor, when) {
  const url = link(visitor, when);
  if (url.href !== location.href) history.pushState(null, "", url);
  render();
}

function row(slot) {
  const tr = document.createElement("tr");
  const rank = document.createElement("th");
  rank.scope = "row";
  rank.textContent = slot.rank;
  tr.append(rank);
  const product = document.createElement("a");
  product.id = "seat-" + slot.rank;
  product.href = "/?" + new URLSearchParams({item_id: slot.item_id});
  product.textContent = "#" + slot.item_id;
  product.addEventListener("click", event => {
    if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    history.replaceState({seat: product.id}, "", location.href);
  });
  tr.insertCell().append(product);
  tr.insertCell().textContent = slot.source === "cooccurrence" ? "共同瀏覽" : "熱門補位";
  return tr;
}

function restoreSeat() {
  const id = history.state?.seat;
  if (id) el(id)?.focus({preventScroll: false});
}

function showLookupPrompt() {
  el("status").textContent = "選取首看案例，或輸入訪客編號和時間以查詢。";
  el("list").setAttribute("aria-busy", "false");
}

async function render() {
  active?.abort();
  const {visitor, when} = state();
  const controller = new AbortController();
  active = controller;
  el("list").setAttribute("aria-busy", "true");
  el("table").hidden = true;
  el("json").hidden = true;
  el("basis").textContent = "";
  el("visitor").value = visitor || "";
  const instant = new Date(when || "");
  el("clock").value = Number.isNaN(instant.valueOf()) ? "" : instant.toISOString().slice(0,-1);
  for (const button of buttons) {
    button.setAttribute("aria-pressed", String(examples?.visitor_id === visitor && examples[button.dataset.case] === when));
  }
  try {
    if (!visitor || !when) {
      showLookupPrompt();
      return;
    }
    el("status").textContent = "正在讀取這個時點的瀏覽歷史…";
    const endpoint = "/api/recommendations/user/" + encodeURIComponent(visitor) + "?" + new URLSearchParams({as_of: when});
    const response = await fetch(endpoint, {signal: controller.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "請檢查訪客編號與八月觀察時點。");
    if (active !== controller) return;
    el("rows").replaceChildren(...data.recommendations.map(row));
    el("status").textContent = "截至 " + data.as_of + "，看過 " + data.distinct_viewed_items.toLocaleString("zh-TW") +
      " 件不同商品，其中 " + data.history_items_with_pairs.toLocaleString("zh-TW") + " 件有共同瀏覽配對。";
    el("basis").textContent = data.history_items_with_pairs ? "點商品編號可看該商品的三種推薦。瀏覽器上一頁會回到這一席。"
      : "此時可用的共同瀏覽配對為零，十席依訓練期熱門瀏覽排序。";
    el("table").hidden = false;
    el("json").href = endpoint;
    el("json").hidden = false;
    restoreSeat();
  } catch (error) {
    if (active === controller && error.name !== "AbortError") {
      el("status").textContent = error instanceof TypeError ? "無法連到本機服務，請重試。" : error.message;
    }
  } finally {
    if (active === controller) el("list").setAttribute("aria-busy", "false");
  }
}

async function start() {
  const initial = state();
  if (initial.visitor || initial.when) render();
  try {
    const response = await fetch("./examples.json");
    if (!response.ok) throw new Error();
    examples = await response.json();
    for (const button of buttons) {
      button.disabled = false;
      button.addEventListener("click", () => choose(examples.visitor_id, examples[button.dataset.case]));
    }
    const current = state();
    if (!active && !current.visitor && !current.when) {
      if (el("visitor").value.trim() || el("clock").value) {
        showLookupPrompt();
      } else {
        history.replaceState(null, "", link(examples.visitor_id, examples.after));
        render();
      }
    } else {
      for (const button of buttons) {
        button.setAttribute("aria-pressed", String(examples.visitor_id === current.visitor && examples[button.dataset.case] === current.when));
      }
    }
  } catch {
    el("example-status").textContent = "暫時讀不到首看案例，可改用下方欄位查詢。";
    if (!active) showLookupPrompt();
  }
}

el("lookup").addEventListener("submit", event => {
  event.preventDefault();
  const when = new Date(el("clock").value + "Z").toISOString();
  choose(el("visitor").value, when);
});
window.addEventListener("popstate", render);
window.addEventListener("pageshow", event => { if (event.persisted) restoreSeat(); });
start();
