"use strict";

// En-tête exigé par le serveur pour toute action (protection contre les autres sites).
const API_HEADERS = { "X-Auto-Transcript": "1" };
const SPEAKER_COLORS = ["#1F5FAD", "#B5470F", "#2E7D32", "#8E24AA", "#C62828", "#00838F", "#6D4C41", "#5D6D7E"];

const state = {
  models: [],
  modelSelectKey: "", // modèles proposés dans la liste déroulante (pour ne pas la reconstruire pour rien)
  file: null, // fichier choisi : un File (envoyé à l'application) ou { path, name, size } (lu là où il est)
  pendingDrop: null, // fichier déposé dans la fenêtre de bureau : on attend son chemin (voir desktopFileDropped)
  jobId: null,
  // Numéro de ce qui est affiché : il change à chaque ouverture d'une
  // transcription et à chaque retour à l'accueil. Une réponse du serveur qui
  // arrive après ce changement est ignorée (voir stillShowing).
  view: 0,
  jobStartedAt: 0, // début de l'envoi du fichier (temps écoulé affiché pendant la transcription)
  fileSent: false, // le fichier a été envoyé à l'application (étape « Envoi »), plutôt que lu là où il est
  jobRunning: false, // une transcription est en cours (confirmation avant de fermer la page)
  audio: null, // AudioContext pour le son de fin, créé au clic sur « Lancer » (geste de l'utilisateur)
  result: null,
  names: {}, // noms donnés aux personnes : numéro → nom
  namesTimer: null, // enregistrement des noms (un peu après la frappe)
  namesFor: null, // transcription dont les noms attendent d'être enregistrés
  history: [], // transcriptions récentes (gardées sur l'ordinateur)
  exportFilename: "",

  upload: null, // envoi du fichier en cours (XMLHttpRequest)
  modelsTimer: null,
  jobTimer: null,
  previewTimer: null,
  toastTimer: null,
};

const $ = (id) => document.getElementById(id);

// La transcription affichée quand une demande a été faite (`view` : state.view
// à ce moment-là) l'est-elle toujours ? Sinon, la réponse ne doit rien changer
// à l'écran : elle concerne une transcription que l'utilisateur a quittée.
function stillShowing(view) {
  return view === state.view;
}

// Choix côte à côte (boutons radio de même nom).
function radioValue(name) {
  const radio = document.querySelector(`input[name="${name}"]:checked`);
  return radio ? radio.value : "";
}

function setRadio(name, value) {
  const radio = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (radio) radio.checked = true;
}

// Curseurs : la partie remplie (à gauche du bouton) suit la valeur.
function paintRange(input) {
  const min = Number(input.min || 0);
  const max = Number(input.max || 100);
  const fill = max > min ? ((Number(input.value) - min) / (max - min)) * 100 : 0;
  input.style.setProperty("--fill", `${fill}%`);
}

function paintRanges() {
  for (const input of document.querySelectorAll("input.rng")) paintRange(input);
}

document.addEventListener("input", (event) => {
  if (event.target.matches && event.target.matches("input.rng")) paintRange(event.target);
});

// Petites icônes dessinées (même style que celles de index.html).
const ICONS = {
  check: "M5 12l5 5 9-10",
  close: "M6 6l12 12M18 6L6 18",
  trash: "M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3",
  split: "M6 3a3 3 0 1 0 0 6 3 3 0 1 0 0-6M6 15a3 3 0 1 0 0 6 3 3 0 1 0 0-6M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12",
  merge: "M8 4v5l4 4 4-4V4M12 13v7",
  brush: "M3 21c3 0 5-2 5-5l5-5 3 3-5 5c-3 0-5 2-8 2zM13 8l3-3 3 3-3 3",
};

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "i");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

// ---------------------------------------------------------------------------
// Thème : automatique (réglage de l'ordinateur), clair ou sombre
// ---------------------------------------------------------------------------

const THEME_KEY = "auto-transcript-theme";
const THEME_CHOICES = ["auto", "light", "dark"];
const THEME_LABELS = { auto: "automatique (réglage de l'ordinateur)", light: "clair", dark: "sombre" };
const THEME_ICONS = {
  auto: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  light: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  dark: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
};
const lightScheme = window.matchMedia("(prefers-color-scheme: light)");

function themeChoice() {
  try {
    const stored = localStorage.getItem(THEME_KEY);
    return THEME_CHOICES.includes(stored) ? stored : "auto";
  } catch {
    return "auto";
  }
}

function applyTheme(choice) {
  const light = choice === "light" || (choice === "auto" && lightScheme.matches);
  document.documentElement.dataset.theme = light ? "light" : "dark";
  document.documentElement.dataset.themeChoice = choice;
  const button = $("theme-btn");
  button.title = `Thème : ${THEME_LABELS[choice]}. Cliquez pour changer.`;
  button.setAttribute("aria-label", `Thème : ${THEME_LABELS[choice]}`);
  $("theme-icon").innerHTML = THEME_ICONS[choice];
  if (typeof drawWave === "function") drawWave(); // la forme d'onde change de couleur avec le thème
}

function cycleTheme() {
  const next = THEME_CHOICES[(THEME_CHOICES.indexOf(themeChoice()) + 1) % THEME_CHOICES.length];
  try {
    localStorage.setItem(THEME_KEY, next);
  } catch {
    /* stockage indisponible : le choix vaut pour cette fois */
  }
  applyTheme(next);
  showToast(`Thème ${THEME_LABELS[next]}.`);
}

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
    speakers: radioValue("speakers"),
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
    notify: $("notify").checked,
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
  if (p.speakers !== undefined) setRadio("speakers", p.speakers);
  if (p.notify !== undefined) $("notify").checked = p.notify;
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
  $("wps-value").textContent = $("opt-wps").value;
  $("speakers-row").hidden = !$("diarize").checked;
  paintRanges();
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

// Nombre avec une décimale au plus, à la française (7,5 ; 7 ; 12).
function formatNumber(value) {
  return String(Math.round(value * 10) / 10).replace(".", ",");
}

// ---------------------------------------------------------------------------
// Enregistrement des fichiers : dans l'application de bureau, avec la fenêtre
// « Enregistrer sous » de l'ordinateur ; dans un navigateur, en téléchargement.
// ---------------------------------------------------------------------------

function desktopApi() {
  return window.pywebview && window.pywebview.api && window.pywebview.api.save_url ? window.pywebview.api : null;
}

// Dans la fenêtre de bureau, pywebview sait donner le chemin d'un fichier
// déposé sur Windows (Edge WebView2) et sur Mac : le fichier est alors lu
// directement là où il est, sans copie.
function desktopKnowsDropPaths() {
  const platform = window.pywebview && window.pywebview.platform;
  return Boolean(desktopApi()) && (platform === "edgechromium" || platform === "cocoa");
}

// ---------------------------------------------------------------------------
// Prévenir quand c'est terminé : un son, et une notification du système si
// la fenêtre n'est pas au premier plan (réglage « Prévenir quand c'est terminé »).
// ---------------------------------------------------------------------------

function notifyWanted() {
  return $("notify").checked;
}

// Appelé au clic sur « Lancer » ou « Créer la vidéo » (un geste de l'utilisateur) :
// le son pourra être joué plus tard, et le navigateur peut demander la permission.
function prepareNotifications() {
  if (!notifyWanted()) return;
  try {
    if (!state.audio) state.audio = new (window.AudioContext || window.webkitAudioContext)();
    if (state.audio.state === "suspended") state.audio.resume().catch(() => {});
  } catch {
    state.audio = null;
  }
  if (!desktopApi() && typeof Notification !== "undefined" && Notification.permission === "default") {
    Notification.requestPermission().catch(() => {});
  }
}

// Petit carillon (deux notes), fabriqué sur place : pas de fichier son à charger.
function playChime() {
  const audio = state.audio;
  if (!audio) return;
  try {
    const now = audio.currentTime;
    [[880, 0], [1174.66, 0.18]].forEach(([frequency, delay]) => {
      const oscillator = audio.createOscillator();
      const gain = audio.createGain();
      oscillator.type = "sine";
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(0.0001, now + delay);
      gain.gain.exponentialRampToValueAtTime(0.18, now + delay + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + delay + 0.5);
      oscillator.connect(gain).connect(audio.destination);
      oscillator.start(now + delay);
      oscillator.stop(now + delay + 0.55);
    });
  } catch {
    /* son indisponible : sans importance */
  }
}

function windowInFront() {
  return document.visibilityState === "visible" && document.hasFocus();
}

async function notifyDone(title, body) {
  if (!notifyWanted()) return;
  playChime();
  if (windowInFront()) return; // l'utilisateur voit déjà le résultat
  const desktop = desktopApi();
  try {
    if (desktop && desktop.notify) {
      await desktop.notify(title, body);
    } else if (typeof Notification !== "undefined" && Notification.permission === "granted") {
      new Notification(title, { body });
    }
  } catch (error) {
    console.error(error);
  }
}

// file : { name, url, body } (fichier fabriqué par l'application) ou { name, text }.
async function saveFile({ name, url = "", body = null, text = null }) {
  const desktop = desktopApi();
  if (desktop) {
    const path = text !== null
      ? await desktop.save_text(name, text)
      : await desktop.save_url(name, url, body ? JSON.stringify(body) : null);
    if (path) showToast(`Enregistré : ${path}`, "Afficher dans le dossier", () => desktop.reveal(path));
    return;
  }
  let href;
  if (text !== null) {
    href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  } else if (body) {
    const response = await api(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    href = URL.createObjectURL(await response.blob());
  } else {
    href = url; // gros fichier (vidéo) : téléchargé directement par le navigateur
  }
  const link = el("a", { href, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  if (href.startsWith("blob:")) setTimeout(() => URL.revokeObjectURL(href), 10000);
}

// Message en bas de la fenêtre. `kind` : "" (information) ou "error".
function showToast(message, actionLabel = "", action = null, kind = "") {
  const toast = $("toast");
  toast.classList.toggle("error", kind === "error");
  toast.replaceChildren(el("span", {}, message));
  if (action) {
    toast.append(el("button", { class: "btn small", type: "button", onclick: () => { action(); toast.hidden = true; } }, actionLabel));
  }
  toast.append(el("button", { class: "icon-btn", type: "button", "aria-label": "Fermer", onclick: () => { toast.hidden = true; } }, icon("close")));
  toast.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => { toast.hidden = true; }, kind === "error" ? 15000 : 12000);
}

function showError(message) {
  showToast(message, "", null, "error");
}

// Question avec deux boutons, dans une fenêtre de l'application (plutôt que
// la boîte « confirm » du navigateur). Renvoie true si l'utilisateur confirme.
function askConfirm(title, text = "", okLabel = "Confirmer") {
  const dialog = $("confirm-dialog");
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-text").hidden = !text;
  $("confirm-ok").textContent = okLabel;
  return new Promise((resolve) => {
    const finish = (value) => {
      $("confirm-ok").removeEventListener("click", onOk);
      $("confirm-cancel").removeEventListener("click", onCancel);
      dialog.removeEventListener("close", onClose);
      if (dialog.open) dialog.close();
      resolve(value);
    };
    const onOk = () => finish(true);
    const onCancel = () => finish(false);
    const onClose = () => finish(false); // touche Échap
    $("confirm-ok").addEventListener("click", onOk);
    $("confirm-cancel").addEventListener("click", onCancel);
    dialog.addEventListener("close", onClose);
    dialog.showModal();
    $("confirm-cancel").focus();
  });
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

function modelItem(model) {
  const name = el("div", { class: "model-name" }, model.name);
  if (model.recommended) name.append(el("span", { class: "badge" }, "Recommandé"));
  if (model.kind === "cuda") name.append(el("span", { class: "badge" }, "Carte graphique"));

  const actions = el("div", { class: "model-actions" });
  const item = el("li", { class: "model", "data-model": model.id, "data-state": model.status }, name);

  if (model.status === "a_supprimer") { // fichiers en cours d'utilisation : supprimés au prochain démarrage
    actions.append(el("span", { class: "model-state" }, "Supprimée au prochain démarrage"));
  } else if (model.installed) {
    actions.append(
      el("span", { class: "model-state" }, icon("check"), "Installé"),
      el("button", { class: "icon-btn danger", type: "button", title: "Supprimer ce modèle",
        "aria-label": `Supprimer le modèle ${model.name}`, onclick: () => deleteModel(model) }, icon("trash")),
    );
  } else if (model.status === "en_cours") {
    actions.append(
      el("span", { class: "mono faint model-percent" }, `${Math.floor(model.progress * 100)} %`),
      el("button", { class: "icon-btn", type: "button", title: "Annuler le téléchargement",
        "aria-label": "Annuler le téléchargement", onclick: () => cancelDownload(model) }, icon("close")),
    );
  } else {
    actions.append(
      el("button", { class: "btn small" + (model.recommended ? " primary" : ""), type: "button", onclick: () => downloadModel(model) },
        model.status === "erreur" ? "Réessayer" : "Télécharger"),
    );
  }
  item.append(actions, el("div", { class: "model-desc" }, `${formatSize(model.size_mb)} · ${model.description}`));
  if (model.status === "en_cours") {
    const meter = el("div", { class: "meter" }, el("div"));
    meter.firstChild.style.width = `${model.progress * 100}%`;
    item.append(meter);
  }
  if (model.error) item.append(el("div", { class: "model-error" }, model.error));
  return item;
}

// La liste est mise à jour sur place pendant un téléchargement (seule la
// progression change), sans être reconstruite à chaque fois.
function renderModels() {
  const list = $("model-list");
  const existing = new Map([...list.children].map((item) => [item.dataset.model, item]));
  // Un élément sans intérêt sur cet ordinateur (accélération NVIDIA sans carte NVIDIA) n'est pas montré.
  const items = state.models.filter((model) => model.available !== false).map((model) => {
    const item = existing.get(model.id);
    if (item && item.dataset.state === model.status && model.status === "en_cours") {
      item.querySelector(".model-percent").textContent = `${Math.floor(model.progress * 100)} %`;
      item.querySelector(".meter > div").style.width = `${model.progress * 100}%`;
      return item;
    }
    return modelItem(model);
  });
  list.replaceChildren(...items);

  const installed = state.models.filter((m) => m.installed && m.kind === "whisper").length;
  $("models-summary").textContent = installed
    ? `${installed} modèle${installed > 1 ? "s" : ""} installé${installed > 1 ? "s" : ""}`
    : "Aucun modèle installé";
}

function renderModelSelect() {
  const select = $("model-select");
  const installed = state.models.filter((m) => m.installed && m.kind === "whisper");
  const key = installed.map((m) => m.id).join(",");
  if (key !== state.modelSelectKey) { // la liste n'est reconstruite que si elle change
    state.modelSelectKey = key;
    const previous = select.value || loadPrefs().model;
    select.replaceChildren();
    if (!installed.length) {
      select.append(el("option", { value: "" }, "Aucun modèle : téléchargez-en un ci-dessous"));
      select.disabled = true;
    } else {
      select.disabled = false;
      for (const model of installed) select.append(el("option", { value: model.id }, model.name));
      if (installed.some((m) => m.id === previous)) select.value = previous;
    }
  }
  updateStartButton();
}

async function downloadModel(model) {
  try {
    await api(`/api/models/${model.id}/download`, { method: "POST" });
  } catch (error) {
    showError(error.message);
  }
  refreshModels();
}

async function cancelDownload(model) {
  await api(`/api/models/${model.id}/cancel`, { method: "POST" }).catch(() => {});
  setTimeout(refreshModels, 600);
}

async function deleteModel(model) {
  const ok = await askConfirm(`Supprimer le modèle « ${model.name} » ?`,
    "Il faudra le télécharger à nouveau pour l'utiliser.", "Supprimer");
  if (!ok) return;
  try {
    const data = await (await api(`/api/models/${model.id}`, { method: "DELETE" })).json();
    if (data.note) showToast(data.note);
  } catch (error) {
    showError(error.message);
  }
  refreshModels();
}

// ---------------------------------------------------------------------------
// Transcriptions récentes (historique)
// ---------------------------------------------------------------------------

const KIND_ICONS = {
  video: "M3 6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM16 10l5-3v10l-5-3",
  audio: "M9 18V6l10-2v12M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0M19 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
};

function formatDate(seconds) {
  const date = new Date(seconds * 1000);
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  if (sameDay) return `aujourd'hui à ${time}`;
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return `hier à ${time}`;
  return date.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: date.getFullYear() === today.getFullYear() ? undefined : "numeric" });
}

async function refreshHistory() {
  try {
    state.history = (await (await api("/api/history")).json()).entries;
  } catch (error) {
    console.error(error);
    return;
  }
  renderHistory();
}

function renderHistory() {
  const section = $("history");
  const entries = state.history;
  section.hidden = !entries.length;
  $("history-count").textContent = entries.length > 1 ? `${entries.length} transcriptions` : "";
  $("history-list").replaceChildren(...entries.map((entry) => {
    const facts = [formatDate(entry.created_at), formatDuration(entry.duration), `${entry.word_count.toLocaleString("fr-FR")} mots`];
    if (entry.has_speakers) facts.push(`${entry.speakers} personne${entry.speakers > 1 ? "s" : ""}`);
    if (!entry.has_file) facts.push(entry.source_path ? "texte seul (fichier déplacé)" : "texte seul");
    const kind = el("span", { class: "history-kind", title: entry.kind === "video" ? "Vidéo" : "Fichier audio" });
    const svg = icon("close");
    svg.firstChild.setAttribute("d", KIND_ICONS[entry.kind] || KIND_ICONS.audio);
    kind.append(svg);
    const open = el("button", { class: "btn small", type: "button" }, "Ouvrir");
    const remove = el("button", { class: "icon-btn danger", type: "button", title: "Retirer de la liste",
      "aria-label": `Retirer « ${entry.name} » de la liste` }, icon("trash"));
    remove.addEventListener("click", (event) => {
      event.stopPropagation();
      deleteHistoryEntry(entry);
    });
    const title = entry.source_path ? `${entry.name}\n${entry.source_path}` : entry.name;
    const item = el("li", { class: "history-item", tabindex: "0", role: "button" },
      kind,
      el("div", { class: "history-text" }, el("div", { class: "history-name", title }, entry.name),
        el("div", { class: "history-meta" }, facts.join(" · "))),
      el("div", { class: "history-actions" }, remove, open));
    item.addEventListener("click", () => openHistoryEntry(entry));
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openHistoryEntry(entry);
      }
    });
    return item;
  }));
}

function openHistoryEntry(entry) {
  state.jobId = entry.id;
  state.jobStartedAt = 0;
  pollJob(entry.id); // la transcription est terminée : le résultat s'affiche directement
}

async function deleteHistoryEntry(entry) {
  const ok = await askConfirm(`Retirer « ${entry.name} » des transcriptions récentes ?`,
    "Le texte transcrit sera supprimé de l'ordinateur. Les fichiers déjà exportés ne sont pas touchés.", "Retirer");
  if (!ok) return;
  try {
    await api(`/api/history/${entry.id}`, { method: "DELETE" });
  } catch (error) {
    showError(error.message);
  }
  refreshHistory();
}

// ---------------------------------------------------------------------------
// Noms des personnes (studio, export) : partagés et gardés avec la transcription
// ---------------------------------------------------------------------------

function speakerName(speaker) {
  const custom = (state.names[speaker] || "").trim();
  return custom || `Personne ${speaker + 1}`;
}

// Un nom a changé dans un champ : les autres champs suivent, l'aperçu de
// l'export est refait et le nom est enregistré avec la transcription.
function setSpeakerName(speaker, value, source = null) {
  state.names[speaker] = value;
  for (const input of document.querySelectorAll(`input[data-speaker="${speaker}"]`)) {
    if (input !== source && input.value !== value) input.value = value;
  }
  if (typeof speakerNamesChanged === "function") speakerNamesChanged();
  schedulePreview();
  clearTimeout(state.namesTimer);
  state.namesFor = state.jobId;
  state.namesTimer = setTimeout(saveNames, 600);
}

// Enregistre les noms avec la transcription pour laquelle ils ont été tapés
// (appelé aussi tout de suite en quittant la transcription : rien n'est perdu).
async function saveNames() {
  clearTimeout(state.namesTimer);
  state.namesTimer = null;
  const jobId = state.namesFor;
  state.namesFor = null;
  if (!jobId) return;
  const view = state.view;
  const names = {};
  for (const [speaker, name] of Object.entries(state.names)) {
    if (name.trim()) names[speaker] = name.trim();
  }
  try {
    await api(`/api/jobs/${jobId}/names`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ names }),
    });
    // Deux personnes du même nom : leurs répliques sont fusionnées (transcript.js).
    if (stillShowing(view)) loadTranscript();
  } catch (error) {
    showError(`Les noms des personnes n'ont pas pu être enregistrés : ${error.message}`);
  }
}

function nameInput(speaker, extra = {}) {
  const input = el("input", { type: "text", placeholder: `Personne ${speaker + 1}`, "data-speaker": String(speaker),
    "aria-label": `Nom de la personne ${speaker + 1}`, spellcheck: "false", autocomplete: "off", ...extra });
  input.value = state.names[speaker] || "";
  input.addEventListener("input", () => setSpeakerName(speaker, input.value, input));
  return input;
}

// ---------------------------------------------------------------------------
// Choix du fichier
// ---------------------------------------------------------------------------


// Durée du fichier (et présence d'une image), lues par le navigateur avant
// l'envoi. null si le navigateur ne sait pas lire ce format.
function probeMedia(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const media = document.createElement("video");
    media.preload = "metadata";
    media.muted = true;
    const finish = (value) => {
      clearTimeout(timer);
      media.onloadedmetadata = media.onerror = null;
      media.removeAttribute("src");
      media.load();
      URL.revokeObjectURL(url);
      resolve(value);
    };
    const timer = setTimeout(() => finish(null), 5000);
    media.onloadedmetadata = () => finish({ duration: media.duration, hasVideo: media.videoWidth > 0 });
    media.onerror = () => finish(null);
    media.src = url;
  });
}

// Durée et nature d'un fichier lu là où il est, données par l'application.
async function probePath(path) {
  try {
    const info = await (await api(`/api/file-info?path=${encodeURIComponent(path)}`)).json();
    return info.readable ? { duration: info.duration, hasVideo: info.kind === "video" } : null;
  } catch {
    return null;
  }
}

// `file` : un File (glissé ou choisi dans le navigateur), ou { path, name, size }
// pour un fichier de l'ordinateur que l'application lira directement.
function setFile(file) {
  state.file = file || null;
  state.pendingDrop = null;
  const zone = $("dropzone");
  if (state.file) {
    zone.classList.add("has-file");
    $("dz-title").textContent = state.file.name;
    $("dz-sub").textContent = formatBytes(state.file.size);
    $("dz-button").textContent = "Choisir un autre fichier";
    (state.file.path ? probePath(state.file.path) : probeMedia(state.file)).then((info) => {
      if (state.file !== file || !info || !Number.isFinite(info.duration)) return;
      $("dz-sub").textContent = `${formatBytes(file.size)} · ${formatDuration(info.duration)} · ${info.hasVideo ? "vidéo" : "audio"}`;
    });
  } else {
    zone.classList.remove("has-file");
    $("dz-title").textContent = "Glissez une vidéo ou un fichier audio";
    $("dz-sub").textContent = "La transcription se fait sur votre ordinateur, sans Internet.";
    $("dz-button").textContent = "Choisir un fichier";
  }
  updateStartButton();
}

function updateStartButton() {
  const model = $("model-select").value;
  $("start-btn").disabled = !(state.file && model);
  const hint = !model ? "Téléchargez d'abord un modèle (ci-dessous)." : !state.file ? "Choisissez d'abord un fichier." : "";
  $("start-hint").textContent = hint;
  $("start-hint").hidden = !hint;
}

// Fenêtre de bureau : la fenêtre « Ouvrir » de l'ordinateur donne le chemin
// du fichier, que l'application lit directement (pas de copie).
async function chooseFileNative() {
  const desktop = desktopApi();
  if (!desktop || !desktop.choose_file) return;
  try {
    const chosen = await desktop.choose_file();
    if (chosen && chosen.path) setFile(chosen);
  } catch (error) {
    showError(`Impossible d'ouvrir le fichier : ${error.message}`);
  }
}

// Fichier déposé dans la fenêtre de bureau : l'application (desktop.py)
// donne son chemin juste après l'événement « drop » de la page.
function desktopFileDropped(path) {
  const pending = state.pendingDrop;
  if (!pending) return;
  clearTimeout(pending.timer);
  state.pendingDrop = null;
  if (path) setFile({ path, name: pending.file.name, size: pending.file.size });
  else setFile(pending.file); // chemin inconnu : le fichier est envoyé à l'application
}
window.desktopFileDropped = desktopFileDropped;

function setupDropzone() {
  const zone = $("dropzone");
  $("file-input").addEventListener("change", (e) => setFile(e.target.files[0]));
  zone.addEventListener("click", (e) => {
    if (!desktopApi() || !desktopApi().choose_file) return; // navigateur : fenêtre de choix habituelle
    e.preventDefault();
    chooseFileNative();
  });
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
    const file = e.dataTransfer.files[0];
    if (!file) return;
    if (!desktopKnowsDropPaths()) {
      setFile(file);
      return;
    }
    // On attend le chemin donné par l'application ; sans réponse, le fichier est envoyé.
    if (state.pendingDrop) clearTimeout(state.pendingDrop.timer);
    state.pendingDrop = { file, timer: setTimeout(() => desktopFileDropped(null), 2000) };
    $("dz-title").textContent = file.name;
    $("dz-sub").textContent = "Lecture du fichier…";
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
  window.scrollTo(0, 0);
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
  const elapsed = state.jobStartedAt ? Math.floor((Date.now() - state.jobStartedAt) / 1000) : 0;
  $("progress-elapsed").textContent = elapsed >= 5 ? `Écoulé : ${formatDuration(elapsed)}` : "";
}

// Ce qui fait le calcul (processeur, carte graphique NVIDIA, puce Apple), et
// pourquoi la carte graphique n'est pas utilisée, le cas échéant.
const DEVICE_LABELS = { cpu: "le processeur", cuda: "la carte graphique NVIDIA", mlx: "la puce Apple (MLX)" };

function deviceLabel(device) {
  return DEVICE_LABELS[device] || DEVICE_LABELS.cpu;
}

function renderDevice(device, note) {
  const line = $("progress-device");
  line.textContent = `Calcul par ${deviceLabel(device)}.${note ? ` ${note}` : ""}`;
  line.hidden = false;
}

// Grandes étapes de la transcription : faites, en cours, à venir.
function renderSteps(steps, current) {
  $("progress-steps").replaceChildren(...steps.map((label, i) => {
    const status = i < current ? "done" : i === current ? "current" : "todo";
    const item = el("li", { class: `step ${status}` }, el("span", { class: "step-dot" }, i < current ? icon("check") : null), label);
    if (status === "current") item.setAttribute("aria-current", "step");
    return item;
  }));
}

// Étapes prévues, avant que le serveur ne les confirme.
function expectedSteps() {
  const diarize = $("diarize").checked;
  const separation = state.models.find((m) => m.id === "separation-voix");
  const steps = state.fileSent ? ["Envoi"] : [];
  if (diarize && separation && !separation.installed) steps.push("Téléchargement");
  steps.push("Lecture", "Modèle", "Transcription", "Pauses");
  if (diarize && radioValue("speakers") !== "1") steps.push("Personnes");
  return steps;
}

function startTranscription() {
  if (!state.file) return;
  savePrefs();
  prepareNotifications();
  showSetupNotice("");
  const params = new URLSearchParams({
    name: state.file.name,
    model: $("model-select").value,
    language: $("language-select").value,
    diarize: $("diarize").checked ? "1" : "0",
    speakers: radioValue("speakers"),
  });
  const path = state.file.path || "";
  if (path) params.set("path", path);
  state.fileSent = !path;

  $("progress-file").textContent = state.file.name;
  state.jobStartedAt = Date.now();
  state.jobRunning = true;
  renderSteps(expectedSteps(), 0);
  setProgress(0, path ? "Préparation…" : "Envoi du fichier à l'application…");
  $("cancel-btn").disabled = false;
  $("progress-device").hidden = true;
  showOnly("progress-card");

  const xhr = new XMLHttpRequest();
  state.upload = xhr;
  xhr.open("POST", `/api/jobs?${params}`);
  xhr.setRequestHeader("X-Auto-Transcript", "1");
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable && !path) setProgress(e.loaded / e.total, "Envoi du fichier à l'application…");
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
      state.jobRunning = false;
      showOnly("setup-card");
      showSetupNotice(data.error || (path ? "Le fichier n'a pas pu être lu." : "L'envoi du fichier a échoué."));
      return;
    }
    state.jobId = data.id;
    setProgress(0, "Préparation…");
    pollJob(data.id);
  };
  xhr.onerror = () => {
    state.upload = null;
    state.jobRunning = false;
    showOnly("setup-card");
    showSetupNotice("Impossible de joindre l'application. Est-elle toujours ouverte ?");
  };
  xhr.onabort = () => {
    state.upload = null;
    state.jobRunning = false;
    showOnly("setup-card");
  };
  // Fichier lu là où il est : rien à envoyer, juste la demande.
  xhr.send(path ? null : state.file);
}

// Suit la transcription `jobId`. Une réponse qui arrive alors qu'une autre
// transcription a été demandée entre-temps (deux clics rapides dans
// l'historique) ou après un retour à l'accueil est ignorée.
async function pollJob(jobId) {
  clearTimeout(state.jobTimer);
  let job;
  try {
    job = await (await api(`/api/jobs/${jobId}`)).json();
  } catch (error) {
    if (jobId === state.jobId) state.jobTimer = setTimeout(() => pollJob(jobId), 1500);
    return;
  }
  if (jobId !== state.jobId) return;

  if (job.status === "termine") {
    const wasRunning = state.jobRunning;
    state.jobRunning = false;
    showResult(job);
    if (wasRunning) {
      const result = job.result;
      notifyDone("Transcription terminée", `${job.name} · ${formatDuration(result.duration)}, ${result.word_count.toLocaleString("fr-FR")} mots`);
    }
    return;
  }
  if (job.status === "erreur") {
    state.jobRunning = false;
    showOnly("setup-card");
    showSetupNotice(job.error || "La transcription a échoué.");
    notifyDone("Transcription interrompue", job.error || "La transcription a échoué.");
    return;
  }
  if (job.status === "annule") {
    state.jobRunning = false;
    showOnly("setup-card");
    return;
  }

  const eta = job.eta_seconds ? `Temps restant estimé pour cette étape : ${formatEta(job.eta_seconds)}` : "";
  setProgress(job.progress, job.stage, eta);
  if (job.device) renderDevice(job.device, job.device_note);
  if (job.steps && job.steps.length) {
    const sent = state.fileSent ? ["Envoi"] : [];
    renderSteps([...sent, ...job.steps], sent.length + Math.max(job.step_index, 0));
  }
  state.jobTimer = setTimeout(() => pollJob(jobId), 700);
}

// Quelque chose est en cours (envoi, transcription, création d'une vidéo) ?
// Le navigateur demande alors confirmation avant de fermer ou de recharger la
// page (la fenêtre de bureau pose la question elle-même : desktop.py).
function workInProgress() {
  return Boolean(state.upload) || state.jobRunning || (typeof studio !== "undefined" && studio.rendering);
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

function showResult(job) {
  state.view += 1; // nouvelle transcription affichée
  const result = job.result;
  state.result = result;
  state.names = {};
  for (const [speaker, name] of Object.entries(result.names || {})) state.names[Number(speaker)] = name;


  $("result-file").textContent = job.name;
  $("result-file").title = job.name;
  const facts = [
    formatDuration(result.duration),
    result.language_name,
    `${result.word_count.toLocaleString("fr-FR")} mots`,
  ];
  if (result.has_speakers) {
    const n = result.speakers.length;
    facts.push(`${n} personne${n > 1 ? "s" : ""}`);
  }
  $("result-meta").textContent = facts.join(" · ");
  const details = [`Modèle : ${result.model_name}`];
  if (job.elapsed) details.push(`Calculé en ${formatDuration(job.elapsed)} par ${deviceLabel(job.device)}`);
  $("result-meta").title = details.join("\n");
  const warnings = result.warnings.map((w) => el("p", { class: "notice" }, w));
  if (!result.has_file) {
    warnings.push(el("p", { class: "notice" }, result.video
      ? "Transcription rouverte : la vidéo n'est plus disponible. Le texte, les sous-titres et les exports restent utilisables ; pour créer la vidéo sous-titrée, relancez la transcription du fichier."
      : "Transcription rouverte : le fichier audio n'est plus disponible. Le texte et les exports restent utilisables."));
  }
  $("result-warnings").replaceChildren(...warnings);

  const names = $("names");
  names.replaceChildren();
  $("names-section").hidden = !result.has_speakers;
  if (result.has_speakers) {
    for (const speaker of result.speakers) {
      const dot = el("span", { class: "dot" });
      dot.style.background = SPEAKER_COLORS[speaker % SPEAKER_COLORS.length];
      names.append(el("label", {}, dot, nameInput(speaker)));
    }
  }
  $("opt-speakers-wrap").hidden = !result.has_speakers;


  // Vidéo : l'export du texte est secondaire, dans une fenêtre (bouton
  // « Exporter le texte ») ; fichier audio : réglages à droite, aperçu à gauche.
  const isVideo = Boolean(result.video);
  $("result-card").classList.toggle("is-video", isVideo);
  $("result-card").classList.toggle("is-audio", !isVideo);
  // Les mots à vérifier : au-dessus des sous-titres, ou au-dessus de l'export.
  if (isVideo) {
    $("export-dialog-body").append($("export-options"), $("export-preview"));
    $("tab-texts").insertBefore($("review-card"), $("cue-list"));
  } else {
    $("audio-options-slot").append($("review-card"), $("export-options"), $("preview-fold"));
    $("preview-fold").append($("export-preview"));
  }

  showOnly("result-card");
  updateExportOptions();
  setupStudio(job); // lecteur, sous-titres incrustés (fichiers vidéo) : studio.js
  setupTranscript(); // texte cliquable (fichiers audio) : transcript.js
  setupReview(); // mots à vérifier : review.js
  refreshModels(); // le modèle de séparation des voix a pu être téléchargé entre-temps
  refreshHistory(); // la transcription vient d'y être ajoutée
}


function updateExportOptions() {
  const format = currentFormat();
  const subtitles = format === "srt";
  $("srt-options").hidden = !subtitles;
  $("text-options").hidden = subtitles;
  $("opt-speakers-wrap").hidden = !(state.result && state.result.has_speakers) || format === "dialogue";
  $("dialogue-notice").hidden = !(format === "dialogue" && state.result && !state.result.has_speakers);
  $("wps-value").textContent = $("opt-wps").value;
  $("chars-value").textContent = $("opt-chars").value;
  $("chars-field").hidden = !$("opt-chars-on").checked;
  $("download-btn").textContent = {
    texte: "Enregistrer le fichier texte",
    word: "Enregistrer le document Word",
    dialogue: "Enregistrer le dialogue",
    srt: "Enregistrer les sous-titres (.srt)",
  }[format];
  paintRanges();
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
    ...extra,
  };
}

function schedulePreview() {
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(updatePreview, 150);
}

async function updatePreview() {
  if (!state.jobId || !state.result) return;
  const view = state.view;
  try {
    const response = await api(`/api/jobs/${state.jobId}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(exportOptions({ preview: true })),
    });
    const data = await response.json();
    if (!stillShowing(view)) return;
    $("preview").textContent = data.text + (data.truncated ? "\n…" : "");
    state.exportFilename = data.filename;
    const longest = $("preview-longest");
    longest.hidden = !data.longest;
    if (data.longest) {
      longest.textContent = `Sous-titre le plus long : ${data.longest.length} caractères (« ${data.longest} »). `
        + "S'il rentre à l'écran, tous les autres rentrent aussi.";
    }
  } catch (error) {
    if (stillShowing(view)) $("preview").textContent = error.message;
  }
}

async function download() {
  const button = $("download-btn");
  button.disabled = true;
  try {
    await saveFile({
      name: state.exportFilename || "transcription.txt",
      url: `/api/jobs/${state.jobId}/export`,
      body: exportOptions(),
    });
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
}

// Copie un texte dans le presse-papiers (avec une méthode de secours pour les
// fenêtres qui refusent l'accès direct au presse-papiers).
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return;
  } catch {
    /* méthode de secours ci-dessous */
  }
  const area = el("textarea", { "aria-hidden": "true" });
  area.value = text;
  area.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0";
  document.body.append(area);
  area.select();
  const copied = document.execCommand("copy");
  area.remove();
  if (!copied) throw new Error("le presse-papiers n'est pas accessible.");
}

// Copie le texte de l'aperçu (le fichier complet est demandé au serveur).
async function copyPreview() {
  const button = $("copy-btn");
  button.disabled = true;
  try {
    const response = await api(`/api/jobs/${state.jobId}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(exportOptions({ format: currentFormat() === "word" ? "texte" : currentFormat() })),
    });
    await copyText(await response.text());
    showToast("Texte copié dans le presse-papiers.");
  } catch (error) {
    showError(`Impossible de copier : ${error.message}`);
  } finally {
    button.disabled = false;
  }
}

async function newTranscription() {
  // Une vidéo en cours de création continue sans la page : on prévient où la retrouver.
  if (studio.rendering && !(await askConfirm("Revenir à l'accueil pendant la création de la vidéo ?",
    "La vidéo continue d'être créée. Pour l'enregistrer, rouvrez ensuite cette transcription "
      + "depuis « Transcriptions récentes ».", "Revenir à l'accueil"))) return;
  if ($("export-dialog").open) $("export-dialog").close();
  if (state.namesTimer) saveNames(); // noms tout juste tapés : enregistrés avant de partir
  state.view += 1; // les réponses encore en route pour cette transcription seront ignorées
  clearTimeout(state.jobTimer);
  clearTimeout(state.previewTimer);
  resetStudio();
  resetTranscript();
  resetReview();
  state.jobId = null;
  state.result = null;
  state.jobStartedAt = 0;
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

  $("diarize").addEventListener("change", () => {
    $("speakers-row").hidden = !$("diarize").checked;
    savePrefs();
  });
  $("notify").addEventListener("change", savePrefs);
  window.addEventListener("beforeunload", (event) => {
    if (!workInProgress()) return;
    event.preventDefault();
    event.returnValue = ""; // le navigateur affiche sa propre question
  });
  for (const input of [$("model-select"), $("language-select"), ...document.querySelectorAll('input[name="speakers"]')]) {
    input.addEventListener("change", () => {
      updateStartButton();
      savePrefs();
    });
  }
  $("start-btn").addEventListener("click", startTranscription);
  $("cancel-btn").addEventListener("click", cancelTranscription);
  $("new-btn").addEventListener("click", newTranscription);
  $("download-btn").addEventListener("click", download);
  $("copy-btn").addEventListener("click", copyPreview);
  $("theme-btn").addEventListener("click", cycleTheme);
  lightScheme.addEventListener("change", () => applyTheme(themeChoice()));
  applyTheme(themeChoice());

  $("text-export-btn").addEventListener("click", () => {
    $("export-dialog").showModal();
    schedulePreview();
  });
  $("export-close").addEventListener("click", () => $("export-dialog").close());
  $("export-dialog").addEventListener("click", (event) => {
    if (event.target === $("export-dialog")) $("export-dialog").close(); // clic à côté de la fenêtre
  });
  for (const radio of document.querySelectorAll('input[name="format"]')) {
    radio.addEventListener("change", updateExportOptions);
  }
  for (const id of ["opt-speakers", "opt-timestamps", "opt-upper", "opt-punct", "opt-sentences", "opt-pause"]) {
    $(id).addEventListener("change", updateExportOptions);
  }
  $("opt-wps").addEventListener("input", updateExportOptions);
  $("opt-chars").addEventListener("input", updateExportOptions);
  $("opt-chars-on").addEventListener("change", updateExportOptions);
  initStudio();

  await refreshModels();
  refreshHistory();
}


init();
