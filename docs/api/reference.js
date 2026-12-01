"use strict";

const picker = document.getElementById("case");
const statusLine = document.getElementById("status");

async function start() {
  try {
    const response = await fetch("./examples.json");
    if (!response.ok) throw new Error(String(response.status));
    const examples = await response.json();
    const byId = new Map(examples.map(example => [example.id, example]));
    const groups = new Map();
    picker.replaceChildren();
    for (const example of examples) {
      if (!groups.has(example.group)) {
        const group = document.createElement("optgroup");
        group.label = example.group;
        groups.set(example.group, group);
        picker.append(group);
      }
      groups.get(example.group).append(new Option(example.label, example.id));
    }

    function render() {
      const key = new URLSearchParams(location.search).get("example");
      const example = byId.get(key) || byId.get("browse-A");
      picker.value = example.id;
      document.getElementById("path").textContent = example.path;
      document.getElementById("command").textContent = 'curl.exe -i "http://127.0.0.1:8001' + example.path + '"';
      document.getElementById("http-status").textContent = "HTTP " + example.status;
      document.getElementById("payload").textContent = JSON.stringify(example.body, null, 2);
      statusLine.textContent = example.label + " · " + (example.status === 200 ? "成功回應" : "參數或商品代號錯誤");
    }

    picker.addEventListener("change", () => {
      const url = new URL(location.href);
      url.searchParams.set("example", picker.value);
      history.pushState(null, "", url);
      render();
    });
    window.addEventListener("popstate", render);
    render();
    picker.disabled = false;
    document.getElementById("result").hidden = false;
  } catch {
    statusLine.textContent = "無法載入回應，可從頁尾開啟全部範例 JSON。";
  } finally {
    document.getElementById("example").setAttribute("aria-busy", "false");
  }
}

start();
