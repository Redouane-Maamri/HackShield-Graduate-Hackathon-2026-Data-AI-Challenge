/* VeriClaim — console du gestionnaire. Vanilla JS, aucune dependance, aucun build. */
"use strict";

const view = document.getElementById("view");
const LABEL = {
  decision: { covered: "Couvert", not_covered: "Non couvert", undetermined: "Non déterminé" },
  route: { automatic: "Décision automatique", human_review: "Revue humaine", fraud_review: "Revue fraude" },
  routeShort: { automatic: "Automatique", human_review: "Revue humaine", fraud_review: "Revue fraude" },
  risk: { low: "faible", medium: "moyen", high: "élevé", unknown: "non évalué" },
  type: { collision: "Collision", mechanical_failure: "Panne mécanique", theft: "Vol", glass: "Bris de glace" },
  status: { auto: "—", pending: "À traiter", approve: "Approuvé", reject: "Refusé", request_document: "Pièce demandée", comment: "Note" },
  source: { form: "Formulaire", image: "Image", pdf: "Devis", contract: "Contrat", audio: "Audio" },
  stage: {
    intake: "Réception", agents: "Agents spécialistes", policy_history: "Police · historique",
    consistency_fraud: "Cohérence · fraude", contract: "Clauses (TF-IDF)", schema: "Schéma", arbiter: "Arbitre aveugle",
  },
  agent: { form_agent: "Formulaire", image_agent: "Image", document_agent: "Devis" },
};
const STAGES = ["intake", "agents", "policy_history", "consistency_fraud", "contract", "schema", "arbiter"];

/* ------------------------------------------------------------------ utilitaires */
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const eur = (v) => (v === null || v === undefined ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(v) + " €");
const pct = (v) => (v === null || v === undefined ? "—" : Math.round(v * 1000) / 10 + " %");
const f2 = (v) => (v === null || v === undefined ? "—" : Number(v).toFixed(2));
const ms = (v) => (v === null || v === undefined ? "—" : (v < 10 ? v.toFixed(1) : Math.round(v)) + " ms");
const riskClass = (s) => (s >= 0.6 ? "high" : s >= 0.3 ? "med" : "");
const verdictKey = (d) => (d.route === "automatic" ? d.decision : d.route);
const verdictLabel = (d) => (d.route === "fraud_review" ? "Revue fraude" : d.route === "human_review" ? "Revue humaine" : LABEL.decision[d.decision]);

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch (_) { /* ignore */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json();
}

function toast(text) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2600);
}

function badge(kind, value, text) { return `<span class="badge ${esc(value)}">${esc(text ?? value)}</span>`; }

setInterval(() => {
  document.getElementById("clock").textContent = new Date().toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}, 1000);

/* ------------------------------------------------------------------ routeur */
const state = { claims: null, filter: "all", dataset: "all", q: "", case: null, original: null, sim: null };

async function refreshClaims() {
  state.claims = await api("/api/claims");
  const pending = state.claims.filter((c) => c.route !== "automatic" && c.review_status === "pending").length;
  document.getElementById("review-count").textContent = pending;
}

async function route() {
  const [, page, id] = location.hash.split("/");
  document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === (page || "inbox") || (page === "case" && a.dataset.nav === "inbox")));
  try {
    if (!state.claims) await refreshClaims();
    if (page === "case" && id) return await renderCase(decodeURIComponent(id));
    if (page === "review") return renderReview();
    if (page === "new") return await renderNew();
    if (page === "metrics") return await renderMetrics();
    return renderInbox();
  } catch (err) {
    view.innerHTML = `<div class="panel panel-body"><h2>Erreur</h2><p class="muted">${esc(err.message)}</p></div>`;
  }
}
window.addEventListener("hashchange", route);

/* ------------------------------------------------------------------ boite de reception */
function renderInbox() {
  const filters = [
    ["all", "Tous", () => true],
    ["automatic", "Automatique", (c) => c.route === "automatic" && c.decision === "covered"],
    ["not_covered", "Non couvert", (c) => c.decision === "not_covered"],
    ["human_review", "Revue humaine", (c) => c.route === "human_review"],
    ["fraud_review", "Revue fraude", (c) => c.route === "fraud_review"],
  ];
  const datasets = [["all", "Tous les jeux"], ["synthetic", "Cas officiels"], ["sample", "Dossier démo"], ["holdout", "Jeu de test (holdout)"], ["upload", "Déposés en ligne"]];
  const byDataset = state.claims.filter((c) => state.dataset === "all" || c.dataset === state.dataset);
  const q = state.q.trim().toLowerCase();
  const rows = byDataset
    .filter(filters.find((f) => f[0] === state.filter)[2])
    .filter((c) => !q || `${c.claim_id} ${c.type} ${c.scenario ?? ""}`.toLowerCase().includes(q))
    // Dossiers deposes en ligne en tete, le plus recent d'abord (l'identifiant contient l'horodatage).
    .sort((a, b) => (b.dataset === "upload") - (a.dataset === "upload")
      || (a.dataset === "upload" ? b.claim_id.localeCompare(a.claim_id) : 0));

  view.innerHTML = `
    <div class="page-head">
      <div>
        <h1>Dossiers de sinistre</h1>
        <p class="lede">${state.claims.length} dossiers automobiles traités par la chaîne VeriClaim. Chaque décision cite ses preuves et les clauses du contrat ; les cas ambigus ou suspects partent chez un gestionnaire.</p>
      </div>
    </div>
    <section class="panel">
      <div class="toolbar">
        <div class="seg" role="group" aria-label="Filtrer par issue">
          ${filters.map(([k, l, fn]) => `<button data-filter="${k}" class="${state.filter === k ? "on" : ""}">${l}<span class="n">${byDataset.filter(fn).length}</span></button>`).join("")}
        </div>
        <span class="spacer"></span>
        <select class="input" id="ds" aria-label="Jeu de données">${datasets.map(([k, l]) => `<option value="${k}" ${state.dataset === k ? "selected" : ""}>${l}</option>`).join("")}</select>
        <input class="input" id="q" type="search" placeholder="Rechercher un dossier, un scénario…" value="${esc(state.q)}" style="width:280px">
      </div>
      <table class="grid">
        <thead><tr>
          <th>Dossier</th><th>Sinistre</th><th>Type</th><th class="num">Montant déclaré</th>
          <th>Décision</th><th>Routage</th><th class="num">Score fraude</th><th class="num">Montant éligible</th><th>Revue</th>
        </tr></thead>
        <tbody>
          ${rows.map((c) => `
            <tr data-id="${esc(c.claim_id)}" tabindex="0">
              <td><span class="mono">${esc(c.claim_id)}</span>${c.dataset === "upload" ? ' <span class="ftag">Nouveau</span>' : ""}<div class="small muted">${esc(c.scenario || c.dataset_label)}</div></td>
              <td class="num">${esc(c.incident_date || "—")}</td>
              <td>${esc(LABEL.type[c.type] || c.type || "—")}</td>
              <td class="num">${eur(c.declared_amount_eur)}</td>
              <td>${badge("decision", c.decision, LABEL.decision[c.decision])}</td>
              <td>${badge("route", c.route, LABEL.routeShort[c.route])}</td>
              <td class="num">${c.fraud_risk === "unknown" ? '<span class="muted small">non évalué</span>' : `<div class="scorecell"><span class="minibar ${riskClass(c.fraud_score)}"><span style="width:${Math.round(c.fraud_score * 100)}%"></span></span>${f2(c.fraud_score)}</div>`}</td>
              <td class="num">${eur(c.eligible_amount_eur)}</td>
              <td>${c.review_status === "auto" ? '<span class="muted">—</span>' : `<span class="badge status ${esc(c.review_status)}">${esc(LABEL.status[c.review_status])}</span>`}</td>
            </tr>`).join("") || `<tr><td colspan="9" class="muted" style="padding:2rem;text-align:center">Aucun dossier pour ce filtre.</td></tr>`}
        </tbody>
      </table>
    </section>`;

  view.querySelectorAll("[data-filter]").forEach((b) => b.addEventListener("click", () => { state.filter = b.dataset.filter; renderInbox(); }));
  view.querySelector("#ds").addEventListener("change", (e) => { state.dataset = e.target.value; renderInbox(); });
  const qi = view.querySelector("#q");
  qi.addEventListener("input", (e) => { state.q = e.target.value; const pos = e.target.selectionStart; renderInbox(); const n = view.querySelector("#q"); n.focus(); n.setSelectionRange(pos, pos); });
  view.querySelectorAll("tbody tr[data-id]").forEach((tr) => {
    const open = () => { location.hash = `#/case/${encodeURIComponent(tr.dataset.id)}`; };
    tr.addEventListener("click", open);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
  });
}

/* ------------------------------------------------------------------ nouveau dossier (depot en ligne) */
const UPLOAD_ACCEPT = ".svg,.png,.jpg,.jpeg,.webp,.pdf,.txt,.docx";
const MAX_UPLOAD = 5 * 1024 * 1024;
const DEMO_FILES = ["sample-claim/damage-left-side.svg", "sample-claim/repair-estimate.txt"];
const draft = { files: [] };  // pieces choisies : {name, size, base64}

const toBase64 = (blob) => new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(String(r.result).split(",")[1] || "");
  r.onerror = () => reject(new Error("Lecture du fichier impossible"));
  r.readAsDataURL(blob);
});
const kb = (n) => (n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + " Ko" : (n / 1024 / 1024).toFixed(1) + " Mo");

async function addFiles(list) {
  for (const f of list) {
    const ext = "." + f.name.split(".").pop().toLowerCase();
    if (!UPLOAD_ACCEPT.split(",").includes(ext)) { toast(`Format refusé : ${f.name}`); continue; }
    if (f.size > MAX_UPLOAD) { toast(`${f.name} dépasse 5 Mo`); continue; }
    if (draft.files.length >= 6) { toast("6 pièces au maximum"); break; }
    draft.files.push({ name: f.name, size: f.size, base64: await toBase64(f) });
  }
  drawFiles();
}

function drawFiles() {
  const ul = view.querySelector("#files");
  if (!ul) return;
  ul.innerHTML = draft.files.map((f, i) => {
    const ext = f.name.split(".").pop().toLowerCase();
    const kind = ["svg", "png", "jpg", "jpeg", "webp"].includes(ext) ? "Photo" : ext === "docx" ? "Format non lu" : "Devis";
    return `<li><span class="ftag">${kind}</span><span class="mono">${esc(f.name)}</span><span class="small muted">${kb(f.size)}</span>
      <button type="button" class="linkbtn" data-rm="${i}" aria-label="Retirer ${esc(f.name)}">Retirer</button></li>`;
  }).join("") || '<li class="muted small">Aucune pièce pour l\'instant.</li>';
  ul.querySelectorAll("[data-rm]").forEach((b) => b.addEventListener("click", () => { draft.files.splice(+b.dataset.rm, 1); drawFiles(); }));
}

async function renderNew() {
  const policies = await api("/api/policies");
  const types = [["", "Laisser le système déduire"], ["collision", "Collision"], ["mechanical_failure", "Panne mécanique"], ["glass", "Bris de glace"], ["theft", "Vol"]];
  view.innerHTML = `
    <div class="page-head"><div>
      <h1>Nouveau dossier</h1>
      <p class="lede">Déclaration de sinistre telle que l'assuré la remplit, avec ses pièces. À l'envoi, la chaîne VeriClaim traite le dossier comme les autres : agents, EvidenceStore, contrôle de cohérence, score de fraude, puis arbitre aveugle.</p>
    </div></div>
    <form id="newclaim" class="panel newgrid" novalidate>
      <div class="panel-body">
        <h2 class="qh">Déclaration</h2>
        <div class="field"><label for="f-policy">Police d'assurance</label>
          <select class="input" id="f-policy" required>${policies.map((p) => `<option value="${esc(p.policy_id)}">${esc(p.policy_id)}</option>`).join("")}</select>
          <span class="small muted" id="f-policy-info"></span></div>
        <div class="row2">
          <div class="field"><label for="f-date">Date du sinistre</label><input class="input" type="date" id="f-date" required></div>
          <div class="field"><label for="f-type">Type de sinistre</label>
            <select class="input" id="f-type">${types.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select></div>
        </div>
        <div class="field"><label for="f-amount">Montant estimé par l'assuré (EUR)</label><input class="input" type="number" id="f-amount" min="0" step="1" placeholder="ex. 1850"></div>
        <div class="field"><label for="f-desc">Circonstances</label><textarea class="input" id="f-desc" rows="4" maxlength="2000" placeholder="ex. Choc latéral en stationnement, portière avant gauche enfoncée."></textarea></div>
      </div>
      <div class="panel-body">
        <h2 class="qh">Pièces jointes</h2>
        <label class="dropzone" id="drop" tabindex="0">
          <input type="file" id="f-files" multiple accept="${UPLOAD_ACCEPT}" hidden>
          <b>Glisser les fichiers ici</b> ou cliquer pour choisir<br>
          <span class="small muted">Photo du dommage (SVG, PNG, JPG) · devis (PDF, TXT) · 5 Mo max, 6 pièces</span>
        </label>
        <ul class="filelist" id="files"></ul>
        <p class="small muted">Les illustrations SVG sont analysées directement. Une vraie photo (JPG, PNG) demande le classifieur VehiDE ; s'il n'est pas installé, le dossier part en revue humaine : la photo n'est jamais devinée.</p>
        <div class="btn-row" style="margin-top:1rem">
          <button class="btn" type="submit" id="f-send">Envoyer et traiter le dossier</button>
          <button class="btn ghost" type="button" id="f-demo">Remplir avec le dossier de démo</button>
        </div>
        <p class="small ko-text" id="f-error" role="alert"></p>
      </div>
    </form>`;

  const info = () => {
    const p = policies.find((x) => x.policy_id === view.querySelector("#f-policy").value);
    view.querySelector("#f-policy-info").textContent = p ? `Garanties : ${p.coverage.join(", ") || "aucune"} · franchise ${eur(p.deductible_eur)} · du ${p.effective_from} au ${p.effective_to}` : "";
  };
  view.querySelector("#f-policy").addEventListener("change", info);
  info();
  drawFiles();

  const input = view.querySelector("#f-files"), drop = view.querySelector("#drop");
  input.addEventListener("change", () => { addFiles([...input.files]); input.value = ""; });
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => addFiles([...e.dataTransfer.files]));

  view.querySelector("#f-demo").addEventListener("click", async () => {
    view.querySelector("#f-policy").value = "POL-SYN-AUTO-001"; info();
    view.querySelector("#f-date").value = "2026-11-17";
    view.querySelector("#f-type").value = "collision";
    view.querySelector("#f-amount").value = "1850";
    view.querySelector("#f-desc").value = "Choc latéral en stationnement, portière avant gauche et aile enfoncées.";
    draft.files = [];
    for (const path of DEMO_FILES) {
      const blob = await (await fetch("/files/" + path)).blob();
      draft.files.push({ name: path.split("/").pop(), size: blob.size, base64: await toBase64(blob) });
    }
    drawFiles();
  });

  view.querySelector("#newclaim").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = view.querySelector("#f-error"), btn = view.querySelector("#f-send");
    const date = view.querySelector("#f-date").value, amount = view.querySelector("#f-amount").value;
    err.textContent = "";
    if (!date) { err.textContent = "La date du sinistre est obligatoire."; return; }
    btn.disabled = true; btn.textContent = "Traitement en cours…";
    try {
      const res = await api("/api/claims/submit", { method: "POST", body: JSON.stringify({
        policy_id: view.querySelector("#f-policy").value, incident_date: date,
        incident_type: view.querySelector("#f-type").value, description: view.querySelector("#f-desc").value,
        estimated_amount_eur: amount === "" ? null : Number(amount),
        files: draft.files.map((f) => ({ name: f.name, content_base64: f.base64 })),
      }) });
      draft.files = [];
      state.claims = null; state.case = null;
      await refreshClaims();
      toast(`Dossier ${res.claim_id} traité : ${verdictLabel(res.decision)}`);
      location.hash = `#/case/${encodeURIComponent(res.claim_id)}`;
    } catch (ex) {
      err.textContent = ex.message;
      btn.disabled = false; btn.textContent = "Envoyer et traiter le dossier";
    }
  });
}

/* ------------------------------------------------------------------ vue dossier */
async function renderCase(id) {
  if (!state.case || state.case.claim_id !== id || state.sim) {
    view.innerHTML = `<div class="loading">Traitement du dossier ${esc(id)}…</div>`;
    state.case = await api(`/api/claims/${encodeURIComponent(id)}`);
    state.original = state.case;
    state.sim = null;
  }
  drawCase(state.case, false);
}

function gauge(score, risk) {
  const r = 46, len = Math.PI * r;
  const cls = risk === "unknown" ? "" : riskClass(score);
  const tick = (t) => {
    const a = Math.PI * (1 - t), x1 = 55 + (r - 7) * Math.cos(a), y1 = 55 - (r - 7) * Math.sin(a), x2 = 55 + (r + 6) * Math.cos(a), y2 = 55 - (r + 6) * Math.sin(a);
    return `<line class="tick" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
  };
  return `<div class="gauge ${cls}">
    <svg viewBox="0 0 110 62" role="img" aria-label="Score de fraude ${f2(score)}">
      <path class="track" d="M9 55 A46 46 0 0 1 101 55" fill="none" stroke-width="9"/>
      <path class="fill" d="M9 55 A46 46 0 0 1 101 55" fill="none" stroke-width="9" stroke-dasharray="${len}" stroke-dashoffset="${len}" data-target="${len * (1 - Math.min(1, score))}"/>
      ${tick(0.3)}${tick(0.5)}${tick(0.6)}
    </svg>
    <div><div class="val">${risk === "unknown" ? "—" : f2(score)}</div><div class="lvl">risque ${esc(LABEL.risk[risk])}</div></div>
  </div>`;
}

function pipelineHtml(d) {
  const t = d.timings_ms || {};
  const trace = d.trace || [];
  const maxAgent = Math.max(1, ...trace.map((s) => s.ms));
  return `<section class="panel pipeline" aria-label="Exécution de la chaîne">
    <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:.6rem">
      <h3 style="margin:0">Chaîne de traitement · agents exécutés en parallèle</h3>
      <span class="mono small muted">total ${ms(t.total)}</span>
    </div>
    <div class="stages">
      ${STAGES.map((s, i) => `
        <div class="stage ${s === "agents" && trace.some((x) => x.status !== "ok") ? "warn" : ""}" data-i="${i}">
          <div class="t">${LABEL.stage[s]}</div>
          <div class="ms">${ms(t[s])}</div>
          ${s === "agents" ? `<div class="lanes">${trace.map((x) => `
            <div class="lane ${x.status}" title="${esc(x.target)} : ${x.evidences} preuve(s)">
              <span class="who">${esc(LABEL.agent[x.stage] || x.stage)} · ${esc(x.target.split("/").pop())}</span>
              <span class="bar"><span style="left:0;width:${Math.max(4, (x.ms / maxAgent) * 100)}%"></span></span>
              <span class="ms">${ms(x.ms)}</span>
            </div>`).join("")}</div>` : ""}
        </div>`).join("")}
    </div>
  </section>`;
}

function docsHtml(c) {
  const claim = c.claim, inc = claim.incident || {};
  const removed = c._removed || [];
  return `<section class="panel docs">
    <div class="panel-head"><h2>Pièces du dossier</h2><span class="small muted">${c.attachments.length} pièce(s)</span></div>
    <div class="panel-body">
      <h3>Formulaire de déclaration</h3>
      <dl class="form">
        <dt>Police</dt><dd class="mono">${esc(claim.policy_id || claim.policy?.policy_id || "—")}</dd>
        <dt>Date</dt><dd class="num">${esc(inc.date || "—")}</dd>
        <dt>Type</dt><dd>${esc(LABEL.type[inc.type] || inc.type || "—")}</dd>
        <dt>Montant</dt><dd class="num">${eur(claim.estimated_amount_eur ?? inc.estimated_amount_eur)}</dd>
        ${claim.declared_at ? `<dt>Déclaré le</dt><dd class="num">${esc(claim.declared_at.slice(0, 10))}</dd>` : ""}
        <dt>Récit</dt><dd>${esc(inc.description || "—")}</dd>
      </dl>
      ${c.policy ? `<h3>Police</h3><dl class="form">
        <dt>Garanties</dt><dd>${esc((Array.isArray(c.policy.coverage) ? c.policy.coverage : [c.policy.coverage]).join(", "))}</dd>
        <dt>Validité</dt><dd class="num">${esc(c.policy.effective_from || "—")} → ${esc(c.policy.effective_to || "—")}</dd>
        <dt>Franchise</dt><dd class="num">${eur(c.policy.deductible_eur)}</dd></dl>` : ""}
      <h3>Pièces jointes</h3>
      ${removed.map((p) => `<div class="missing">Retirée (simulation) : <span class="mono">${esc(p)}</span></div>`).join("")}
      ${c.attachments.length === 0 ? `<div class="missing">Aucune pièce jointe.</div>` : ""}
      ${c.attachments.map((a) => {
        if (!a.exists) return `<div class="missing">Introuvable : <span class="mono">${esc(a.name)}</span></div>`;
        if (a.kind === "image") return `<figure class="photo" style="margin:0 0 .6rem"><img src="${esc(a.url)}" alt="Photo ${esc(a.name)}" loading="lazy"><figcaption><span class="mono">${esc(a.name)}</span><span class="muted">photo</span></figcaption></figure>${photoAnalysisHtml(c, a)}`;
        if (a.kind === "document") return `<div class="small muted" style="margin-bottom:.25rem"><span class="mono">${esc(a.name)}</span> · devis</div><pre class="doc">${esc(a.preview || "")}</pre>`;
        if (a.kind === "pdf") return `<div class="small" style="margin-bottom:.6rem"><span class="mono">${esc(a.name)}</span> · devis PDF · <a href="${esc(a.url)}" target="_blank" rel="noopener">ouvrir</a></div>`;
        return `<div class="missing">Format non supporté : <span class="mono">${esc(a.name)}</span></div>`;
      }).join("")}
    </div>
  </section>`;
}

/* Analyse d'une photo reelle : type de dommage, zone, confiance, seuil (lu dans l'EvidenceStore). */
function photoAnalysisHtml(c, a) {
  if (/\.svg$/i.test(a.path)) return "";
  const evs = c.store ? c.store.evidences : [];
  const ev = evs.find((e) => e.source_ref === a.path && ["image_damage", "image_checks"].includes(e.attributes.field));
  const errs = c.decision.errors.filter((e) => e.source_ref === a.path);
  const ZONE_FR = { "front left": "avant gauche", "front right": "avant droit", front: "avant", rear: "arrière", "rear left": "arrière gauche", "rear right": "arrière droit", "left side": "côté gauche", "right side": "côté droit" };
  const ZONE_WORD = { front: "avant", rear: "arrière", left: "gauche", right: "droit", side: "côté" };
  const descEv = evs.find((e) => e.attributes.field === "description");
  const fromText = (descEv?.attributes.zones || []).map((z) => ZONE_WORD[z] || z).join(" ");
  const declared = ZONE_FR[c.claim.declared_zone] || c.claim.declared_zone || fromText;
  const zoneTxt = declared ? `${esc(declared)} <span class="muted">(déclarée — le modèle VehiDE n'estime pas la zone)</span>` : '<span class="muted">non estimée (VehiDE n\'annote pas la zone)</span>';
  if (!ev) return errs.length ? `<div class="missing">${esc(errs.map((e) => e.message).join(" · "))}</div>` : "";
  const at = ev.attributes;
  if (at.field === "image_checks") {
    return `<div class="photo-ai"><b>Analyse de la photo</b><dl class="form">
      <dt>Modèle</dt><dd>aucun modèle installé : dommage non évalué</dd><dt>Zone</dt><dd>${zoneTxt}</dd>
      <dt>Qualité</dt><dd class="num">${esc(at.width)}×${esc(at.height)} px · netteté ${esc(at.sharpness)}</dd></dl>
      <p class="small muted">→ Revue humaine (pas de devinette sans modèle).</p></div>`;
  }
  const thr = at.model_threshold ?? 0.55;
  const below = ev.confidence < thr;
  const top = (at.top_damage || []).map((t) => `<li><span>${esc(t.label)}</span><span class="num">${f2(t.p)}</span></li>`).join("");
  return `<div class="photo-ai ${below ? "below" : ""}"><b>Analyse de la photo · classifieur VehiDE</b><dl class="form">
    <dt>Type</dt><dd>${at.damage_label ? `<b>${esc(at.damage_label)}</b>` : '<span class="muted">aucun type reconnu avec certitude</span>'}${at.severity ? ` · gravité ${esc(at.severity)}` : ""}</dd>
    <dt>Zone</dt><dd>${zoneTxt}</dd>
    <dt>Confiance</dt><dd class="num"><b>${f2(ev.confidence)}</b> <span class="muted">(seuil ${f2(thr)})</span></dd>
    ${at.width ? `<dt>Qualité</dt><dd class="num">${esc(at.width)}×${esc(at.height)} px · netteté ${esc(at.sharpness)}</dd>` : ""}</dl>
    ${top ? `<ul class="top-dmg">${top}</ul>` : ""}
    <p class="small ${below ? "warn-text" : "muted"}">${below ? `Confiance sous le seuil ${f2(thr)} → <b>revue humaine</b> (low_quality).` : `Confiance au-dessus du seuil : la prédiction est utilisée comme preuve <span class="mono">${esc(ev.evidence_id)}</span>.`}</p></div>`;
}

function evidenceHtml(c) {
  const cited = new Set(c.decision.citations);
  const evs = c.store ? c.store.evidences : [];
  return `<section class="panel">
    <div class="panel-head"><h2>EvidenceStore</h2><span class="small muted">${evs.length} preuves · ${evs.filter((e) => cited.has(e.evidence_id)).length} citées</span></div>
    ${c.store ? `<ul class="ev-list">
      ${evs.map((e) => `
        <li class="ev ${cited.has(e.evidence_id) ? "cited" : ""}" data-ev="${esc(e.evidence_id)}">
          <span class="id">${esc(e.evidence_id)}${cited.has(e.evidence_id) ? '<span class="cited-tag">citée</span>' : ""}</span>
          <span class="conf"><span class="src">${esc(LABEL.source[e.source_type] || e.source_type)}</span> ${f2(e.confidence)}</span>
          <span class="txt">${esc(e.claim)}</span>
        </li>`).join("")}
    </ul>
    <div class="panel-body small muted" style="border-top:1px solid var(--grey-300)">L'arbitre ne lit que cette liste, jamais les pièces brutes. Toute citation absente d'ici est rejetée (<span class="mono">citation_invalid</span>).</div>`
    : `<div class="panel-body"><div class="missing">Dossier invalide : aucun EvidenceStore produit.</div></div>`}
  </section>`;
}

function whyHtml(c) {
  const d = c.decision;
  const clauseIds = d.citations.filter((x) => x.startsWith("C-"));
  const hitIndex = d.rule_path.findIndex((r) => r.triggered);
  const signals = c.store ? c.store.fraud.details : [];
  return `<section class="panel why">
    <div class="panel-head"><h2>Pourquoi cette décision</h2><span class="small muted">règles évaluées dans l'ordre</span></div>
    <div class="panel-body">
      <ol class="rules">
        ${d.rule_path.map((r, i) => `
          <li class="rule ${r.triggered ? "hit" : "pass"} ${hitIndex >= 0 && i > hitIndex ? "after" : ""}">
            <span class="n">${r.rule}</span><span class="l">${esc(r.label)}</span>
            <span class="d">${r.triggered ? "→ " : ""}${esc(r.detail)}</span>
          </li>`).join("")}
      </ol>
      <h3 style="margin-top:1.1rem">Clauses citées</h3>
      ${clauseIds.length ? clauseIds.map((id) => {
        const cl = c.clauses[id];
        return `<div class="clause" data-refs="ev-contract-${esc(id.toLowerCase())}"><b>${esc(id)}</b><strong>${esc(cl?.title || "")}</strong><div class="muted" style="margin-top:.2rem">${esc(cl?.text || "")}</div></div>`;
      }).join("") : '<p class="muted small">Aucune clause citée.</p>'}
      <h3 style="margin-top:1.1rem">Signaux de fraude <span class="mono" style="text-transform:none;letter-spacing:0">score = 1 − Π(1 − poids)</span></h3>
      ${signals.length ? signals.map((s) => `
        <div class="signal" data-refs="${esc(s.evidence_ids.join(" "))}">
          <span>${esc(s.explanation)}</span><span class="w">+${f2(s.weight)}</span>
          <span class="refs">${s.evidence_ids.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</span>
        </div>`).join("") : '<p class="muted small">Aucun signal détecté.</p>'}
      ${c.store && c.store.fraud.score === 0 && signals.length ? '<p class="small muted">Aucune garantie applicable : pas de paiement en jeu, score ramené à 0 (signaux conservés pour l\'audit).</p>' : ""}
      <div class="note">Un score élevé envoie le dossier en <b>revue fraude</b>, jamais en refus automatique (clause C-04).
        Confiance = complétude ${f2(d.confidence_breakdown.completeness)} × extraction ${f2(d.confidence_breakdown.extraction)} × accord ${f2(d.confidence_breakdown.agreement)}.</div>
    </div>
  </section>`;
}

function whatIfHtml(c) {
  const raw = state.original.claim, inc = raw.incident || {};
  const atts = (raw.attachments || []).map((a) => (typeof a === "string" ? a : a.path));
  const keep = new Set((c.claim.attachments || []).map((a) => (typeof a === "string" ? a : a.path)));
  const cur = c.claim, cinc = cur.incident || {};
  return `<section class="panel whatif">
    <div class="panel-head"><h2>Simulation · cas dégradé</h2><span class="small muted">rejoue toute la chaîne</span></div>
    <div class="panel-body">
      <div class="field"><label>Pièces jointes (décocher pour retirer)</label>
        <div class="checks">${atts.map((p) => `<label><input type="checkbox" name="att" value="${esc(p)}" ${keep.has(p) ? "checked" : ""}> <span class="mono">${esc(p.split("/").pop())}</span></label>`).join("") || '<span class="muted small">aucune pièce</span>'}</div>
      </div>
      <div class="grid2">
        <div class="field"><label for="wi-date">Date du sinistre</label><input class="input" id="wi-date" value="${esc(cinc.date ?? inc.date ?? "")}"></div>
        <div class="field"><label for="wi-amount">Montant déclaré (€)</label><input class="input num" id="wi-amount" type="number" step="50" value="${esc(cur.estimated_amount_eur ?? cinc.estimated_amount_eur ?? "")}"></div>
      </div>
      <div class="field"><label for="wi-desc">Récit du sinistre</label><input class="input" id="wi-desc" value="${esc(cinc.description ?? "")}"></div>
      <div class="btn-row"><button class="btn" id="wi-run">Rejouer la chaîne</button><button class="btn ghost" id="wi-reset">Revenir au dossier d'origine</button></div>
    </div>
  </section>`;
}

function reviewHtml(c) {
  const d = c.decision;
  if (state.sim) return "";
  const events = c.review || [];
  const needs = d.route !== "automatic";
  return `<section class="panel">
    <div class="panel-head"><h2>Revue du gestionnaire</h2>${needs ? `<span class="badge status ${esc(c.review_status)}">${esc(LABEL.status[c.review_status])}</span>` : '<span class="small muted">décision automatique</span>'}</div>
    <div class="panel-body">
      ${needs ? `<p class="small muted" style="margin-top:0">VeriClaim propose, le gestionnaire décide. ${d.route === "fraud_review" ? "Les signaux ne prouvent rien : vérifiez les pièces citées avant toute conclusion." : "Le dossier ne peut pas être tranché sans vous."}</p>` : ""}
      <div class="grid2" style="display:grid;grid-template-columns:1fr 2fr;gap:.75rem">
        <div class="field"><label for="rv-who">Gestionnaire</label><input class="input" id="rv-who" value="${esc(localStorage.getItem("vc-handler") || "")}" placeholder="Nom"></div>
        <div class="field"><label for="rv-note">Commentaire</label><input class="input" id="rv-note" placeholder="Motif, pièce demandée, vérification faite…"></div>
      </div>
      <div class="btn-row">
        ${needs ? `<button class="btn" data-act="approve">Approuver la prise en charge</button>
        <button class="btn warn" data-act="request_document">Demander une pièce</button>
        <button class="btn danger" data-act="reject">Refuser</button>` : ""}
        <button class="btn ghost" data-act="comment">Ajouter une note</button>
      </div>
      <h3 style="margin-top:1.1rem">Piste d'audit</h3>
      <ul class="audit">
        <li><time>${esc(c.processed_at.replace("T", " ").replace("+00:00", " UTC"))}</time><span><b>VeriClaim</b> · ${esc(verdictLabel(d))}${d.eligible_amount_eur != null ? ` · ${eur(d.eligible_amount_eur)}` : ""}</span><span class="c">Proposition du système, confiance ${f2(d.confidence)}.</span></li>
        ${events.map((e) => `<li><time>${esc(e.at.replace("T", " ").replace("+00:00", " UTC"))}</time><span><b>${esc(e.handler)}</b> · ${esc(LABEL.status[e.action])}</span>${e.comment ? `<span class="c">${esc(e.comment)}</span>` : ""}</li>`).join("")}
      </ul>
    </div>
  </section>`;
}

function errorsHtml(d) {
  if (!d.errors.length) return `<section class="panel"><div class="panel-head"><h2>Erreurs</h2><span class="small ok-text">aucune</span></div></section>`;
  return `<section class="panel"><div class="panel-head"><h2>Erreurs observables</h2><span class="small muted">${d.errors.length}</span></div>
    <table class="plain"><thead><tr><th>Code</th><th>Étape</th><th>Message</th></tr></thead><tbody>
    ${d.errors.map((e) => `<tr><td><span class="chip">${esc(e.code)}</span></td><td class="mono small">${esc(e.stage)}</td><td>${esc(e.message)}</td></tr>`).join("")}
    </tbody></table></section>`;
}

function drawCase(c, animate = true) {
  const d = c.decision, key = verdictKey(d), exp = c.expected;
  const truthOk = exp && exp.route === d.route && exp.coverage_decision === d.decision;
  const orig = state.original.decision;
  const changed = state.sim && (orig.route !== d.route || orig.decision !== d.decision);

  view.innerHTML = `
    <div class="crumbs"><a href="#/inbox">← Dossiers</a><span>/</span><span>${esc(c.dataset_label)}</span>${exp?.scenario ? `<span>/</span><span>${esc(exp.scenario)}</span>` : ""}</div>
    <div class="case-title"><h1>Dossier <span class="mono" style="font-size:.8em;color:var(--blue)">${esc(c.claim_id)}</span></h1></div>
    ${state.sim ? `<div class="sim-banner"><span><b>Simulation</b> · dossier modifié, rien n'est enregistré.</span>
      <span class="delta">${changed ? `${esc(verdictLabel(orig))} → <b>${esc(verdictLabel(d))}</b>` : "décision inchangée"}</span></div>` : ""}
    <section class="panel verdict ${esc(key)}">
      <div class="main">
        <div class="label">${esc(verdictLabel(d))}</div>
        <div class="route">${badge("decision", d.decision, LABEL.decision[d.decision])} ${badge("route", d.route, LABEL.route[d.route])}</div>
      </div>
      <div class="kpi"><div class="k">Montant éligible</div><div class="v">${d.eligible_amount_eur != null ? eur(d.eligible_amount_eur) : "—"}</div><div class="sub">devis − franchise</div></div>
      <div class="kpi"><div class="k">Confiance</div><div class="v">${f2(d.confidence)}</div><div class="sub">seuil auto 0,70</div></div>
      <div class="kpi"><div class="k">Traitement</div><div class="v">${ms(d.timings_ms.total)}</div><div class="sub">coût 0 € · local</div></div>
      <div class="kpi"><div class="k">Score de fraude</div>${gauge(d.fraud_score, d.fraud_risk)}</div>
      <div class="explain"><span>${esc(d.explanation)}</span>${exp && !state.sim ? `<span class="truth ${truthOk ? "ok" : "ko"}">Label du jeu de test : <b>${esc(LABEL.decision[exp.coverage_decision])} · ${esc(LABEL.routeShort[exp.route])}</b> ${truthOk ? "✓" : "✗ désaccord"}</span>` : ""}</div>
    </section>
    ${pipelineHtml(d)}
    <div class="cols" style="margin-top:1rem">
      ${docsHtml(c)}
      ${evidenceHtml(c)}
      ${whyHtml(c)}
    </div>
    <div class="lower">
      <div style="display:grid;gap:1rem">
        ${errorsHtml(d)}
        <section><h3>Brouillon de lettre au client · à valider</h3><pre class="letter">${esc(c.letter)}</pre></section>
      </div>
      <div style="display:grid;gap:1rem">
        ${reviewHtml(c)}
        ${whatIfHtml(c)}
      </div>
    </div>`;

  // animations : etapes du pipeline puis jauge
  const stages = view.querySelectorAll(".stage");
  stages.forEach((s, i) => setTimeout(() => s.classList.add("lit"), animate ? 120 + i * 140 : 0));
  const fill = view.querySelector(".gauge .fill");
  requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.strokeDashoffset = fill.dataset.target; }));

  // survol : clause / signal -> preuves correspondantes
  view.querySelectorAll("[data-refs]").forEach((el) => {
    const ids = el.dataset.refs.split(" ").filter(Boolean);
    el.addEventListener("mouseenter", () => ids.forEach((id) => view.querySelector(`.ev[data-ev="${CSS.escape(id)}"]`)?.classList.add("hl")));
    el.addEventListener("mouseleave", () => view.querySelectorAll(".ev.hl").forEach((x) => x.classList.remove("hl")));
  });

  // revue
  view.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", async () => {
    const handler = view.querySelector("#rv-who").value.trim();
    const comment = view.querySelector("#rv-note").value.trim();
    if (!handler) { toast("Indiquez le nom du gestionnaire."); view.querySelector("#rv-who").focus(); return; }
    if ((b.dataset.act === "reject" || b.dataset.act === "request_document") && !comment) { toast("Un motif est obligatoire pour cette action."); view.querySelector("#rv-note").focus(); return; }
    localStorage.setItem("vc-handler", handler);
    try {
      const r = await api(`/api/claims/${encodeURIComponent(c.claim_id)}/review`, { method: "POST", body: JSON.stringify({ action: b.dataset.act, handler, comment }) });
      state.case = { ...state.case, review: r.events, review_status: r.review_status };
      await refreshClaims();
      toast("Action enregistrée dans la piste d'audit.");
      drawCase(state.case, false);
    } catch (err) { toast(err.message); }
  }));

  // simulation
  view.querySelector("#wi-run").addEventListener("click", async () => {
    const raw = JSON.parse(JSON.stringify(state.original.claim));
    const keep = [...view.querySelectorAll('input[name="att"]:checked')].map((x) => x.value);
    const all = (raw.attachments || []).map((a) => (typeof a === "string" ? a : a.path));
    raw.attachments = (raw.attachments || []).filter((a) => keep.includes(typeof a === "string" ? a : a.path));
    raw.incident = raw.incident || {};
    raw.incident.date = view.querySelector("#wi-date").value.trim() || null;
    raw.incident.description = view.querySelector("#wi-desc").value;
    const amount = view.querySelector("#wi-amount").value;
    const value = amount === "" ? null : Number(amount);
    if ("estimated_amount_eur" in raw || !("estimated_amount_eur" in raw.incident)) raw.estimated_amount_eur = value;
    else raw.incident.estimated_amount_eur = value;
    try {
      const res = await api("/api/claims/process", { method: "POST", body: JSON.stringify({ claim: raw, dataset: state.original.dataset }) });
      res._removed = all.filter((p) => !keep.includes(p));
      state.sim = true;
      state.case = res;
      drawCase(res, true);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) { toast(err.message); }
  });
  view.querySelector("#wi-reset").addEventListener("click", () => { state.sim = null; state.case = state.original; drawCase(state.case, true); });
}

/* ------------------------------------------------------------------ file de revue */
async function renderReview() {
  const data = await api("/api/reviews");
  const queue = data.queue;
  const pending = queue.filter((q) => q.review_status === "pending");
  view.innerHTML = `
    <div class="page-head"><div>
      <h1>File de revue</h1>
      <p class="lede">Dossiers que VeriClaim n'a pas tranchés seul : pièce manquante ou illisible, doute, ou contradictions à vérifier. Le système ne refuse jamais un dossier sur la seule base d'un signal de fraude.</p>
    </div></div>
    <div class="mgrid">
      <section class="panel">
        <div class="panel-head"><h2>À traiter</h2><span class="small muted">${pending.length} / ${queue.length}</span></div>
        <table class="grid"><thead><tr><th>Dossier</th><th>Routage</th><th>Motif</th><th class="num">Score</th><th>Statut</th></tr></thead><tbody>
        ${queue.map((c) => `<tr data-id="${esc(c.claim_id)}" tabindex="0">
          <td><span class="mono">${esc(c.claim_id)}</span></td>
          <td>${badge("route", c.route, LABEL.routeShort[c.route])}</td>
          <td class="small">${esc(c.scenario || c.dataset_label)}</td>
          <td class="num">${c.fraud_risk === "unknown" ? "—" : f2(c.fraud_score)}</td>
          <td><span class="badge status ${esc(c.review_status)}">${esc(LABEL.status[c.review_status])}</span></td></tr>`).join("")}
        </tbody></table>
      </section>
      <section class="panel">
        <div class="panel-head"><h2>Piste d'audit</h2><span class="small muted">${data.audit.length} action(s) · var/reviews.json</span></div>
        <div class="panel-body">
          ${data.audit.length ? `<ul class="audit">${data.audit.slice().reverse().map((e) => `<li><time>${esc(e.at.replace("T", " ").replace("+00:00", ""))}</time><span><a href="#/case/${encodeURIComponent(e.claim_id)}" class="mono">${esc(e.claim_id)}</a> · <b>${esc(e.handler)}</b> · ${esc(LABEL.status[e.action])} <span class="muted small">(système : ${esc(LABEL.routeShort[e.system_route])})</span></span>${e.comment ? `<span class="c">${esc(e.comment)}</span>` : ""}</li>`).join("")}</ul>`
          : '<p class="muted">Aucune action pour le moment. Ouvrez un dossier de la file pour l\'approuver, le refuser ou demander une pièce.</p>'}
        </div>
      </section>
    </div>`;
  view.querySelectorAll("tr[data-id]").forEach((tr) => tr.addEventListener("click", () => { location.hash = `#/case/${encodeURIComponent(tr.dataset.id)}`; }));
}

/* ------------------------------------------------------------------ tableau d'evaluation */
function cmHtml(cm) {
  const routes = ["automatic", "human_review", "fraud_review"];
  const max = Math.max(1, ...routes.flatMap((e) => routes.map((p) => cm[e][p])));
  return `<table class="cm"><thead><tr><th></th>${routes.map((p) => `<th>${LABEL.routeShort[p]}</th>`).join("")}</tr></thead><tbody>
    ${routes.map((e) => `<tr><th class="row">${LABEL.routeShort[e]}</th>${routes.map((p) => {
      const v = cm[e][p], a = v / max, diag = e === p;
      const bg = v === 0 ? "var(--grey-100)" : diag ? `rgba(0,0,143,${0.15 + 0.75 * a})` : `rgba(196,20,28,${0.2 + 0.6 * a})`;
      return `<td style="background:${bg};color:${v && a > 0.45 ? "#fff" : "var(--ink)"}">${v}</td>`;
    }).join("")}</tr>`).join("")}
  </tbody></table><div class="small muted" style="margin-top:.4rem">lignes = attendu · colonnes = prédit</div>`;
}

function curveSvg(curve) {
  const W = 520, H = 200, P = { l: 36, r: 12, t: 10, b: 28 };
  const x = (t) => P.l + ((t - 0.1) / 0.7) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - v) * (H - P.t - P.b);
  const line = (key) => curve.filter((c) => c[key] !== null).map((c, i) => `${i ? "L" : "M"}${x(c.threshold).toFixed(1)},${y(c[key]).toFixed(1)}`).join(" ");
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Précision et rappel du score de fraude selon le seuil">
    ${[0, 0.25, 0.5, 0.75, 1].map((v) => `<line class="axis" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 4}" text-anchor="end">${v}</text>`).join("")}
    ${curve.map((c) => `<text x="${x(c.threshold)}" y="${H - 8}" text-anchor="middle">${c.threshold}</text>`).join("")}
    <line x1="${x(0.5)}" x2="${x(0.5)}" y1="${P.t}" y2="${H - P.b}" stroke="var(--red)" stroke-dasharray="3 3"/>
    <path d="${line("precision")}" fill="none" stroke="var(--blue)" stroke-width="2"/>
    <path d="${line("recall")}" fill="none" stroke="var(--hold)" stroke-width="2"/>
    ${curve.filter((c) => c.precision !== null).map((c) => `<circle cx="${x(c.threshold)}" cy="${y(c.precision)}" r="3" fill="var(--blue)"/>`).join("")}
    ${curve.map((c) => `<circle cx="${x(c.threshold)}" cy="${y(c.recall ?? 0)}" r="3" fill="var(--hold)"/>`).join("")}
  </svg>
  <div class="legend"><span><i style="background:var(--blue)"></i>précision</span><span><i style="background:var(--hold)"></i>rappel</span><span><i style="background:var(--red)"></i>seuil actuel de revue fraude (0,5)</span></div>`;
}

const FIELD_LABEL = {
  "document.amount_eur": "Devis · montant", "document.estimate_date": "Devis · date", "document.zones": "Devis · zone",
  "image.damage_visible": "Photo · dommage visible", "image.zones": "Photo · zone",
};
const AGENT_LABEL = { form_agent: "Formulaire", document_agent: "Devis", image_agent: "Image" };

/* Qualite des etapes intermediaires (vericlaim/quality.py) : extraction, agents, soutien des citations. */
function qualityHtml(H) {
  const ex = H.extraction, ah = H.agent_health, cs = H.citation_support;
  if (!ex && !ah && !cs) return "";
  const extraction = ex ? `
    <div><h3 class="qh">Extraction <span class="small muted">valeurs relevées à la main</span></h3>
      <div class="qbig">${ex.fields_correct} / ${ex.fields_checked} <span class="small muted">champs exacts (${pct(ex.overall_accuracy)})</span></div>
      <table class="plain"><tbody>${Object.entries(ex.per_field).map(([f, v]) => `<tr><td>${esc(FIELD_LABEL[f] || f)}</td><td class="num">${v.correct} / ${v.n}</td><td class="num ${v.accuracy === 1 ? "ok-text" : "ko-text"}">${pct(v.accuracy)}</td></tr>`).join("")}
      <tr><td>Pièces illisibles refusées</td><td class="num">${ex.unreadable_refused.correct} / ${ex.unreadable_refused.expected}</td><td></td></tr></tbody></table>
      ${ex.mismatches.length ? `<p class="small muted">Écart : ${ex.mismatches.map((m) => `<span class="mono">${esc(m.piece.split("/").pop())}</span> (${esc(FIELD_LABEL[m.field] || m.field)}) attendu ${esc(JSON.stringify(m.expected))}, lu ${esc(JSON.stringify(m.extracted))}`).join(" ; ")}.</p>` : ""}
    </div>` : "";
  const agents = ah ? `
    <div><h3 class="qh">Exécution des agents</h3>
      <table class="plain"><thead><tr><th>Agent</th><th class="num">Exéc.</th><th class="num">OK</th><th class="num">Problème</th><th class="num">Plantage</th></tr></thead><tbody>
      ${Object.entries(ah.per_agent).map(([a, v]) => `<tr><td>${esc(AGENT_LABEL[a] || a)}</td><td class="num">${v.runs}</td><td class="num">${v.ok}</td><td class="num">${v.warning}</td><td class="num ${v.crash ? "ko-text" : ""}">${v.crash}</td></tr>`).join("")}
      </tbody></table>
      <p class="small muted">Erreurs de schéma : ${ah.schema_errors} · décisions rejetées par le contrôle des citations : ${ah.citation_rejections} · sorties régénérées : ${ah.regenerated_outputs} (chaîne déterministe : une sortie invalide part en revue).</p>
    </div>` : "";
  const cites = cs ? `
    <div><h3 class="qh">Les citations soutiennent-elles la décision ?</h3>
      <div class="qbig">${cs.decisions_fully_supported} / ${cs.decisions_checked} <span class="small muted">décisions entièrement soutenues</span></div>
      <p class="small">Preuves citées pertinentes : <b>${pct(cs.pertinent_citation_rate)}</b> (${cs.evidence_citations_checked} citations).</p>
      <p class="small muted">Vérificateur indépendant de l'arbitre : il refait le raisonnement avec les seules preuves citées (devis cité − franchise citée = montant accordé, date citée hors période citée…). Dix tests lui soumettent des décisions faussées : il les détecte toutes.</p>
      ${cs.unsupported.length ? `<ul class="errlist">${cs.unsupported.map((u) => `<li><span class="mono">${esc(u.claim_id)}</span> : ${esc(u.problems.join("; "))}</li>`).join("")}</ul>` : ""}
    </div>` : "";
  return `<section class="panel wide"><div class="panel-head"><h2>Qualité des étapes · jeu de test</h2><span class="small muted">vericlaim/quality.py</span></div>
    <div class="panel-body qgrid">${extraction}${agents}${cites}</div></section>`;
}

async function renderMetrics() {
  view.innerHTML = `<div class="loading">Chargement des métriques…</div>`;
  const m = await api("/api/metrics");
  const syn = m["synthetic-dataset"], ho = m["eval-holdout"], base = m["eval-holdout-v0-baseline"];
  if (!syn || !ho) { view.innerHTML = `<div class="panel panel-body">Lancez <span class="mono">python -m vericlaim metrics</span> pour générer les métriques.</div>`; return; }
  const S = syn.summary, H = ho.summary, B = base?.summary;
  const k = (label, h, s, fmt = pct, extra = "") => `<div class="kpi"><div class="k">${label}</div><div class="v">${fmt(h)}</div><div class="cmp">officiels ${fmt(s)}${extra}</div></div>`;
  const frH = H.fraud_review_detection, frS = S.fraud_review_detection;
  const wrong = ho.cases.filter((c) => H.wrong_cases.includes(c.claim_id));

  view.innerHTML = `
    <div class="page-head"><div>
      <h1>Évaluation</h1>
      <p class="lede">Chiffres générés par <span class="mono">python -m vericlaim metrics</span>. Le jeu de test (holdout, ${H.n_claims} dossiers) a été étiqueté à partir du contrat seul, avant lecture du code ; les 4 cas officiels ont servi au développement.</p>
    </div></div>
    <div class="kpis">
      ${k("Décision + routage exacts", H.decision_and_route_accuracy, S.decision_and_route_accuracy, pct, B ? ` · v0 ${pct(B.decision_and_route_accuracy)}` : "")}
      ${k("Taux de revue humaine", H.human_review_rate, S.human_review_rate, pct, ` · attendu ${pct(H.expected_human_review_rate)}`)}
      ${k("Revue fraude · F1", frH.f1, frS.f1, f2, ` · P ${f2(frH.precision)} R ${f2(frH.recall)}`)}
      ${k("Citations invalides", H.invalid_citation_rate, S.invalid_citation_rate, pct)}
      ${k("Latence p50 / p95", H.latency_ms.p50, S.latency_ms.p50, ms, ` · p95 ${ms(H.latency_ms.p95)}`)}
      ${k("Coût par dossier", H.estimated_cost_eur_per_claim, S.estimated_cost_eur_per_claim, (v) => v + " €", " · 100 % local")}
    </div>
    <div class="mgrid">
      <section class="panel"><div class="panel-head"><h2>Routage · jeu de test</h2><span class="small muted">${H.n_claims} dossiers</span></div>
        <div class="panel-body" style="display:flex;gap:2rem;flex-wrap:wrap">${cmHtml(H.route_confusion_matrix)}
          <table class="plain" style="max-width:340px"><thead><tr><th>Route</th><th class="num">P</th><th class="num">R</th><th class="num">F1</th></tr></thead><tbody>
          ${Object.entries(H.routing).map(([r, v]) => `<tr><td>${LABEL.routeShort[r]}</td><td class="num">${f2(v.precision)}</td><td class="num">${f2(v.recall)}</td><td class="num">${f2(v.f1)}</td></tr>`).join("")}
          </tbody></table></div></section>
      <section class="panel"><div class="panel-head"><h2>Score de fraude seul</h2><span class="small muted">précision / rappel selon le seuil</span></div>
        <div class="panel-body">${curveSvg(ho.score_curve)}
          <p class="small muted">Le score seul plafonne au seuil 0,5 (rappel ${f2(ho.score_curve.find((c) => c.threshold === 0.5).recall)}) : ce sont les contradictions matérielles (règle 4) qui envoient en revue fraude. Faire varier les seuils de l'arbitre de 0,3 à 0,7 ne change aucune route sur ce jeu.</p></div></section>
      <section class="panel"><div class="panel-head"><h2>Erreurs restantes</h2><span class="small muted">${wrong.length} sur ${H.n_claims}</span></div>
        <div class="panel-body">
          ${wrong.length ? `<ul class="errlist">${wrong.map((c) => `<li><a class="mono" href="#/case/${encodeURIComponent(c.claim_id)}">${esc(c.claim_id)}</a> · ${esc(c.scenario)}<br><span class="small muted">attendu ${esc(LABEL.routeShort[c.expected_route])}, obtenu ${esc(LABEL.routeShort[c.route])} — ${esc(c.explanation)}</span></li>`).join("")}</ul>` : '<p class="ok-text">Aucune erreur.</p>'}
          <p class="small muted">Faux positifs fraude : ${H.fraud_false_positives.join(", ") || "aucun"} · faux négatifs fraude : ${H.fraud_false_negatives.join(", ") || "aucun"}.</p>
          ${B ? `<p class="small muted">Avant les évolutions (moteur v0, même jeu) : ${pct(B.decision_and_route_accuracy)} exacts, erreurs ${esc(base.cases.filter((c) => c.route !== c.expected_route || c.decision !== c.expected_decision).map((c) => c.claim_id).join(", "))}. Deux corrections (zone de la photo, photo réutilisée) répondent à ces erreurs ; elles faisaient partie du cahier des charges, mais le jeu de test n'est plus parfaitement « aveugle » pour elles.</p>` : ""}
        </div></section>
      <section class="panel"><div class="panel-head"><h2>Latence par étape</h2><span class="small muted">moyenne, jeu de test</span></div>
        <div class="panel-body">
          ${(() => { const st = H.latency_ms.by_stage_mean; const mx = Math.max(...Object.values(st)); return `<table class="plain"><tbody>${Object.entries(st).map(([s, v]) => `<tr><td style="width:40%">${esc(LABEL.stage[s] || s)}</td><td><div class="minibar" style="width:100%;height:6px"><span style="width:${(v / mx) * 100}%"></span></div></td><td class="num" style="width:5rem">${ms(v)}</td></tr>`).join("")}</tbody></table>`; })()}
          <p class="small muted">Agents en parallèle p50 ${ms(H.latency_ms.p50)} contre ${ms(H.latency_ms.sequential_p50)} en séquence : les agents actuels sont légers, le gain viendra avec un modèle de vision ou un OCR. La première étape « agents » inclut le chargement de pypdf au premier dossier.</p>
        </div></section>
      ${qualityHtml(H)}
      <section class="panel wide" id="limits"><div class="panel-head"><h2>Limites connues</h2><span class="small muted">détail : rapport, sections 8 et 9</span></div>
        <div class="panel-body"><ul class="errlist">
          <li><b>Vraies photos.</b> Sans le classifieur VehiDE installé, une photo JPG ou PNG n'est jamais devinée : le dossier part en revue humaine.</li>
          <li><b>Écart de montant toléré jusqu'à 25 %.</b> CLM-HO-022 (devis 15 % au-dessus du montant déclaré) est pris en charge alors qu'un humain était attendu. Seuil métier non fixé par le contrat, laissé tel quel plutôt que réglé sur le jeu de test.</li>
          <li><b>Poids de fraude fixés à la main</b> et mesurés sur 26 dossiers synthétiques : ces chiffres valident la chaîne, pas une exactitude en production.</li>
          <li><b>Lecture par mots-clés.</b> Un type ou une zone exprimés autrement (« rayure sur la portière ») peuvent ne pas être reconnus ; le dossier part alors en revue humaine.</li>
          <li><b>Photo réutilisée :</b> détectée seulement si elle figure dans l'historique fourni ; une image trouvée sur Internet n'est pas reconnue.</li>
          <li><b>Non traités :</b> documents scannés (pas d'OCR), enregistrements audio, dossiers réels.</li>
        </ul></div></section>
      <section class="panel wide"><div class="panel-head"><h2>Détail par dossier · jeu de test</h2><span class="small muted">results/metrics-eval-holdout.md</span></div>
        <table class="grid"><thead><tr><th>Dossier</th><th>Scénario</th><th>Décision (attendu)</th><th>Routage (attendu)</th><th class="num">Score</th><th>Signaux</th><th></th></tr></thead><tbody>
        ${ho.cases.map((c) => { const ok = c.decision === c.expected_decision && c.route === c.expected_route; return `<tr data-id="${esc(c.claim_id)}">
          <td class="mono">${esc(c.claim_id)}</td><td class="small">${esc(c.scenario)}</td>
          <td>${badge("decision", c.decision, LABEL.decision[c.decision])} <span class="small muted">${esc(LABEL.decision[c.expected_decision])}</span></td>
          <td>${badge("route", c.route, LABEL.routeShort[c.route])} <span class="small muted">${esc(LABEL.routeShort[c.expected_route])}</span></td>
          <td class="num">${f2(c.fraud_score)}</td><td class="small muted">${esc(c.fraud_signals.filter((s) => !s.startsWith("Aucun")).length)}</td>
          <td class="${ok ? "ok-text" : "ko-text"}">${ok ? "✓" : "✗"}</td></tr>`; }).join("")}
        </tbody></table></section>
    </div>`;
  view.querySelectorAll("tr[data-id]").forEach((tr) => tr.addEventListener("click", () => { location.hash = `#/case/${encodeURIComponent(tr.dataset.id)}`; }));
}

route();
