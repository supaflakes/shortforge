"use strict";

// En-tête exigé par le serveur pour toute action (protection contre les autres sites).
const API_HEADERS = { "X-Auto-Transcript": "1" };
const SPEAKER_COLORS = ["#1F5FAD", "#B5470F", "#2E7D32", "#8E24AA", "#C62828", "#00838F", "#6D4C41", "#5D6D7E"];

const state = {
  models: [],
  file: null,
  jobId: null,
  result: null,
  names: {},
  modelsTimer: null,
  jobTimer: null,
  previewTimer: null,
  modelsToggledByUser: false,
};

const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------------------
// Préférences mémorisées dans le navigateur (facultatif)
// ---------------------------------------------------------------------------

const PREFS_KEY = "auto-transcript-prefs";

function loadPrefs() {
  try {
    return JSON.parse(localStorage.getItem(PREFS_KEY)) || {};
  } catch {
    return {};
  }
}

function savePrefs() {
  const prefs = {
    model: $("model-select").value,
    language: $("language-select").value,
    diarize: $("diarize").checked,
    speakers: $("speakers-select").value,
    format: currentFormat(),
    show_speakers: $("opt-speakers").checked,
    show_timestamps: $("opt-timestamps").checked,
    wps: $("opt-wps").value,
    chars_on: $("opt-chars-on").checked,
    chars: $("opt-chars").value,
    upper: $("opt-upper").checked,
    punct: $("opt-punct").checked,
    sentences: $("opt-sentences").checked,
    pause: $("opt-pause").value,
    davinci_mode: davinciMode(),
    style: davinciStyle(),
  };
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    /* stockage indisponible : sans importance */
  }
}

function applyPrefs() {
  const p = loadPrefs();
  if (p.language !== undefined) $("language-select").value = p.language;
  if (p.diarize !== undefined) $("diarize").checked = p.diarize;
  if (p.speakers !== undefined) $("speakers-select").value = p.speakers;
  if (p.format) {
    const radio = document.querySelector(`input[name="format"][value="${p.format}"]`);
    if (radio) radio.checked = true;
  }
  if (p.show_speakers !== undefined) $("opt-speakers").checked = p.show_speakers;
  if (p.show_timestamps !== undefined) $("opt-timestamps").checked = p.show_timestamps;
  if (p.wps) $("opt-wps").value = p.wps;
  if (p.chars_on !== undefined) $("opt-chars-on").checked = p.chars_on;
  if (p.chars) $("opt-chars").value = p.chars;
  if (p.upper !== undefined) $("opt-upper").checked = p.upper;
  if (p.punct !== undefined) $("opt-punct").checked = p.punct;
  if (p.sentences !== undefined) $("opt-sentences").checked = p.sentences;
  if (p.pause && document.querySelector(`#opt-pause option[value="${p.pause}"]`)) $("opt-pause").value = p.pause;
  if (p.davinci_mode) {
    const radio = document.querySelector(`input[name="davinci-mode"][value="${p.davinci_mode}"]`);
    if (radio) radio.checked = true;
  }
  if (p.style) {
    const st = p.style;
    if (st.size) $("st-size").value = st.size * 100;
    if (st.position !== undefined) $("st-pos").value = Math.round(st.position * 100);
    if (st.font) $("st-font").value = st.font;
    if (st.font_style) $("st-weight").value = st.font_style;
    if (st.color) $("st-color").value = st.color;
    if (st.outline_color) $("st-outline-color").value = st.outline_color;
    if (st.outline !== undefined) $("st-outline").value = Math.round(st.outline * 100);
    if (st.animation !== undefined) $("st-anim").checked = st.animation;
  }
  $("wps-value").textContent = $("opt-wps").value;
  $("speakers-row").hidden = !$("diarize").checked;
  return p;
}

// ---------------------------------------------------------------------------
// Outils
// ---------------------------------------------------------------------------

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { ...API_HEADERS, ...(options.headers || {}) },
  });
  if (!response.ok) {
    let message = "";
    try {
      message = (await response.json()).error;
    } catch {
      /* réponse sans détail */
    }
    throw new Error(message || `Erreur ${response.status}`);
  }
  return response;
}

function formatSize(mb) {
  return mb >= 1000 ? `${(mb / 1000).toFixed(1).replace(".", ",")} Go` : `${mb} Mo`;
}

function formatBytes(bytes) {
  return formatSize(Math.max(1, Math.round(bytes / 1e6)));
}

function formatDuration(seconds) {
  seconds = Math.round(seconds);
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  if (h) return `${h} h ${String(m).padStart(2, "0")} min`;
  if (m) return `${m} min ${String(s).padStart(2, "0")} s`;
  return `${s} s`;
}

function formatEta(seconds) {
  if (seconds < 60) return "moins d'une minute";
  return `environ ${formatDuration(Math.ceil(seconds / 60) * 60).replace(" 00 s", "")}`;
}

function clock(seconds) {
  seconds = Math.floor(seconds);
  const h = String(Math.floor(seconds / 3600)).padStart(2, "0");
  const m = String(Math.floor((seconds % 3600) / 60)).padStart(2, "0");
  const s = String(seconds % 60).padStart(2, "0");
  return `${h}:${m}:${s}`;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    if (child !== null && child !== undefined) node.append(child);
  }
  return node;
}

// ---------------------------------------------------------------------------
// Modèles
// ---------------------------------------------------------------------------

async function refreshModels() {
  try {
    state.models = await (await api("/api/models")).json();
  } catch (error) {
    console.error(error);
    return;
  }
  renderModels();
  renderModelSelect();
  clearTimeout(state.modelsTimer);
  if (state.models.some((m) => m.status === "en_cours")) {
    state.modelsTimer = setTimeout(refreshModels, 800);
  }
}

function renderModels() {
  const list = $("model-list");
  list.replaceChildren();
  for (const model of state.models) {
    const name = el("div", { class: "model-name" }, model.name);
    if (model.recommended) name.append(el("span", { class: "badge" }, "Recommandé"));
    if (model.installed) name.append(el("span", { class: "badge ok" }, "Installé"));
    name.append(el("span", { class: "badge size" }, formatSize(model.size_mb)));

    const actions = el("div", { class: "model-actions" });
    const item = el("li", { class: "model" + (model.installed ? " installed" : "") }, name);

    if (model.installed) {
      actions.append(el("button", { class: "btn small danger", onclick: () => deleteModel(model) }, "Supprimer"));
    } else if (model.status === "en_cours") {
      actions.append(
        el("span", { class: "hint small" }, `${Math.floor(model.progress * 100)} %`),
        el("button", { class: "btn small", onclick: () => cancelDownload(model) }, "Annuler"),
      );
    } else {
      actions.append(
        el("button", { class: "btn small" + (model.recommended ? " primary" : ""), onclick: () => downloadModel(model) },
          model.status === "erreur" ? "Réessayer" : "Télécharger"),
      );
    }
    item.append(actions, el("div", { class: "model-desc" }, model.description));
    if (model.status === "en_cours") {
      const bar = el("div", { class: "bar" }, el("div"));
      bar.firstChild.style.width = `${model.progress * 100}%`;
      item.append(bar);
    }
    if (model.error) item.append(el("div", { class: "model-error" }, model.error));
    list.append(item);
  }

  const installed = state.models.filter((m) => m.installed && m.kind === "whisper").length;
  $("models-summary").textContent = installed
    ? `${installed} modèle${installed > 1 ? "s" : ""} installé${installed > 1 ? "s" : ""}`
    : "Aucun modèle installé";
  if (!state.modelsToggledByUser) setModelsOpen(installed === 0);
}

function setModelsOpen(open) {
  $("models-toggle").setAttribute("aria-expanded", String(open));
  $("models-body").hidden = !open;
}

function renderModelSelect() {
  const select = $("model-select");
  const previous = select.value || loadPrefs().model;
  const installed = state.models.filter((m) => m.installed && m.kind === "whisper");
  select.replaceChildren();
  if (!installed.length) {
    select.append(el("option", { value: "" }, "Aucun modèle : téléchargez-en un ci-dessus"));
    select.disabled = true;
  } else {
    select.disabled = false;
    for (const model of installed) select.append(el("option", { value: model.id }, model.name));
    if (installed.some((m) => m.id === previous)) select.value = previous;
  }
  updateStartButton();
}

async function downloadModel(model) {
  try {
    await api(`/api/models/${model.id}/download`, { method: "POST" });
  } catch (error) {
    alert(error.message);
  }
  refreshModels();
}

async function cancelDownload(model) {
  await api(`/api/models/${model.id}/cancel`, { method: "POST" }).catch(() => {});
  setTimeout(refreshModels, 600);
}

async function deleteModel(model) {
  if (!confirm(`Supprimer le modèle « ${model.name} » ?\nIl faudra le télécharger à nouveau pour l'utiliser.`)) return;
  try {
    await api(`/api/models/${model.id}`, { method: "DELETE" });
  } catch (error) {
    alert(error.message);
  }
  refreshModels();
}

// ---------------------------------------------------------------------------
// Choix du fichier
// ---------------------------------------------------------------------------

function setFile(file) {
  state.file = file || null;
  const zone = $("dropzone");
  if (state.file) {
    zone.classList.add("has-file");
    $("dz-title").textContent = state.file.name;
    $("dz-sub").textContent = `${formatBytes(state.file.size)} · cliquez pour choisir un autre fichier`;
  } else {
    zone.classList.remove("has-file");
    $("dz-title").textContent = "Glissez votre fichier audio ou vidéo ici";
    $("dz-sub").textContent = "ou cliquez pour le choisir (MP3, WAV, M4A, MP4, MOV, MKV…)";
  }
  updateStartButton();
}

function updateStartButton() {
  $("start-btn").disabled = !(state.file && $("model-select").value);
}

function setupDropzone() {
  const zone = $("dropzone");
  $("file-input").addEventListener("change", (e) => setFile(e.target.files[0]));
  for (const type of ["dragenter", "dragover"]) {
    zone.addEventListener(type, (e) => {
      e.preventDefault();
      zone.classList.add("over");
    });
  }
  for (const type of ["dragleave", "drop"]) {
    zone.addEventListener(type, () => zone.classList.remove("over"));
  }
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    if (e.dataTransfer.files.length) setFile(e.dataTransfer.files[0]);
  });
  // Évite que le navigateur ouvre le fichier si on le lâche à côté de la zone.
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => e.preventDefault());
}

// ---------------------------------------------------------------------------
// Transcription
// ---------------------------------------------------------------------------

function showOnly(cardId) {
  for (const id of ["setup-card", "progress-card", "result-card"]) $(id).hidden = id !== cardId;
  $(cardId).scrollIntoView({ behavior: "smooth", block: "start" });
}

function showSetupNotice(message) {
  const notice = $("setup-notice");
  notice.textContent = message || "";
  notice.hidden = !message;
  notice.classList.toggle("error", Boolean(message));
}

function setProgress(fraction, stage, eta = "") {
  const percent = Math.floor(Math.max(0, Math.min(fraction, 1)) * 100);
  $("progress-bar").style.width = `${percent}%`;
  $("progress-percent").textContent = `${percent} %`;
  $("progress-stage").textContent = stage;
  $("progress-eta").textContent = eta;
}

function startTranscription() {
  if (!state.file) return;
  savePrefs();
  showSetupNotice("");
  const params = new URLSearchParams({
    name: state.file.name,
    model: $("model-select").value,
    language: $("language-select").value,
    diarize: $("diarize").checked ? "1" : "0",
    speakers: $("speakers-select").value,
  });

  $("progress-file").textContent = state.file.name;
  setProgress(0, "Envoi du fichier à l'application…");
  $("cancel-btn").disabled = false;
  showOnly("progress-card");

  const xhr = new XMLHttpRequest();
  state.upload = xhr;
  xhr.open("POST", `/api/jobs?${params}`);
  xhr.setRequestHeader("X-Auto-Transcript", "1");
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) setProgress(0, `Envoi du fichier à l'application… ${Math.floor((e.loaded / e.total) * 100)} %`);
  };
  xhr.onload = () => {
    state.upload = null;
    let data = {};
    try {
      data = JSON.parse(xhr.responseText);
    } catch {
      /* réponse illisible */
    }
    if (xhr.status !== 200 || !data.id) {
      showOnly("setup-card");
      showSetupNotice(data.error || "L'envoi du fichier a échoué.");
      return;
    }
    state.jobId = data.id;
    pollJob();
  };
  xhr.onerror = () => {
    state.upload = null;
    showOnly("setup-card");
    showSetupNotice("Impossible de joindre l'application. Est-elle toujours ouverte ?");
  };
  xhr.onabort = () => {
    state.upload = null;
    showOnly("setup-card");
  };
  xhr.send(state.file);
}

async function pollJob() {
  clearTimeout(state.jobTimer);
  let job;
  try {
    job = await (await api(`/api/jobs/${state.jobId}`)).json();
  } catch (error) {
    state.jobTimer = setTimeout(pollJob, 1500);
    return;
  }

  if (job.status === "termine") {
    showResult(job);
    return;
  }
  if (job.status === "erreur") {
    showOnly("setup-card");
    showSetupNotice(job.error || "La transcription a échoué.");
    return;
  }
  if (job.status === "annule") {
    showOnly("setup-card");
    return;
  }

  const eta = job.eta_seconds ? `Temps restant estimé pour cette étape : ${formatEta(job.eta_seconds)}` : "";
  setProgress(job.progress, job.stage, eta);
  state.jobTimer = setTimeout(pollJob, 700);
}

async function cancelTranscription() {
  $("cancel-btn").disabled = true;
  if (state.upload) {
    state.upload.abort();
    return;
  }
  if (state.jobId) {
    await api(`/api/jobs/${state.jobId}/cancel`, { method: "POST" }).catch(() => {});
    setProgress(0, "Annulation…");
  }
}

// ---------------------------------------------------------------------------
// Résultat et export
// ---------------------------------------------------------------------------

function currentFormat() {
  return document.querySelector('input[name="format"]:checked').value;
}

// « subtitles » : vrais sous-titres ; « titles » : titres Text+ animés.
function davinciMode() {
  return document.querySelector('input[name="davinci-mode"]:checked').value;
}

function showResult(job) {
  const result = job.result;
  state.result = result;
  state.names = {};

  $("result-file").textContent = job.name;
  const facts = [
    `Durée : ${formatDuration(result.duration)}`,
    `Langue : ${result.language_name}`,
    `${result.word_count.toLocaleString("fr-FR")} mots`,
    `Modèle : ${result.model_name}`,
  ];
  if (result.has_speakers) {
    const n = result.speakers.length;
    facts.splice(2, 0, `${n} personne${n > 1 ? "s" : ""}`);
  }
  if (job.elapsed) facts.push(`Calculé en ${formatDuration(job.elapsed)}${job.device === "cuda" ? " (carte graphique)" : ""}`);
  $("result-facts").replaceChildren(...facts.map((f) => el("li", {}, f)));
  $("result-warnings").replaceChildren(...result.warnings.map((w) => el("p", { class: "notice" }, w)));

  const names = $("names");
  names.replaceChildren();
  $("names-section").hidden = !result.has_speakers;
  if (result.has_speakers) {
    for (const speaker of result.speakers) {
      const input = el("input", { type: "text", placeholder: `Personne ${speaker + 1}`, "aria-label": `Nom de la personne ${speaker + 1}` });
      input.addEventListener("input", () => {
        state.names[speaker] = input.value;
        schedulePreview();
      });
      const dot = el("span", { class: "dot" });
      dot.style.background = SPEAKER_COLORS[speaker % SPEAKER_COLORS.length];
      names.append(el("label", {}, dot, input));
    }
  }
  $("opt-speakers-wrap").hidden = !result.has_speakers;

  showOnly("result-card");
  updateExportOptions();
  refreshModels(); // le modèle de séparation des voix a pu être téléchargé entre-temps
}

function updateExportOptions() {
  const format = currentFormat();
  const subtitles = format === "srt" || format === "davinci";
  const titles = format === "davinci" && davinciMode() === "titles";
  $("srt-options").hidden = !subtitles;
  $("text-options").hidden = subtitles;
  $("chars-wrap").hidden = titles;
  $("autofit-note").hidden = !titles;
  $("titles-style").hidden = !titles;
  for (const item of document.querySelectorAll(".mode-subtitles")) item.hidden = titles;
  for (const item of document.querySelectorAll(".mode-titles")) item.hidden = !titles;
  $("srt-tip").hidden = format !== "srt";
  $("davinci-options").hidden = format !== "davinci";
  $("davinci-mode-options").hidden = format !== "davinci";
  $("download-btn").hidden = format === "davinci";
  if (format !== "davinci") $("davinci-result").hidden = true;
  if (format === "davinci" && !state.davinciChecked) checkDavinciScript();
  updatePhone();
  $("opt-speakers-wrap").hidden = !(state.result && state.result.has_speakers) || format === "dialogue";
  $("dialogue-notice").hidden = !(format === "dialogue" && state.result && !state.result.has_speakers);
  $("wps-value").textContent = $("opt-wps").value;
  $("chars-value").textContent = $("opt-chars").value;
  $("chars-field").hidden = !$("opt-chars-on").checked;
  $("download-btn").textContent = {
    texte: "Télécharger le fichier texte",
    word: "Télécharger le document Word",
    dialogue: "Télécharger le dialogue",
    srt: "Télécharger les sous-titres (.srt)",
    davinci: "",
  }[format];
  savePrefs();
  schedulePreview();
}

function exportOptions(extra = {}) {
  return {
    format: currentFormat(),
    show_speakers: $("opt-speakers").checked,
    show_timestamps: $("opt-timestamps").checked,
    names: state.names,
    words_per_subtitle: Number($("opt-wps").value),
    max_chars: $("opt-chars-on").checked ? Number($("opt-chars").value) : 0,
    uppercase: $("opt-upper").checked,
    remove_punctuation: $("opt-punct").checked,
    split_on_sentences: $("opt-sentences").checked,
    pause_split: Number($("opt-pause").value),
    davinci_mode: davinciMode(),
    style: davinciStyle(),
    ...extra,
  };
}

function davinciStyle() {
  return {
    font: $("st-font").value.trim() || "Open Sans",
    font_style: $("st-weight").value.trim() || "Bold",
    size: Number($("st-size").value) / 100,
    position: Number($("st-pos").value) / 100,
    color: $("st-color").value,
    outline_color: $("st-outline-color").value,
    outline: Number($("st-outline").value) / 100,
    animation: $("st-anim").checked,
  };
}

// Aperçu du sous-titre dans un écran de téléphone (format vertical 9:16).
function updatePhone(replay = false) {
  const st = davinciStyle();
  $("size-value").textContent = String(st.size * 100).replace(".", ",");
  $("pos-value").textContent = Math.round(st.position * 100);
  $("outline-value").textContent = Math.round(st.outline * 100);
  const text = $("phone-text");
  const width = $("phone").clientWidth || 216;
  const fontSize = st.size * width;
  text.style.fontSize = `${fontSize}px`;
  text.style.bottom = `${st.position * 100}%`;
  text.style.color = st.color;
  text.style.webkitTextStroke = `${(st.outline * fontSize * 1.6).toFixed(2)}px ${st.outline_color}`;
  text.style.fontFamily = `"${st.font}", "AT Open Sans", sans-serif`;
  // Comme dans DaVinci : un mot trop long pour l'écran est affiché un peu plus petit.
  if (text.scrollWidth > text.clientWidth) {
    const fitted = fontSize * (text.clientWidth / text.scrollWidth);
    text.style.fontSize = `${fitted}px`;
    text.style.webkitTextStroke = `${(st.outline * fitted * 1.6).toFixed(2)}px ${st.outline_color}`;
  }
  if (replay && st.animation) {
    text.classList.remove("pop");
    void text.offsetWidth; // relance l'animation
    text.classList.add("pop");
  }
}

async function checkDavinciScript() {
  state.davinciChecked = true;
  try {
    const status = await (await api("/api/davinci", { method: "POST" })).json();
    $("davinci-status").textContent = status.installed
      ? "Script installé dans DaVinci Resolve : menu Workspace › Scripts › Auto Transcript."
      : status.resolve_found
        ? `Le script n'a pas pu être installé dans DaVinci Resolve (${status.error}).`
        : "DaVinci Resolve n'a pas été trouvé sur cet ordinateur : installez-le puis relancez Auto Transcript.";
  } catch (error) {
    $("davinci-status").textContent = "";
  }
}

async function sendToDavinci() {
  const button = $("davinci-btn");
  const result = $("davinci-result");
  button.disabled = true;
  try {
    const response = await api(`/api/jobs/${state.jobId}/davinci`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(exportOptions()),
    });
    const data = await response.json();
    result.classList.remove("error");
    result.classList.add("success");
    result.textContent = `✓ ${data.count} sous-titres prêts. Dans DaVinci Resolve : ouvrez la timeline de votre vidéo, `
      + "puis menu Workspace › Scripts › Auto Transcript.";
    if (!data.script.installed) {
      result.textContent += " (Attention : le script n'est pas installé dans DaVinci Resolve, voir ci-dessous.)";
    }
  } catch (error) {
    result.classList.remove("success");
    result.classList.add("error");
    result.textContent = error.message;
  } finally {
    result.hidden = false;
    button.disabled = false;
  }
}

function schedulePreview() {
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(updatePreview, 150);
}

async function updatePreview() {
  if (!state.jobId || !state.result) return;
  try {
    const response = await api(`/api/jobs/${state.jobId}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(exportOptions({ preview: true })),
    });
    const data = await response.json();
    $("preview").textContent = data.text + (data.truncated ? "\n…" : "");
    if (data.longest) {
      $("phone-text").textContent = data.longest;
      updatePhone(true);
    }
    const longest = $("preview-longest");
    longest.hidden = !data.longest;
    if (data.longest) {
      longest.textContent = `Sous-titre le plus long : ${data.longest.length} caractères (« ${data.longest} »). `
        + "S'il rentre à l'écran, tous les autres rentrent aussi.";
    }
  } catch (error) {
    $("preview").textContent = error.message;
  }
}

async function download() {
  const button = $("download-btn");
  button.disabled = true;
  try {
    const response = await api(`/api/jobs/${state.jobId}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(exportOptions()),
    });
    const blob = await response.blob();
    const name = decodeURIComponent(response.headers.get("X-Filename") || "transcription.txt");
    const url = URL.createObjectURL(blob);
    const link = el("a", { href: url, download: name });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (error) {
    alert(error.message);
  } finally {
    button.disabled = false;
  }
}

function newTranscription() {
  state.jobId = null;
  state.result = null;
  setFile(null);
  $("file-input").value = "";
  showOnly("setup-card");
}

// ---------------------------------------------------------------------------
// Démarrage
// ---------------------------------------------------------------------------

async function init() {
  setupDropzone();

  try {
    const info = await (await api("/api/info")).json();
    const select = $("language-select");
    for (const lang of info.languages) select.append(el("option", { value: lang.code }, lang.name));
    $("foot").textContent = `Auto Transcript ${info.version} · Modèles enregistrés dans : ${info.models_dir}`;
  } catch (error) {
    showSetupNotice("Impossible de joindre l'application. Relancez-la puis rechargez cette page.");
  }
  applyPrefs();

  $("models-toggle").addEventListener("click", () => {
    state.modelsToggledByUser = true;
    setModelsOpen($("models-toggle").getAttribute("aria-expanded") !== "true");
  });
  $("diarize").addEventListener("change", () => {
    $("speakers-row").hidden = !$("diarize").checked;
    savePrefs();
  });
  for (const id of ["model-select", "language-select", "speakers-select"]) {
    $(id).addEventListener("change", () => {
      updateStartButton();
      savePrefs();
    });
  }
  $("start-btn").addEventListener("click", startTranscription);
  $("cancel-btn").addEventListener("click", cancelTranscription);
  $("new-btn").addEventListener("click", newTranscription);
  $("download-btn").addEventListener("click", download);
  for (const radio of document.querySelectorAll('input[name="format"], input[name="davinci-mode"]')) {
    radio.addEventListener("change", () => {
      $("davinci-result").hidden = true;
      updateExportOptions();
    });
  }
  for (const id of ["opt-speakers", "opt-timestamps", "opt-upper", "opt-punct", "opt-sentences", "opt-pause"]) {
    $(id).addEventListener("change", updateExportOptions);
  }
  $("opt-wps").addEventListener("input", updateExportOptions);
  $("opt-chars").addEventListener("input", updateExportOptions);
  for (const id of ["st-size", "st-pos", "st-outline", "st-color", "st-outline-color", "st-font", "st-weight"]) {
    $(id).addEventListener("input", () => {
      updatePhone();
      savePrefs();
      if (id === "st-size") schedulePreview(); // la taille change le découpage
    });
  }
  $("st-anim").addEventListener("change", () => {
    updatePhone(true);
    savePrefs();
  });
  $("davinci-btn").addEventListener("click", sendToDavinci);
  $("opt-chars-on").addEventListener("change", updateExportOptions);

  await refreshModels();
}

init();
