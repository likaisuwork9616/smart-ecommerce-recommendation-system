"use strict";

const element = (id) => document.getElementById(id);
const product = (alias) => `商品 ${alias}`;
const choices = [...element("case-buttons").querySelectorAll("button[data-case]")];
const rankingRows = element("ranking-rows");

function outcome(ranking, actual) {
  const firstRank = ranking.findIndex((alias) => actual.includes(alias)) + 1;
  return firstRank ? `第 ${firstRank} 名命中` : "前十名未命中";
}

function productCell(row, example, caseId, arm, rank) {
  const { actual, previous } = example;
  const alias = example[arm][rank - 1];
  const cell = row.insertCell();
  const link = document.createElement("a");
  link.className = "rank-item product-link";
  link.id = arm + "-" + rank;
  link.href = "../products/?" + new URLSearchParams({
    item: alias, mode: "browse", from: "returning-home", case: caseId, arm, rank,
  });
  link.textContent = product(alias);
  const armName = arm === "baseline" ? "純熱門留席榜" : "共同瀏覽留席榜";
  link.setAttribute("aria-label", `${product(alias)}，${armName}第 ${rank} 名，查看商品推薦`);
  cell.append(link);
  if (actual.includes(alias)) {
    cell.className = "recency-hit";
    const badge = document.createElement("span");
    badge.className = "hit-badge";
    badge.textContent = "命中";
    cell.append(badge);
  }
  if (alias === previous) {
    const note = document.createElement("small");
    note.className = "previous-item";
    note.textContent = "上次看過";
    cell.append(note);
  }
}

function render(button, example) {
  const { previous, actual, baseline, candidate } = example;
  const title = button.querySelector("strong").textContent;
  const actualProducts = actual.map(product).join("、");
  const baselineOutcome = outcome(baseline, actual);
  const candidateOutcome = outcome(candidate, actual);
  element("case-label").textContent = title;
  element("previous").textContent = product(previous);
  element("actual").textContent = actualProducts;
  element("baseline-outcome").textContent = baselineOutcome;
  element("candidate-outcome").textContent = candidateOutcome;

  const rows = document.createDocumentFragment();
  for (let rank = 1; rank <= baseline.length; rank++) {
    const row = document.createElement("tr");
    const rankHeading = document.createElement("th");
    rankHeading.scope = "row";
    rankHeading.className = "rank-number";
    rankHeading.textContent = String(rank).padStart(2, "0");
    row.append(rankHeading);
    productCell(row, example, button.dataset.case, "baseline", rank);
    productCell(row, example, button.dataset.case, "candidate", rank);
    rows.append(row);
  }
  rankingRows.replaceChildren(rows);
  for (const choice of choices) choice.setAttribute("aria-pressed", String(choice === button));
  element("announcement").textContent = `${title}。上次看的是${product(previous)}，回訪第一眼看的是${actualProducts}。純熱門留席榜${baselineOutcome}，共同瀏覽留席榜${candidateOutcome}。`;
}

function restoreSeat() {
  const link = element(location.hash.slice(1));
  if (link?.matches("a.product-link") && rankingRows.contains(link)) {
    link.focus({ preventScroll: true });
    link.scrollIntoView({ block: "nearest" });
  }
}

rankingRows.addEventListener("click", (event) => {
  const link = event.target.closest("a.product-link");
  if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  // Save the exact seat in this history entry so browser Back also restores it.
  const url = new URL(location.href);
  url.searchParams.set("case", new URL(link.href).searchParams.get("case"));
  url.hash = link.id;
  history.replaceState(history.state, "", url);
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) restoreSeat();
});

async function load() {
  try {
    const response = await fetch("../recommendation-demo/returning-home-cases.json");
    if (!response.ok) throw new Error("Could not load returning visitor cases");
    const cases = await response.json();
    const caseParam = new URLSearchParams(location.search).get("case");
    const selected = choices.find((button) => button.dataset.case === caseParam) ?? choices[0];
    render(selected, cases[selected.dataset.case]);
    for (const button of choices) {
      const caseId = button.dataset.case;
      button.querySelector("[data-count]").textContent = `八月共 ${cases[caseId].count.toLocaleString("zh-TW")} 人`;
      button.addEventListener("click", () => {
        render(button, cases[caseId]);
        const url = new URL(location.href);
        url.searchParams.set("case", caseId);
        url.hash = "";
        history.replaceState(history.state, "", url);
      });
      button.disabled = false;
    }
    element("ranking-content").hidden = false;
    element("message").hidden = true;
    restoreSeat();
  } catch {
    element("message").textContent = "暫時無法載入回放。請重新整理，或查看七、八月成效對照圖。";
  } finally {
    element("rankings").setAttribute("aria-busy", "false");
  }
}

load();
