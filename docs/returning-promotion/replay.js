"use strict";

const element = (id) => document.getElementById(id);
const product = (alias) => `商品 ${alias}`;
const caseButtons = [...document.querySelectorAll("button[data-case]")];
const armButtons = [...document.querySelectorAll("button[data-arm]")];
const armNames = { baseline: "純熱門榜", candidate: "共同瀏覽榜" };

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

function itemCell(row, alias, example) {
  const cell = row.insertCell();
  const name = document.createElement("span");
  name.className = "rank-item";
  name.textContent = product(alias);
  cell.append(name);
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
  for (const [index, alias] of before.entries()) {
    const row = document.createElement("tr");
    const rank = document.createElement("th");
    rank.scope = "row";
    rank.className = "rank-number";
    rank.textContent = String(index + 1).padStart(2, "0");
    row.append(rank);
    itemCell(row, alias, example);
    itemCell(row, after[index], example);
    rows.append(row);
  }
  element("ranking-rows").replaceChildren(rows);
  for (const button of caseButtons) button.setAttribute("aria-pressed", String(button === whichCase));
  for (const button of armButtons) button.setAttribute("aria-pressed", String(button === whichArm));
  element("announcement").textContent = `${caseTitle}案例，${armNames[arm]}。上次看${product(example.previous)}，距月初${gap}。回訪第一眼看${actual}，前移前${outcome(beforeHit)}，前移後${outcome(afterHit)}。`;
}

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
        history.pushState(null, "", url);
        render(cases);
      });
      button.disabled = false;
    }
    window.addEventListener("popstate", () => render(cases));
    element("ranking-content").hidden = false;
    element("message").hidden = true;
  } catch {
    element("message").textContent = "暫時無法載入案例。請重新整理，或查看七、八月成效對照圖。";
  } finally {
    element("rankings").setAttribute("aria-busy", "false");
  }
}

load();
