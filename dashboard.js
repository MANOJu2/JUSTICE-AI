/**
 * dashboard.js
 * -------------
 * Client-side glue for the JUSTICE AI dashboard: upload flow, rescan,
 * tab switching, MapLibre rendering, and the chat advisor. Talks only to
 * the /api/* endpoints in app/routes.py; no framework, kept dependency-free
 * on purpose so the whole frontend is auditable in one file.
 */

let currentCase = window.__CASE__ || null;
let map = null;
let mapMarkers = [];

// ---------------------------------------------------------------- utils --

function toast(message, type = "") {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = `toast show ${type}`;
  setTimeout(() => el.classList.remove("show"), 3500);
}

function setStatus(message, type = "") {
  const el = document.getElementById("upload-status");
  el.textContent = message;
  el.className = `status-line ${type}`;
}

async function api(path, options = {}) {
  const resp = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.error || `Request failed (${resp.status})`);
  }
  return data;
}

// -------------------------------------------------------------- upload --

const dropzone = document.getElementById("dropzone");
const fileInput = document.getElementById("file-input");

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("dragover"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropzone.classList.remove("dragover");
  if (e.dataTransfer.files.length) handleUpload(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", () => {
  if (fileInput.files.length) handleUpload(fileInput.files[0]);
});

async function handleUpload(file) {
  setStatus("Running OCR + AI cleanup…");
  const formData = new FormData();
  formData.append("fir_image", file);

  try {
    const resp = await fetch("/api/upload", { method: "POST", body: formData });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || "Upload failed");

    currentCase = data;
    document.getElementById("fir-text").value = data.fir_text || "";
    setStatus("OCR + cleanup complete. Click Rescan to generate insights.", "ok");
    toast("FIR uploaded and text extracted", "ok");
  } catch (err) {
    setStatus(err.message, "error");
    toast(err.message, "error");
  }
}

// -------------------------------------------------------------- rescan --

document.getElementById("btn-rescan").addEventListener("click", async () => {
  if (!currentCase) {
    toast("Upload an FIR image first", "error");
    return;
  }
  const btn = document.getElementById("btn-rescan");
  const originalLabel = btn.textContent;
  btn.textContent = "Analyzing…";
  btn.disabled = true;

  try {
    const firText = document.getElementById("fir-text").value;
    const data = await api("/api/rescan", {
      method: "POST",
      body: JSON.stringify({ case_id: currentCase.case_id, fir_text: firText }),
    });
    currentCase = data;
    renderQuestions(data.analysis.questions);
    renderProfiles(data.analysis.profiles);
    renderRoadmap(data.analysis.roadmap);
    renderMap(data.geocoded_locations);
    toast("Insights regenerated", "ok");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.textContent = originalLabel;
    btn.disabled = false;
  }
});

// -------------------------------------------------------------- render --

function renderQuestions(questions = []) {
  const el = document.getElementById("questions-list");
  if (!questions.length) {
    el.innerHTML = `<p class="status-line">No questions generated yet.</p>`;
    return;
  }
  el.innerHTML = questions.map((q) => `
    <div class="mini-card">
      <h4>${escapeHtml(q.question)}<span class="badge badge-${(q.priority || "low").toLowerCase()}">${q.priority || ""}</span></h4>
      <p>Category: ${escapeHtml(q.category || "—")}</p>
    </div>
  `).join("");
}

function renderProfiles(profiles = []) {
  const el = document.getElementById("profiles-list");
  if (!profiles.length) {
    el.innerHTML = `<p class="status-line">No profiles generated yet.</p>`;
    return;
  }
  el.innerHTML = profiles.map((p) => `
    <div class="mini-card">
      <h4>${escapeHtml(p.name)} <span class="badge badge-low">${escapeHtml(p.role || "")}</span></h4>
      <p>${escapeHtml(p.description || "")}</p>
      ${(p.known_details || []).length ? `<p><strong>Known:</strong> ${escapeHtml(p.known_details.join("; "))}</p>` : ""}
      ${(p.gaps || []).length ? `<p><strong>Gaps:</strong> ${escapeHtml(p.gaps.join("; "))}</p>` : ""}
    </div>
  `).join("");
}

function renderRoadmap(roadmap = []) {
  const el = document.getElementById("roadmap-list");
  if (!roadmap.length) {
    el.innerHTML = `<p class="status-line">No roadmap generated yet.</p>`;
    return;
  }
  el.innerHTML = roadmap.map((s) => `
    <div class="roadmap-item">
      <div>
        <h4>${s.step}. ${escapeHtml(s.title)}</h4>
        <p>${escapeHtml(s.description || "")}</p>
        <span class="roadmap-meta">${escapeHtml(s.timeframe || "")}</span>
      </div>
    </div>
  `).join("");
}

function renderMap(locations = []) {
  if (!map) {
    map = new maplibregl.Map({
      container: "map",
      style: "https://demotiles.maplibre.org/style.json",
      center: [78.9629, 20.5937], // India centroid default
      zoom: 4,
    });
    map.addControl(new maplibregl.NavigationControl(), "top-right");
  }

  mapMarkers.forEach((m) => m.remove());
  mapMarkers = [];

  if (!locations.length) return;

  const bounds = new maplibregl.LngLatBounds();
  locations.forEach((loc) => {
    const marker = new maplibregl.Marker({ color: "#4f7cff" })
      .setLngLat([loc.lon, loc.lat])
      .setPopup(new maplibregl.Popup().setText(loc.display_name || loc.name))
      .addTo(map);
    mapMarkers.push(marker);
    bounds.extend([loc.lon, loc.lat]);
  });

  if (locations.length === 1) {
    map.flyTo({ center: [locations[0].lon, locations[0].lat], zoom: 12 });
  } else {
    map.fitBounds(bounds, { padding: 60, maxZoom: 13 });
  }
}

function escapeHtml(str) {
  if (str == null) return "";
  return String(str)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ---------------------------------------------------------------- tabs --

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "map" && map) {
      setTimeout(() => map.resize(), 50);
    }
  });
});

// ---------------------------------------------------------------- chat --

const chatLog = document.getElementById("chat-log");
const chatInput = document.getElementById("chat-input");

function appendChatMessage(role, content) {
  const div = document.createElement("div");
  div.className = `chat-msg ${role}`;
  div.textContent = content;
  chatLog.appendChild(div);
  chatLog.scrollTop = chatLog.scrollHeight;
}

async function sendChat() {
  const message = chatInput.value.trim();
  if (!message) return;
  if (!currentCase) {
    toast("Upload an FIR first", "error");
    return;
  }
  appendChatMessage("user", message);
  chatInput.value = "";

  try {
    const data = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ case_id: currentCase.case_id, message }),
    });
    appendChatMessage("advisor", data.reply);
  } catch (err) {
    appendChatMessage("advisor", `⚠ ${err.message}`);
  }
}

document.getElementById("btn-chat-send").addEventListener("click", sendChat);
chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendChat();
});

// -------------------------------------------------------- pdf / email --

document.getElementById("btn-download-pdf").addEventListener("click", () => {
  if (!currentCase) { toast("Upload an FIR first", "error"); return; }
  window.location.href = `/api/report/pdf?case_id=${currentCase.case_id}`;
});

document.getElementById("btn-email").addEventListener("click", async () => {
  if (!currentCase) { toast("Upload an FIR first", "error"); return; }
  const to = prompt("Send report to which email address?");
  if (!to) return;

  try {
    await api("/api/report/email", {
      method: "POST",
      body: JSON.stringify({ case_id: currentCase.case_id, to }),
    });
    toast(`Report sent to ${to}`, "ok");
  } catch (err) {
    toast(err.message, "error");
  }
});

// ------------------------------------------------------------- initial --

if (currentCase && currentCase.analysis) {
  renderQuestions(currentCase.analysis.questions);
  renderProfiles(currentCase.analysis.profiles);
  renderRoadmap(currentCase.analysis.roadmap);
  renderMap(currentCase.geocoded_locations);
}
