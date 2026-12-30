// Same-origin, text-only integration. No browser persistence or audio capture.
const el = id => document.getElementById(id);
const endpoint = "/api/v1/sessions";
const controlNames = {
  pause: "잠깐 멈춤", help: "도와줘", regulate: "마음 조절 놀이", continue: "계속할래"
};
const saved = {none: "", saved: "연습한 내용을 한 줄로 남겼어.", skipped: "", failed: "기록을 저장하지 못했어."};
let view = null, pending = false, generation = 0;
let idleTimer, expiryTimer, lastActivity = 0;

// The prototype's six expression sheets, in PDF order.
const faceNames = {
  smile: "기본", listen: "듣는 중", cheer: "격려",
  neutral: "중립", calm: "차분", worry: "걱정"
};
const faces = {
  미소: "smile", 경청: "listen", 격려: "cheer", "카드 표정": "neutral",
  숫자: "neutral", "호흡 원": "calm", 정지: "calm", 공감: "calm"
};

function showFace(screen) {
  const concerned = ["27A", "28"].includes(screen?.stateId);
  const face = concerned ? "worry" : (faces[screen?.face] ?? "smile");
  const image = el("expression");
  const path = "/demo/faces/" + face + ".png";
  if (image.getAttribute("src") !== path) image.src = path;
  image.alt = "두리의 " + faceNames[face] + " 표정";
  image.dataset.face = face;
}

function addIcon(button, id) {
  if (!el("icon-" + id)) return;
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(icon.namespaceURI, "use");
  use.setAttribute("href", "#icon-" + id);
  icon.setAttribute("aria-hidden", "true");
  icon.append(use);
  button.prepend(icon);
}

function buttons(parent, items, kind) {
  el(parent).replaceChildren();
  for (const item of items) {
    const button = document.createElement("button");
    button.textContent = item.label;
    button.dataset.id = item.id;
    if (view?.stateId === "02" && ["guide", "finish"].includes(item.id)) {
      button.className = "minor";
    }
    addIcon(button, item.id);
    button.onclick = () => send(kind, item.id);
    el(parent).append(button);
  }
}

function scheduleIdle() {
  clearTimeout(idleTimer);
  if (view?.acceptsText && el("answer").value.trim()) return;
  if (view?.controls.includes("idle") && !pending) {
    idleTimer = setTimeout(() => send("control", "idle"), view.waitSec * 1000);
  }
}

function expireAt(date) {
  clearTimeout(expiryTimer);
  expiryTimer = setTimeout(() => render(null, "시간이 지나서 이야기를 닫았어."), Math.max(0, date - Date.now()));
}

function render(next, message = "다음에 또 만나!") {
  ++generation;
  pending = false;
  clearTimeout(expiryTimer);
  view = next;
  if (!view) lastActivity = 0;
  const state = view?.stateId;
  el("caption").textContent = view?.caption ?? message;
  el("caption").scrollTop = 0;
  el("form").hidden = !view?.acceptsText;
  el("restart").hidden = !!view;
  el("answer").value = "";
  el("status").textContent = saved[view?.saveStatus] || "";
  const controls = (view?.controls ?? []).filter(id => id !== "idle")
    .map(id => ({id, label:controlNames[id]}));
  // On the new home screen the common toolbar already offers regulation.
  const home = view?.choices.some(item => item.id === "journey") ?? false;
  const choices = (view?.choices ?? []).filter(item =>
    !(home && item.id === "regulate" && view.controls.includes("regulate")));
  el("controls").classList.toggle("highlight", !!view?.emphasizeHelp);
  el("choices").classList.toggle("word-game", !!view?.phase.startsWith("game"));
  const continuing = controls.filter(item => item.id === "continue");
  buttons("controls", controls.filter(item => item.id !== "continue"), "control");
  if (continuing.length) buttons("choices", continuing, "control");
  else buttons("choices", choices, "choice");
  el("choices").classList.toggle("home", home && !continuing.length);
  el("choices").classList.toggle("cards", ["06","07"].includes(state));
  showFace(view);
  // Leave room between the eyes for short responses. Longer forms need their own space.
  const simple = !view?.acceptsText && !["19","20"].includes(state)
    && choices.length <= 2 && choices.every(item => item.label.length <= 10)
    && el("caption").textContent.length <= 38;
  const main = document.querySelector("main");
  main.classList.toggle("full-face", simple);
  main.classList.toggle("menu", home && !continuing.length);
  showGame(view);
  if (view) expireAt(Date.parse(view.expiresAt));
  setPending(false);
}

function setPending(busy) {
  pending = busy;
  for (const b of document.querySelectorAll("button,input")) {
    b.disabled = busy && !(b.closest("#controls") && ["pause","help"].includes(b.dataset.id));
  }
  scheduleIdle();
}

async function sync(url, token) {
  const response = await fetch(url, {cache:"no-store"});
  if (response.status === 404 && token === generation) return render(null);
  if (!response.ok) throw new Error();
  const current = await response.json();
  if (token === generation) render(current);
}

async function start() {
  if (pending || view) return;
  const token = ++generation;
  setPending(true);
  el("caption").textContent = "잠깐만 기다려 줘.";
  el("restart").hidden = true;
  try {
    const response = await fetch(endpoint, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({nickname:"친구", dialogueVersion:"0.3"})
    });
    const data = await response.json();
    if (token !== generation) return;
    if (response.ok) render(data);
    else render(null, data.message ?? "잠시 후 다시 시작해 줘.");
  } catch {
    if (token === generation) render(null, "연결을 확인하고 다시 시작해 줘.");
  }
}

async function send(type, value) {
  if (!view) return;
  if (pending && !(type === "control" && ["pause","help"].includes(value))) return;
  const token = ++generation;
  const body = {eventId:crypto.randomUUID(), revision:view.revision, type, value};
  const url = endpoint + "/" + view.sessionId;
  setPending(true);
  el("status").textContent = "생각하고 있어…";
  try {
    const response = await fetch(url + "/events", {
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)
    });
    if (token !== generation) return;
    if (response.status === 204) return render(null);
    if (response.status === 404) return render(null, "시간이 지나서 이야기를 닫았어.");
    if (response.status === 409 || (view && response.status === 503)) return await sync(url,token);
    const data = await response.json();
    if (token !== generation) return;
    if (response.ok) return render(data);
    el("status").textContent = data.message;
  } catch {
    if (token !== generation) return;
    el("status").textContent = "연결을 확인해 줘.";
    if (view) {
      try { await sync(url,token); } catch { /* keep the expiry timer */ }
    }
  } finally {
    if (token === generation) setPending(false);
  }
}

el("form").onsubmit = e => {
  e.preventDefault();
  const text = el("answer").value.trim();
  if (!text) return el("answer").focus();
  send("text", text);
};
el("restart").onclick = start;
el("answer").oninput = activity;
async function activity() {
  if (!view) return;
  scheduleIdle();
  const now = Date.now();
  if (now - lastActivity < 10000) return;
  lastActivity = now;
  const token = generation;
  const url = endpoint + "/" + view.sessionId;
  try {
    const response = await fetch(url + "/activity",{method:"POST"});
    if (token !== generation) return;
    if (response.status === 404) return render(null);
    if (response.ok) {
      const refreshed = await fetch(url);
      if (refreshed.ok) {
        const current = await refreshed.json();
        if (token === generation) expireAt(Date.parse(current.expiresAt));
      }
    }
  } catch { /* Continue editing. The original expiry still applies. */ }
};
window.addEventListener("pagehide", () => {
  if (view) fetch(endpoint + "/" + view.sessionId, {method:"DELETE",keepalive:true}).catch(() => {});
  render(null);
});

// Device-only game progress is independent of server revision.
let count = 0;
function showGame(screen) {
  const state = screen?.stateId;
  const ring = el("breath");
  const counter = el("count");
  const counting = state === "20" && screen.phase === "active";
  ring.hidden = state !== "19";
  counter.hidden = !counting;
  if (state === "30") {
    for (const effect of ring.getAnimations()) effect.pause();
    return;
  }
  if (state !== "19") {
    for (const effect of ring.getAnimations()) effect.cancel();
  } else if (ring.getAnimations().length) {
    for (const effect of ring.getAnimations()) {
      if (effect.playState === "paused") effect.play();
    }
  } else {
    ring.animate([
      {transform:"scale(.48)",offset:0},
      {transform:"scale(1)",offset:3/7},
      {transform:"scale(.48)",offset:1}
    ],{duration:7000,iterations:3,fill:"forwards"});
  }
  if (!counting) count = 0;
  counter.textContent = count || "눌러서 세기";
}
el("count").onclick = () => {
  if (count < 10) el("count").textContent = ++count;
  activity();
};

start();
