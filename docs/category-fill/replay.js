"use strict";

const caseTitles = {
  cold_gain: "冷商品首次有同類推薦命中",
  warm_gain: "暖商品保留直接配對，補進下一件",
  warm_loss: "暖商品改補同類，原本的命中被擠掉",
};
const sourceNames = {
  direct_co_view: "直接共同瀏覽",
  category_popularity: "同類熱門補位",
  global_popularity: "全站熱門補位",
};

function rankText(rank) {
  return rank == null ? "前十名未命中" : `第 ${rank} 名命中`;
}

function rankingCell(slot) {
  const cell = document.createElement("td");
  const source = document.createElement("small");
  source.textContent = sourceNames[slot.source];
  cell.append(`商品 ${slot.item}`, source);
  if (slot.is_target) {
    cell.classList.add("hit");
    const target = document.createElement("strong");
    target.textContent = "實際下一件";
    cell.append(target);
  }
  return cell;
}

function start(cases) {
  const get = (id) => document.getElementById(id);
  function draw() {
    const requested = new URL(location.href).searchParams.get("case");
    const key = Object.hasOwn(cases, requested) ? requested : "cold_gain";
    const item = cases[key];
    const cold = item.baseline.kind === "global_on_cold";
    document.querySelectorAll("button[data-case]").forEach(button => {
      button.setAttribute("aria-pressed", String(key === button.dataset.case));
    });
    get("heading").textContent = caseTitles[key];
    const context = cold
      ? "這件商品在訓練期沒有瀏覽紀錄，基準用全站熱門補滿十席。"
      : `前 ${item.protected_direct_count} 席是直接共同瀏覽，兩張榜完整保留。`;
    get("scope").textContent = `訪客正在看商品 ${item.seed}。${context}候選榜有 ${item.category_seats} 席由同類熱門補入。`;
    get("outcome").textContent = `實際下一件是商品 ${item.targets.join("、")}。基準${rankText(item.baseline.hit_rank)}，候選${rankText(item.candidate.hit_rank)}。`;
    get("before").textContent = cold ? "全站熱門補位" : "原共同瀏覽榜";
    get("rows").replaceChildren(...item.baseline.slots.map((slot, index) => {
      const row = document.createElement("tr");
      const rank = document.createElement("th");
      rank.scope = "row";
      rank.textContent = String(slot.rank);
      row.append(rank, rankingCell(slot), rankingCell(item.candidate.slots[index]));
      return row;
    }));
  }
  document.querySelectorAll("button[data-case]").forEach(button => {
    button.addEventListener("click", () => {
      const url = new URL(location.href);
      if (button.getAttribute("aria-pressed") === "true") return;
      url.searchParams.set("case", button.dataset.case);
      history.pushState(null, "", url);
      draw();
    });
  });
  window.addEventListener("popstate", draw);
  draw();
  get("viewer").hidden = false;
  get("message").hidden = true;
}

fetch("./data.json")
  .then(response => {
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  })
  .then(data => start(data.cases))
  .catch(() => {
    document.getElementById("message").textContent = "案例載入失敗，可重新整理，或從頁尾開啟成效圖。";
  })
  .finally(() => document.getElementById("study").setAttribute("aria-busy", "false"));
