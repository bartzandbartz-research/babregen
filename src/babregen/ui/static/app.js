// SPDX-FileCopyrightText: 2026 bartzbeielstein
// SPDX-License-Identifier: AGPL-3.0-or-later

// Shows the parts that the program makes and escapes, and sends back what is pressed.
"use strict";

const part = (name) => document.getElementById(name);
let running = null;

async function send(address, body) {
  const reply = await fetch(address, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return reply.json();
}

function enable(on) {
  part("ask").querySelectorAll("button, input").forEach((e) => (e.disabled = !on));
}

async function answer(choice, reason, picked) {
  const asked = part("ask").querySelector("section");
  enable(false);
  const reply = await send("answer", {
    turn: Number(asked.dataset.turn),
    id: asked.dataset.id,
    choice,
    reason,
    picked,
  });
  if (reply.problem) {
    enable(true);
    asked.querySelector(".problem").textContent = reply.problem;
  }
}

part("ask").addEventListener("click", (event) => {
  if (event.target.closest("button[data-hush]")) send("hush", {});
  const button = event.target.closest("button[data-choice], button[data-several], button[data-change]");
  if (!button) return;
  if (button.dataset.change) {
    answer("change", "", [button.dataset.change]);
  } else if (button.dataset.several) {
    const picked = [...part("ask").querySelectorAll("input:checked")].map((b) => b.value);
    answer(picked[0] || "", "", picked);
  } else if (button.dataset.reason) {
    part("ask").querySelectorAll("button").forEach((b) => b.classList.remove("picked"));
    button.classList.add("picked");
    const form = part("ask").querySelector("form.reason");
    form.hidden = false;
    form.reason.focus();
  } else {
    answer(button.dataset.choice, "", []);
  }
});

part("ask").addEventListener("submit", (event) => {
  event.preventDefault();
  if (event.target.question) return answer("ask", event.target.question.value, []);
  const picked = part("ask").querySelector("button.picked");
  answer(picked.dataset.choice, event.target.reason.value, []);
});

document.querySelector("main").addEventListener("click", async (event) => {
  const chosen = event.target.closest("a[data-at], button[data-compare]");
  if (!chosen) return;
  event.preventDefault(), event.stopPropagation();
  const body = chosen.dataset.compare ? { compare: true } : { at: chosen.dataset.at };
  const reply = await send("open", body);
  const away = part("again").textContent === "babregen page" ? "" : ": this page was started for another machine (--away), and no babregen page MACHINE runs there to open files"; // prettier-ignore
  if (!reply.opened && !chosen.nextSibling?.data?.startsWith(" VS Code")) chosen.after(` VS Code did not open${away}. The file is ${reply.path}.`);
}, true);

// A border between two parts is dragged to make one larger and the other smaller.
document.querySelectorAll(".bar").forEach((bar) => {
  bar.onpointerup = () => (bar.onpointermove = null);
  bar.onpointerdown = (down) => {
    bar.setPointerCapture(down.pointerId);
    bar.onpointermove = (move) => {
      const left = part("left"), box = left.getBoundingClientRect();
      const width = Math.max(200, Math.min(move.clientX - box.left, innerWidth - 200));
      if (bar.id === "wide") document.querySelector("main").style.gridTemplateColumns = `${width}px auto minmax(0, 1fr)`;
      else left.style.setProperty("--high", `${Math.max(40, Math.min(move.clientY - box.top, box.height - 120))}px`);
    };
  };
});

part("stop").addEventListener("click", () => {
  if (running !== "rebuild" || confirm("The rebuild that runs now is repeated next time. Stop?")) {
    send("stop", {});
  }
});

const events = new EventSource("events");
events.addEventListener("state", (event) => {
  const { state, html, can_answer, machine } = JSON.parse(event.data);
  if (machine) {
    part("again").textContent = `babregen page ${machine}`;
    part("where").textContent = "on this machine";
  }
  running = state.running && state.running.what;
  for (const [name, content] of Object.entries(html)) {
    part(name).innerHTML = content;
  }
  const talk = part("talk"), said = talk.lastElementChild; // the start of a tall last block
  if (("talk" in html || "ask" in html) && said) talk.scrollTop = Math.min(talk.scrollHeight, said.offsetTop - talk.offsetTop);
  const last = "ask" in html && part("ask").querySelector(".thinking, .qa:last-of-type");
  if (last) last.scrollIntoView({ block: "nearest" });
  const project = state.project && machine ? `${state.project} on ${machine}` : state.project;
  const name = project ? `${project} - babregen` : "babregen";
  part("name").textContent = name;
  part("status").textContent = state.status || "";
  document.title = (can_answer && state.decision ? "Needs you: " : "") + name;
});
events.onopen = () => {
  part("gone").hidden = true;
  part("stop").disabled = false;
};
events.onerror = () => {
  part("gone").hidden = false;
  part("stop").disabled = true;
};
