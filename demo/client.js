// Same-origin, text-only integration. No browser persistence or audio capture.
const el = id => document.getElementById(id);
const endpoint = "/api/v1/sessions";
const controlNames = {
  pause: "잠깐 멈춤", help: "도와줘", regulate: "마음 조절 놀이", continue: "계속할래"
};
const saved = {none: "", saved: "연습한 내용을 한 줄로 남겼어.", skipped: "", failed: "기록을 저장하지 못했어."};
let view = null, pending = false, generation = 0;
let idleTimer, expiryTimer, lastActivity = 0;

function buttons(parent, items, kind) {
  el(parent).replaceChildren();
  for (const item of items) {
    const button = document.createElement("button");
    button.textContent = item.label;
    button.dataset.id = item.id;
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

function render(next, message = "") {
  ++generation;
  pending = false;
  clearTimeout(expiryTimer);
  view = next;
  if (!view) lastActivity = 0;
  const state = view?.stateId;
  el("intro").hidden = !!view;
  el("caption").textContent = view?.caption ?? "어떤 별명으로 시작할까?";
  el("presets").hidden = !!view;
  el("form").hidden = !!view && !view.acceptsText;
  el("submit").textContent = view ? "말다했어" : "시작하기  →";
  el("answer").value = "";
  el("answer").maxLength = view ? 1000 : 16;
  el("answer").placeholder = view ? "여기에 답해 줘" : "별명을 적어 줘";
  el("answer").setAttribute("aria-label",view ? "내 이야기" : "별명");
  for (const b of document.querySelectorAll("#presets button")) b.classList.remove("selected");
  el("status").textContent = message || saved[view?.saveStatus] || "";
  buttons("choices", view?.choices ?? [], "choice");
  buttons("controls", (view?.controls ?? []).filter(k => k !== "idle")
    .map(id => ({id,label:controlNames[id]})), "control");
  el("pup").classList.toggle("sleep", ["19","30"].includes(state));
  el("pup").classList.toggle("calm", ["경청","공감"].includes(view?.face));
  showGame(view);
  if (view) expireAt(Date.parse(view.expiresAt));
  setPending(false);
}

function setPending(busy) {
  pending = busy;
  for (const b of document.querySelectorAll("button,input")) {
    b.disabled = busy && !["pause","help"].includes(b.dataset.id);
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

async function send(type, value) {
  if (pending && !(type === "control" && ["pause","help"].includes(value))) return;
  const token = ++generation;
  const body = view
    ? {eventId:crypto.randomUUID(),revision:view.revision,type,value}
    : {nickname:value || "친구"};
  const url = view ? endpoint + "/" + view.sessionId : endpoint;
  setPending(true);
  el("status").textContent = "생각하고 있어…";
  try {
    const response = await fetch(view ? url + "/events" : url, {
      method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)
    });
    if (token !== generation) return;
    if (response.status === 204 || response.status === 404) return render(null);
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
  if (view && !text) return el("answer").focus();
  send("text", text);
};
for (const b of document.querySelectorAll("#presets button")) {
  b.onclick = () => {
    el("answer").value = b.textContent;
    for (const other of b.parentElement.children) other.classList.toggle("selected", other === b);
  };
}
el("answer").oninput = activity;
async function activity() {
  if (!view) {
    for (const b of document.querySelectorAll("#presets button")) b.classList.remove("selected");
    return;
  }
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
