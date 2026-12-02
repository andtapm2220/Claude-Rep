const $ = (id) => document.getElementById(id);
const msg = (t, cls) => { $("msg").textContent = t || ""; $("msg").className = cls || ""; };

async function loadProfile() {
  const { profile } = await chrome.storage.local.get("profile");
  if (profile) {
    const shown = { ...profile };
    if (shown.files && shown.files.resume) shown.files = { resume: { name: shown.files.resume.name, data: "(guardado)" } };
    $("profile").value = JSON.stringify(shown, null, 2);
  } else {
    $("cfg").open = true;
    msg("Primero guarda tu perfil.");
  }
}

$("save").onclick = async () => {
  let p;
  try { p = JSON.parse($("profile").value); } catch (e) { return msg("El JSON no es válido: " + e.message); }
  const { profile: old } = await chrome.storage.local.get("profile");
  // Conserva el CV ya cargado si el JSON mostrado solo trae el marcador.
  if (p.files && p.files.resume && p.files.resume.data === "(guardado)") p.files = old && old.files ? old.files : undefined;
  await chrome.storage.local.set({ profile: p });
  msg("Perfil guardado.");
};

$("cv").onchange = async (e) => {
  const f = e.target.files[0];
  if (!f) return;
  const buf = new Uint8Array(await f.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i++) bin += String.fromCharCode(buf[i]);
  const { profile } = await chrome.storage.local.get("profile");
  const p = profile || {};
  p.files = { ...(p.files || {}), resume: { name: f.name, type: f.type || "application/pdf", data: btoa(bin) } };
  await chrome.storage.local.set({ profile: p });
  msg(`CV guardado: ${f.name}`);
  loadProfile();
};

$("fill").onclick = async () => {
  $("report").innerHTML = "";
  msg("Rellenando…");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  chrome.tabs.sendMessage(tab.id, { type: "fill" }).catch(() => msg("No pude hablar con la página (¿es una página del navegador?)."));
  setTimeout(() => { if ($("msg").textContent === "Rellenando…") msg("Esta página no tiene campos reconocibles."); }, 1500);
};

chrome.runtime.onMessage.addListener((m) => {
  if (m.type !== "report") return;
  if (m.error) return msg(m.error);
  const rows = m.report;
  const filled = rows.filter((r) => r.action === "rellenado").length;
  msg(`${filled} campo(s) rellenados${m.adapter ? " · adaptador: " + m.adapter : ""}. Revisa antes de enviar.`, "ok");
  for (const r of rows) {
    const tr = document.createElement("tr");
    const cls = r.action === "rellenado" ? "ok" : "no";
    tr.innerHTML = `<td class="${cls}">${r.action === "rellenado" ? "✔" : "·"}</td><td></td><td class="small"></td>`;
    tr.children[1].textContent = r.label;
    tr.children[2].textContent = r.action === "rellenado" ? r.type : r.why;
    $("report").appendChild(tr);
  }
});

loadProfile();
