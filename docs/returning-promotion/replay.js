"use strict";

const element = (id) => document.getElementById(id);
const product = (alias) => `商品 ${alias}`;
const caseButtons = [...document.querySelectorAll("button[data-case]")];
const armButtons = [...document.querySelectorAll("button[data-arm]")];
const armNames = { baseline: "純熱門榜", candidate: "共同瀏覽榜" };
const rankingRows = element("ranking-rows");

function firstHit(ranking, actual) {
  return ranking.findIndex((alias) => actual.includes(alias)) + 1;
}

function outcome(rank) {
  return rank ? `第 ${rank} 名命中` : "前十名未命中";
}

function illustratingArms(example, caseId) {
  return armButtons.filter((button) => {
    const ranking = example[button.dataset.arm];
    const before = firstHit(ranking.before, example.actual);
    const after = firstHit(ranking.after, example.actual);
    return caseId === "gained" ? before !== 1 && after === 1 : before === 1 && after !== 1;
  });
}

function itemCell(row, example, caseId, arm, stage, rank) {
  const alias = example[arm][stage][rank - 1];
  const cell = row.insertCell();
  const link = document.createElement("a");
  link.className = "rank-item product-link";
  link.id = `${stage}-${rank}`;
  link.href = "../products/?" + new URLSearchParams({
    item: alias, mode: "browse", from: "returning-promotion", case: caseId, arm, stage, rank,
  });
  link.textContent = product(alias);
  const phase = stage === "before" ? "前移前" : "前移後";
  link.setAttribute("aria-label", `${product(alias)}，${armNames[arm]}${phase}第 ${rank} 名，查看商品推薦`);
  cell.append(link);
  if (example.actual.includes(alias)) {
    cell.classList.add("recency-hit");
    const badge = document.createElement("span");
    badge.className = "hit-badge";
    badge.textContent = "命中";
    cell.append(badge);
  }
  if (alias === example.previous) {
    cell.classList.add("promoted-item");
    const prior = document.createElement("small");
    prior.className = "previous-item";
    prior.textContent = "上次看過";
    cell.append(prior);
  }
}

function render(cases) {
  const params = new URLSearchParams(location.search);
  const whichCase = caseButtons.find((button) => button.dataset.case === params.get("case")) ?? caseButtons[0];
  const caseId = whichCase.dataset.case;
  const example = cases[caseId];
  const matchingArms = illustratingArms(example, caseId);
  const whichArm = armButtons.find((button) => button.dataset.arm === params.get("arm")) ?? matchingArms[0];
  const arm = whichArm.dataset.arm;
  const { before, after } = example[arm];
  const beforeHit = firstHit(before, example.actual);
  const afterHit = firstHit(after, example.actual);
  const actual = example.actual.map(product).join("、");
  const gap = `約 ${example.gap_days.toFixed(2)} 天`;
  const event = whichCase.querySelector("strong").textContent;
  const caseTitle = (matchingArms.length > 1 ? "兩榜" : armNames[matchingArms[0].dataset.arm]) + event;

  element("case-label").textContent = `八月回訪 · ${caseTitle}`;
  element("previous").textContent = product(example.previous);
  element("gap").textContent = gap;
  element("actual").textContent = actual;
  element("before-outcome").textContent = outcome(beforeHit);
  element("after-outcome").textContent = outcome(afterHit);
  const originalLeader = before[0], newLeader = after[0];
  if (beforeHit === 1 && afterHit !== 1) {
    element("finding").textContent = `${product(newLeader)}提到榜首，原本首位命中的${product(originalLeader)}退到第 ${afterHit} 名。`;
  } else if (afterHit === 1 && beforeHit !== 1) {
    element("finding").textContent = `訪客回來又看了${product(newLeader)}。它從第十名提到第一名，新增首位命中。`;
  } else {
    element("finding").textContent = `這張榜前移前${outcome(beforeHit)}，前移後${outcome(afterHit)}。`;
  }
  element("caption").textContent = `${caseTitle}案例，${armNames[arm]}前移前後的名次與命中`;

  const rows = document.createDocumentFragment();
  for (let rank = 1; rank <= before.length; rank++) {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.className = "rank-number";
    heading.textContent = String(rank).padStart(2, "0");
    row.append(heading);
    itemCell(row, example, caseId, arm, "before", rank);
    itemCell(row, example, caseId, arm, "after", rank);
    rows.append(row);
  }
  rankingRows.replaceChildren(rows);
  for (const button of caseButtons) button.setAttribute("aria-pressed", String(button === whichCase));
  for (const button of armButtons) button.setAttribute("aria-pressed", String(button === whichArm));
  element("announcement").textContent = `${caseTitle}案例，${armNames[arm]}。上次看${product(example.previous)}，距月初${gap}。回訪第一眼看${actual}，前移前${outcome(beforeHit)}，前移後${outcome(afterHit)}。`;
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
  // Store the rendered defaults too, so browser Back has the full seat address.
  const destination = new URL(link.href);
  const url = new URL(location.href);
  url.searchParams.set("case", destination.searchParams.get("case"));
  url.searchParams.set("arm", destination.searchParams.get("arm"));
  url.hash = link.id;
  history.replaceState(history.state, "", url);
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) restoreSeat();
});

async function load() {
  try {
    const response = await fetch("../recommendation-demo/returning-home-promotion-cases.json");
    if (!response.ok) throw new Error("Could not load promotion cases");
    const cases = await response.json();
    for (const button of caseButtons) {
      const caseId = button.dataset.case;
      const example = cases[caseId];
      const arms = illustratingArms(example, caseId);
      const group = example.over_30_days ? "距月初超過 30 天" : "距月初 30 天以內";
      button.querySelector("[data-detail]").textContent = arms.length === 1 ? `${armNames[arms[0].dataset.arm]} · ${group}` : group;
    }
    render(cases);
    for (const button of [...caseButtons, ...armButtons]) {
      button.addEventListener("click", () => {
        if (button.getAttribute("aria-pressed") === "true") return;
        const url = new URL(location.href);
        const selectedCase = button.dataset.case ?? caseButtons.find((b) => b.getAttribute("aria-pressed") === "true").dataset.case;
        let arm = button.dataset.arm ?? armButtons.find((b) => b.getAttribute("aria-pressed") === "true").dataset.arm;
        if (button.dataset.case) {
          const illustrating = illustratingArms(cases[selectedCase], selectedCase);
          if (!illustrating.some((b) => b.dataset.arm === arm)) arm = illustrating[0].dataset.arm;
        }
        url.searchParams.set("case", selectedCase);
        url.searchParams.set("arm", arm);
        url.hash = "";
        history.pushState(null, "", url);
        render(cases);
      });
      button.disabled = false;
    }
    window.addEventListener("popstate", () => {
      render(cases);
      restoreSeat();
    });
    element("ranking-content").hidden = false;
    element("message").hidden = true;
    restoreSeat();
  } catch {
    element("message").textContent = "暫時無法載入案例。請重新整理，或查看七、八月成效對照圖。";
  } finally {
    element("rankings").setAttribute("aria-busy", "false");
  }
}

load();
