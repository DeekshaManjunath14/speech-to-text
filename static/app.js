const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const state = { ws: null, ctx: null, stream: null, node: null, recording: false, skip: 0, limit: 8, total: 0, q: "", editId: null };

// ---------------------------------------------------------------- recording
async function startRecording() {
  try {
    state.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    $("status").textContent = "Microphone blocked (needs HTTPS or localhost)";
    return;
  }
  $("finals").textContent = ""; $("partial").textContent = "";
  const proto = location.protocol === "https:" ? "wss" : "ws";
  state.ws = new WebSocket(`${proto}://${location.host}/ws/transcribe?language=${$("lang").value}`);
  state.ws.binaryType = "arraybuffer";
  state.ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === "partial") $("partial").textContent = m.text;
    if (m.type === "final") { $("finals").textContent += m.text + " "; $("partial").textContent = ""; }
    if (m.type === "saved") {
      $("status").textContent = m.id ? `Saved as #${m.id}` : "Nothing detected";
      loadList();
    }
  };
  state.ws.onclose = () => { if (state.recording) stopRecording(); };

  state.ctx = new AudioContext();
  await state.ctx.audioWorklet.addModule("/static/pcm-worklet.js");
  const src = state.ctx.createMediaStreamSource(state.stream);
  state.node = new AudioWorkletNode(state.ctx, "pcm-processor");
  const mute = state.ctx.createGain(); mute.gain.value = 0;      // keeps the graph alive without echo
  src.connect(state.node); state.node.connect(mute); mute.connect(state.ctx.destination);
  state.node.port.onmessage = (e) => { if (state.ws && state.ws.readyState === 1) state.ws.send(e.data); };

  state.recording = true;
  $("recBtn").textContent = "■ Stop & save"; $("recBtn").className = "rec";
  $("status").textContent = "Listening…";
}

function stopRecording() {
  state.recording = false;
  if (state.node) state.node.disconnect();
  if (state.stream) state.stream.getTracks().forEach((t) => t.stop());
  if (state.ctx) state.ctx.close();
  if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify({ type: "stop" }));
  $("recBtn").textContent = "● Start recording"; $("recBtn").className = "primary";
  $("status").textContent = "Finishing…";
}

$("recBtn").onclick = () => (state.recording ? stopRecording() : startRecording());

// ---------------------------------------------------------------- CRUD
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error(await r.text());
  return r.status === 204 ? null : r.json();
}

async function loadList() {
  const data = await api(`/api/transcriptions?q=${encodeURIComponent(state.q)}&skip=${state.skip}&limit=${state.limit}`);
  state.total = data.total;
  $("rows").innerHTML = data.items.map((t) => `
    <tr>
      <td>${t.id}</td><td>${esc(t.title)}</td><td class="text" title="${esc(t.text)}">${esc(t.text)}</td>
      <td>${esc(t.language)}</td><td>${t.duration_sec}s</td><td>${new Date(t.created_at).toLocaleString()}</td>
      <td style="white-space:nowrap"><button data-edit="${t.id}">Edit</button> <button class="danger" data-del="${t.id}">Delete</button></td>
    </tr>`).join("") || `<tr><td colspan="7" style="color:var(--mute)">No transcriptions yet.</td></tr>`;
  const from = state.total ? state.skip + 1 : 0;
  $("pageInfo").textContent = `${from}–${Math.min(state.skip + state.limit, state.total)} of ${state.total}`;
  $("prev").disabled = state.skip === 0; $("next").disabled = state.skip + state.limit >= state.total;
}

$("rows").onclick = async (e) => {
  const edit = e.target.dataset.edit, del = e.target.dataset.del;
  if (edit) { const t = await api(`/api/transcriptions/${edit}`); openDialog(t); }
  if (del && confirm(`Delete transcription #${del}?`)) { await api(`/api/transcriptions/${del}`, { method: "DELETE" }); loadList(); }
};

function openDialog(t) {
  state.editId = t ? t.id : null;
  $("dlgTitle").textContent = t ? `Edit #${t.id}` : "New transcription";
  $("fTitle").value = t ? t.title : ""; $("fText").value = t ? t.text : "";
  $("dlg").showModal();
}
$("newBtn").onclick = () => openDialog(null);
$("cancel").onclick = () => $("dlg").close();
$("form").onsubmit = async () => {
  const body = JSON.stringify({ title: $("fTitle").value || "Untitled", text: $("fText").value });
  if (state.editId) await api(`/api/transcriptions/${state.editId}`, { method: "PUT", body });
  else await api("/api/transcriptions", { method: "POST", body });
  loadList();
};

let timer;
$("search").oninput = (e) => { clearTimeout(timer); timer = setTimeout(() => { state.q = e.target.value; state.skip = 0; loadList(); }, 250); };
$("prev").onclick = () => { state.skip = Math.max(0, state.skip - state.limit); loadList(); };
$("next").onclick = () => { state.skip += state.limit; loadList(); };
loadList();
