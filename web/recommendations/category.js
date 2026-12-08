"use strict";
const el = id => document.getElementById(id);
const names = {direct_co_view: "直接共同瀏覽", category_popularity: "同類熱門補位", global_popularity: "全站熱門補位"};
let active;

function cell(slot) {
  const node = document.createElement("td");
  const source = document.createElement("small");
  source.textContent = names[slot.source];
  node.append("#" + slot.item_id, source);
  return node;
}

async function compare() {
  if (!el("form").reportValidity()) return;
  active?.abort();
  const request = new AbortController();
  active = request;
  const params = new URLSearchParams({item_id: el("seed").value, at: el("at").value + "Z"});
  history.replaceState(null, "", location.pathname + "?" + params);
  el("return").href = "/?" + new URLSearchParams({item_id: el("seed").value});
  el("results").setAttribute("aria-busy", "true");
  el("ranks").hidden = true;
  el("summary").textContent = "";
  el("status").textContent = "正在核對類別與榜單…";
  try {
    const response = await fetch("/api/category-preview?" + params, {signal: request.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "無法載入榜單。");
    if (active !== request) return;
    el("baseline").textContent = data.in_training ? "原共同瀏覽榜" : "全站熱門榜";
    const queriedAt = new Date(data.query_at_ms).toISOString().replace("T", " ").replace(/(?:\.000)?Z$/, " UTC");
    el("status").textContent = `商品 #${data.item_id} · ${queriedAt}`;
    el("rows").replaceChildren(...data.baseline.map((slot, index) => {
      const row = document.createElement("tr");
      const pos = document.createElement("th");
      pos.scope = "row";
      pos.textContent = slot.rank;
      row.append(pos, cell(slot), cell(data.candidate[index]));
      return row;
    }));
    const prior = data.in_training ? "此商品有訓練期瀏覽。" : "此編號沒有訓練期瀏覽。";
    let detail = `保留 ${data.direct_seats} 席直接配對，補入 ${data.category_seats} 席同類熱門。`;
    if (data.category_state === "direct_list_full") detail = "十席都由直接配對占滿，兩張榜相同。";
    else if (data.category_state !== "known") detail += "查詢時點之前沒有可用類別，空位依全站熱門排列。";
    el("summary").textContent = prior + detail;
    el("ranks").hidden = false;
  } catch (error) {
    if (active === request && error.name !== "AbortError") el("status").textContent = error.message;
  } finally {
    if (active === request) el("results").setAttribute("aria-busy", "false");
  }
}

el("form").addEventListener("submit", event => { event.preventDefault(); compare(); });
const query = new URLSearchParams(location.search);
const supplied = query.get("at");
if (supplied) {
  const time = new Date(supplied);
  el("at").value = /(?:Z|[+-]\d\d:\d\d)$/i.test(supplied) && Number.isFinite(time.valueOf())
    ? time.toISOString().slice(0, -1) : "";
}
el("seed").value = query.get("item_id") || "";
if (el("seed").value && el("form").checkValidity()) compare();
