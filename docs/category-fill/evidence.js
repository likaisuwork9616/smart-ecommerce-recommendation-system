"use strict";
const scopeText = {
  cold: ["冷商品接著被瀏覽時，同類榜多猜中多少？", "查詢商品在訓練期沒有瀏覽紀錄。基準給全站熱門十件，候選用同類熱門優先補滿。"],
  warm: ["暖商品保留直接配對，改補同類有幫助嗎？", "查詢商品在訓練期已有瀏覽紀錄。基準沿用共同瀏覽及全站熱門補位，候選保留直接席，只改其餘席位。"],
  cart: ["剛加了一件商品，能猜中下一次加購嗎？", "每次加購按商品查詢，須在同一瀏覽與加購工作階段內有下一次其他商品可評。共同加購席保留，兩榜分別補全站熱門、同類熱門。"],
  purchase: ["同筆交易裡，能猜中一起買的其他商品嗎？", "每筆交易依各個種子商品分別查詢，有同交易其他商品才計分。原共同購買直接席保留，兩榜分別補全站熱門、同類熱門。"],
};
const el = id => document.getElementById(id);
const integer = new Intl.NumberFormat("zh-TW");
const signed = (value, digits) => (value > 0 ? "+" : "") + value.toFixed(digits).replace("-", "−");

function addRow(list, label, text, detail) {
  const dt = document.createElement("dt");
  dt.textContent = label;
  const dd = document.createElement("dd");
  dd.textContent = text;
  if (detail) {
    const small = document.createElement("small");
    small.textContent = detail;
    dd.append(small);
  }
  list.append(dt, dd);
}

function monthCard(month, data) {
  const section = document.createElement("article");
  section.className = "month-result";
  const heading = document.createElement("h3");
  heading.textContent = Number(month.slice(-2)) + " 月";
  const population = document.createElement("p");
  population.textContent = `${integer.format(data.queries)} 筆可評查詢 · ${integer.format(data.visitors)} 位訪客`;
  const stats = document.createElement("dl");
  addRow(stats, "基準 → 候選命中次數", `${integer.format(data.baseline_hits)} → ${integer.format(data.candidate_hits)}`);
  addRow(stats, "新增／失去", `${integer.format(data.gained)}／${integer.format(data.lost)} 筆`, `淨增 ${integer.format(data.net)} 筆`);
  for (const [label, value, ci, decimals] of [
    ["命中率差（個百分點）", data.hit_rate_delta_pp, data.hit_rate_ci_pp, 3],
    ["MRR@10 差", data.mrr_delta, data.mrr_ci, 5],
  ]) {
    addRow(stats, label, signed(value, decimals), `95% 區間 ${signed(ci[0], decimals)} ～ ${signed(ci[1], decimals)}`);
  }
  const link = document.createElement("a");
  link.textContent = "查看本月原始報告";
  link.href = "https://github.com/likaisuwork9616/smart-ecommerce-recommendation-system/blob/main/" + data.report;
  section.append(heading, population, stats, link);
  return section;
}

fetch("./scores.json").then(response => {
  if (!response.ok) throw new Error("missing data");
  return response.json();
}).then(data => {
  function render() {
    const requested = new URL(location.href).searchParams.get("scope");
    const scope = Object.hasOwn(scopeText, requested) ? requested : "cold";
    [el("question").textContent, el("scope").textContent] = scopeText[scope];
    document.querySelectorAll("[data-scope]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.scope === scope));
    });
    const months = Object.entries(data[scope]);
    el("months").replaceChildren(...months.map(([month, values]) => monthCard(month, values)));
    el("status").textContent = `已顯示 ${months.length} 個開發月。`;
  }
  document.querySelectorAll("[data-scope]").forEach(button => {
    button.addEventListener("click", () => {
      if (button.getAttribute("aria-pressed") === "true") return;
      const url = new URL(location.href);
      url.searchParams.set("scope", button.dataset.scope);
      history.pushState(null, "", url);
      render();
    });
  });
  window.addEventListener("popstate", render);
  render();
}).catch(() => { el("status").textContent = "暫時無法載入資料，可直接開啟下方成效圖。"; })
  .finally(() => el("comparison").setAttribute("aria-busy", "false"));
