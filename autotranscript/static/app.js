"use strict";

// En-tête exigé par le serveur pour toute action (protection contre les autres sites),
// et langue de la page (pour « Personne 1 » ou « Speaker 1 » dans les fichiers exportés).
const API_HEADERS = { "X-Auto-Transcript": "1", "X-Auto-Transcript-Lang": LANG };
const SPEAKER_COLORS = ["#1F5FAD", "#B5470F", "#2E7D32", "#8E24AA", "#C62828", "#00838F", "#6D4C41", "#5D6D7E"];

// Accueil : chaque module a son espace (son nom, ce qu'il fait, sa zone de dépôt) ;
// le module choisi décide de ce que devient le fichier déposé.
const HOME_MODULES = {
  subtitles: {
    name: "Sous-titres",
    desc: "Des sous-titres animés, incrustés dans la vidéo.",
    title: "Glissez une vidéo",
    sub: "Elle est transcrite, puis vous préparez ses sous-titres. Un fichier, ou plusieurs à la suite.",
  },
  transcript: {
    name: "Transcription",
    desc: "Le texte de ce qui est dit, à relire et à exporter.",
    title: "Glissez une vidéo ou un fichier audio",
    sub: "Le texte de ce qui est dit, à relire et à exporter. Un fichier, ou plusieurs à la suite.",
  },
  thumbnail: {
    name: "Miniature",
    desc: "L'image de couverture, sans attendre de transcription.",
    title: "Glissez une vidéo",
    sub: "Elle s'ouvre tout de suite dans le module Miniature, sans transcription.",
  },
};

const state = {
  homeModule: "subtitles", // module choisi sur l'accueil (Sous-titres au démarrage : dépôt direct)
  openModule: "", // module à ouvrir quand le projet demandé s'affiche
  models: [],
  modelsLoaded: false, // liste des modèles reçue de l'application (au démarrage, elle peut tarder)
  modelSelectKey: null, // modèles proposés dans la liste déroulante (pour ne pas la reconstruire pour rien)
  // Fichiers choisis : des File (envoyés à l'application) ou des { path, name, size } (lus là où ils sont).
  files: [],
  pendingDrop: null, // fichiers déposés dans la fenêtre de bureau : on attend leurs chemins (voir desktopFileDropped)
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
  history: [], // projets récents : transcriptions gardées sur l'ordinateur
  exportFilename: "",

  upload: null, // envoi du fichier en cours (XMLHttpRequest)
  // File d'attente (plusieurs fichiers à la suite) : transcriptions données par
  // le serveur, et fichiers qui attendent d'être envoyés à l'application.
  queue: [],
  queueBusy: false,
  queueSending: [],
  queueChain: Promise.resolve(), // les fichiers sont envoyés un par un, dans l'ordre
  queueTimer: null,
  queueSeen: new Set(), // transcriptions de la file déjà finies avant la série en cours (notification de fin)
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
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  alert: "M12 4l9 16H3zM12 10v4M12 17v.5",
  wave: "M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2",
  smile: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 14.5a4.5 4.5 0 0 0 7 0M9 9.5v.5M15 9.5v.5",
  zoom: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5M11 8v6M8 11h6",
  cutout: "M3 5h18v14H3zM3 3l18 18",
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
  button.title = tr("Thème : {label}. Cliquez pour changer.", { label: tr(THEME_LABELS[choice]) });
  button.setAttribute("aria-label", tr("Thème : {label}", { label: tr(THEME_LABELS[choice]) }));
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
  showToast(tr("Thème {label}.", { label: tr(THEME_LABELS[next]) }));
}

// ---------------------------------------------------------------------------
// Langue de l'interface : français ou anglais (i18n.js). La page est
// rechargée dans l'autre langue ; les transcriptions en cours continuent.
// ---------------------------------------------------------------------------

function renderLangButton() {
  const button = $("lang-btn");
  $("lang-code").textContent = LANG.toUpperCase();
  button.title = tr("Langue de l'interface : français. Cliquez pour passer en anglais.");
  button.setAttribute("aria-label", button.title);
}

function switchLanguage() {
  setLang(LANG === "fr" ? "en" : "fr");
  window.location.reload();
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
    translate: $("translate").checked,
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
  if (p.translate !== undefined) $("translate").checked = p.translate;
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
    const error = new Error(message ? tr(message) : tr("Erreur {status}", { status: response.status }));
    error.status = response.status; // l'application a répondu (sinon : pas de status)
    throw error;
  }
  return response;
}

// Séparateur des décimales : « 7,5 » en français, « 7.5 » en anglais.
const DECIMAL = LANG === "en" ? "." : ",";

function formatSize(mb) {
  return mb >= 1000
    ? tr("{size} Go", { size: (mb / 1000).toFixed(1).replace(".", DECIMAL) })
    : tr("{size} Mo", { size: mb });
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
  if (seconds < 60) return tr("moins d'une minute");
  return tr("environ {duration}", { duration: formatDuration(Math.ceil(seconds / 60) * 60).replace(" 00 s", "") });
}

// Nombre avec une décimale au plus (7,5 ; 7 ; 12 en français, 7.5 en anglais).
function formatNumber(value) {
  return String(Math.round(value * 10) / 10).replace(".", DECIMAL);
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
    if (path) showToast(tr("Enregistré : {path}", { path }), tr("Afficher dans le dossier"), () => desktop.reveal(path));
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
  toast.append(el("button", { class: "icon-btn", type: "button", "aria-label": tr("Fermer"), onclick: () => { toast.hidden = true; } }, icon("close")));
  toast.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => { toast.hidden = true; }, kind === "error" ? 15000 : 12000);
}

function showError(message) {
  showToast(message, "", null, "error");
}

// Question avec deux boutons, dans une fenêtre de l'application (plutôt que
// la boîte « confirm » du navigateur). Renvoie true si l'utilisateur confirme.
function askConfirm(title, text = "", okLabel = tr("Confirmer")) {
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
  clearTimeout(state.modelsTimer);
  try {
    state.models = await (await api("/api/models")).json();
  } catch (error) {
    console.error(error);
    // Pas de réponse (application encore en train de démarrer ?) : on redemande.
    if (!state.modelsLoaded) state.modelsTimer = setTimeout(refreshModels, 1500);
    return;
  }
  state.modelsLoaded = true;
  renderModels();
  renderModelSelect();
  if (state.models.some((m) => m.status === "en_cours")) {
    state.modelsTimer = setTimeout(refreshModels, 800);
  }
}

function modelItem(model) {
  const name = el("div", { class: "model-name" }, tr(model.name));
  if (model.recommended) name.append(el("span", { class: "badge" }, tr("Recommandé")));

  const actions = el("div", { class: "model-actions" });
  const item = el("li", { class: "model", "data-model": model.id, "data-state": model.status }, name);

  if (model.status === "a_supprimer") { // fichiers en cours d'utilisation : supprimés au prochain démarrage
    actions.append(el("span", { class: "model-state" }, tr("Supprimée au prochain démarrage")));
  } else if (model.installed) {
    actions.append(
      el("span", { class: "model-state" }, icon("check"), tr("Installé")),
      el("button", { class: "icon-btn danger", type: "button", title: tr("Supprimer ce modèle"),
        "aria-label": tr("Supprimer le modèle {name}", { name: tr(model.name) }), onclick: () => deleteModel(model) }, icon("trash")),
    );
  } else if (model.status === "en_cours") {
    actions.append(
      el("span", { class: "mono faint model-percent" }, tr("{percent} %", { percent: Math.floor(model.progress * 100) })),
      el("button", { class: "icon-btn", type: "button", title: tr("Annuler le téléchargement"),
        "aria-label": tr("Annuler le téléchargement"), onclick: () => cancelDownload(model) }, icon("close")),
    );
  } else {
    actions.append(
      el("button", { class: "btn small" + (model.recommended ? " primary" : ""), type: "button", onclick: () => downloadModel(model) },
        model.status === "erreur" ? tr("Réessayer") : tr("Télécharger")),
    );
  }
  item.append(actions, el("div", { class: "model-desc" }, `${formatSize(model.size_mb)} · ${tr(model.description)}`));
  if (model.status === "en_cours") {
    const meter = el("div", { class: "meter" }, el("div"));
    meter.firstChild.style.width = `${model.progress * 100}%`;
    item.append(meter);
  }
  if (model.error) item.append(el("div", { class: "model-error" }, tr(model.error)));
  return item;
}

// La liste est mise à jour sur place pendant un téléchargement (seule la
// progression change), sans être reconstruite à chaque fois.
function fillModelList(list, models) {
  const existing = new Map([...list.children].map((item) => [item.dataset.model, item]));
  const items = models.map((model) => {
    const item = existing.get(model.id);
    if (item && item.dataset.state === model.status && model.status === "en_cours") {
      item.querySelector(".model-percent").textContent = tr("{percent} %", { percent: Math.floor(model.progress * 100) });
      item.querySelector(".meter > div").style.width = `${model.progress * 100}%`;
      return item;
    }
    return modelItem(model);
  });
  list.replaceChildren(...items);
}

// Fenêtre « Modèles et application » : les modèles Whisper, et l'accélération
// NVIDIA si elle sert sur cet ordinateur. La séparation des voix n'y est pas :
// elle se télécharge d'elle-même quand on veut distinguer les personnes.
function renderModels() {
  const whisper = state.models.filter((m) => m.kind === "whisper");
  const speed = state.models.filter((m) => m.kind === "cuda" && m.available !== false);
  fillModelList($("model-list"), whisper);
  fillModelList($("speed-list"), speed);
  $("speed-section").hidden = !speed.length;

  const installed = whisper.filter((m) => m.installed).length;
  $("models-summary").textContent = installed
    ? trn(installed, "{n} modèle installé", "{n} modèles installés")
    : tr("Aucun modèle installé");

  // Aucun modèle installé (premier lancement) : l'accueil propose le modèle
  // recommandé, ou montre celui qui est en cours de téléchargement.
  const pending = whisper.filter((m) => m.status === "en_cours" || m.status === "erreur");
  const first = installed ? [] : pending.length ? pending : whisper.filter((m) => m.recommended);
  fillModelList($("first-model"), first);
  $("first-model").hidden = !first.length;

  // Carte NVIDIA présente mais accélération pas installée : l'accueil la propose
  // (une fois un modèle installé), tant qu'on n'a pas cliqué sur « Ne plus proposer ».
  const gpu = installed && !gpuTipDismissed() ? speed.filter((m) => !m.installed) : [];
  fillModelList($("gpu-tip-list"), gpu);
  $("gpu-tip").hidden = !gpu.length;
}

const GPU_TIP_DISMISSED_KEY = "auto-transcript-gpu-tip-dismissed";

function gpuTipDismissed() {
  try {
    return localStorage.getItem(GPU_TIP_DISMISSED_KEY) === "1";
  } catch {
    return false; // stockage indisponible : la suggestion reste
  }
}

function dismissGpuTip() {
  try {
    localStorage.setItem(GPU_TIP_DISMISSED_KEY, "1");
  } catch {
    /* stockage indisponible : la suggestion reviendra au prochain démarrage */
  }
  $("gpu-tip").hidden = true;
}

function renderModelSelect() {
  const select = $("model-select");
  const installed = state.models.filter((m) => m.installed && m.kind === "whisper");
  const key = installed.map((m) => m.id).join(",");
  if (key !== state.modelSelectKey) { // la liste n'est reconstruite que si elle change
    state.modelSelectKey = key;
    const previous = select.value || loadPrefs().model;
    select.replaceChildren();
    if (!installed.length) { // à la place : le modèle recommandé, à télécharger (renderModels)
      select.append(el("option", { value: "" }, tr("Aucun modèle installé")));
      select.disabled = true;
    } else {
      select.disabled = false;
      for (const model of installed) select.append(el("option", { value: model.id }, tr(model.name)));
      if (installed.some((m) => m.id === previous)) select.value = previous;
    }
    $("model-select-wrap").hidden = !installed.length;
  }
  updateStartButton();
  if (state.result) renderTranscribeCard(); // vidéo pas encore transcrite : un modèle vient d'arriver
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
  const ok = await askConfirm(tr("Supprimer le modèle « {name} » ?", { name: tr(model.name) }),
    tr("Il faudra le télécharger à nouveau pour l'utiliser."), tr("Supprimer"));
  if (!ok) return;
  try {
    const data = await (await api(`/api/models/${model.id}`, { method: "DELETE" })).json();
    if (data.note) showToast(tr(data.note));
  } catch (error) {
    showError(error.message);
  }
  refreshModels();
}

// ---------------------------------------------------------------------------
// Projets récents (historique des transcriptions)
// ---------------------------------------------------------------------------

const KIND_ICONS = {
  video: "M3 6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM16 10l5-3v10l-5-3",
  audio: "M9 18V6l10-2v12M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0M19 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
};

// Icône d'un fichier vidéo ou audio.
function kindIcon(kind) {
  const svg = icon("close");
  svg.firstChild.setAttribute("d", KIND_ICONS[kind] || KIND_ICONS.audio);
  return svg;
}

function formatDate(seconds) {
  const date = new Date(seconds * 1000);
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
  if (sameDay) return tr("aujourd'hui à {time}", { time });
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return tr("hier à {time}", { time });
  return date.toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: date.getFullYear() === today.getFullYear() ? undefined : "numeric" });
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

// Les projets du module choisi sur l'accueil : les vidéos seulement pour Sous-titres et
// Miniature (un fichier audio n'a que sa transcription).
function renderHistory() {
  const section = $("history");
  const entries = state.homeModule === "transcript" ? state.history : state.history.filter((entry) => entry.kind === "video");
  section.hidden = !entries.length;
  $("history-count").textContent = entries.length > 1 ? trn(entries.length, "{n} projet", "{n} projets") : "";
  $("history-list").replaceChildren(...entries.map((entry) => {
    const facts = [formatDate(entry.created_at), formatDuration(entry.duration),
      entry.transcribed === false ? tr("pas encore transcrite") : trn(entry.word_count, "{n} mot", "{n} mots")];
    if (entry.translated_from) facts.push(tr("traduit en anglais"));
    if (entry.has_speakers) facts.push(trn(entry.speakers, "{n} personne", "{n} personnes"));
    if (!entry.has_file && entry.transcribed === false) facts.push(tr("vidéo plus disponible"));
    else if (!entry.has_file) facts.push(entry.source_path ? tr("texte seul (fichier déplacé)") : tr("texte seul"));
    const kind = el("span", { class: "history-kind", title: entry.kind === "video" ? tr("Vidéo") : tr("Fichier audio") });
    kind.append(kindIcon(entry.kind));
    const open = el("button", { class: "btn small", type: "button" }, tr("Ouvrir"));
    const remove = el("button", { class: "icon-btn danger", type: "button", title: tr("Retirer de la liste"),
      "aria-label": tr("Retirer « {name} » de la liste", { name: entry.name }) }, icon("trash"));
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
    item.addEventListener("click", () => openHistoryEntry(entry, state.homeModule));
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openHistoryEntry(entry, state.homeModule);
      }
    });
    return item;
  }));
}

// `module` : le module du studio à ouvrir (celui de l'accueil) ; sinon, celui qui
// convient au projet (voir showResult).
function openHistoryEntry(entry, module = "") {
  if (module) state.openModule = module;
  state.jobId = entry.id;
  state.jobStartedAt = 0;
  pollJob(entry.id); // la transcription est terminée : le résultat s'affiche directement
}

async function deleteHistoryEntry(entry) {
  const ok = await askConfirm(tr("Retirer « {name} » des projets récents ?", { name: entry.name }),
    tr("Le texte transcrit sera supprimé de l'ordinateur. Les fichiers déjà exportés ne sont pas touchés."), tr("Retirer"));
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
  return custom || tr("Personne {n}", { n: speaker + 1 });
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
    showError(tr("Les noms des personnes n'ont pas pu être enregistrés : {message}", { message: error.message }));
  }
}

function nameInput(speaker, extra = {}) {
  const input = el("input", { type: "text", placeholder: tr("Personne {n}", { n: speaker + 1 }), "data-speaker": String(speaker),
    "aria-label": tr("Nom de la personne {n}", { n: speaker + 1 }), spellcheck: "false", autocomplete: "off", ...extra });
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

function markHomeModule(name) {
  for (const button of document.querySelectorAll("[data-home-module]")) {
    button.setAttribute("aria-pressed", String(button.dataset.homeModule === name));
  }
}

// Accueil : choix du module (Sous-titres, Transcription ou Miniature).
function selectHomeModule(name) {
  state.homeModule = name;
  $("setup-card").dataset.module = name;
  markHomeModule(name);
  const texts = HOME_MODULES[name];
  $("home-title").textContent = tr(texts.name);
  $("home-desc").textContent = tr(texts.desc);
  const button = document.querySelector(`[data-home-module="${name}"] svg`);
  if (button) $("home-icon").replaceChildren(button.cloneNode(true));
  $("setup-side-title").textContent = name === "thumbnail" ? tr("Miniature") : tr("Réglages de la transcription");
  renderHistory();
  $("file-input").multiple = name !== "thumbnail";
  $("file-input").accept = name === "thumbnail" ? "video/*,.mkv,.mov,.m4v,.webm,.avi,.mts"
    : "audio/*,video/*,.mkv,.m4a,.opus,.flac,.wma,.aac";
  if (name === "thumbnail" || !state.files.length) setFiles([]);
  showSetupNotice("");
}

// `files` : des File (glissés ou choisis dans le navigateur), ou des
// { path, name, size } pour des fichiers de l'ordinateur que l'application
// lira directement. Plusieurs fichiers sont transcrits l'un après l'autre.
function setFiles(files) {
  const chosen = [...(files || [])].filter(Boolean);
  if (state.homeModule === "thumbnail" && chosen.length) {
    openVideoProject(chosen[0]); // pas de réglages : la vidéo s'ouvre tout de suite
    return;
  }
  state.files = chosen;
  state.pendingDrop = null;
  const zone = $("dropzone");
  zone.classList.toggle("has-file", chosen.length > 0);
  if (chosen.length === 1) {
    const file = chosen[0];
    $("dz-title").textContent = file.name;
    $("dz-sub").textContent = formatBytes(file.size);
    $("dz-button").textContent = tr("Choisir d'autres fichiers");
    (file.path ? probePath(file.path) : probeMedia(file)).then((info) => {
      if (state.files[0] !== file || !info || !Number.isFinite(info.duration)) return;
      $("dz-sub").textContent = `${formatBytes(file.size)} · ${formatDuration(info.duration)} · ${info.hasVideo ? tr("vidéo") : tr("audio")}`;
    });
  } else if (chosen.length > 1) {
    const size = chosen.reduce((total, file) => total + (file.size || 0), 0);
    $("dz-title").textContent = trn(chosen.length, "{n} fichier", "{n} fichiers");
    const names = chosen.slice(0, 3).map((file) => file.name).join(", ");
    const more = chosen.length > 3 ? ` ${trn(chosen.length - 3, "et {n} autre", "et {n} autres")}` : "";
    $("dz-sub").textContent = `${names}${more} · ${formatBytes(size)}`;
    $("dz-button").textContent = tr("Choisir d'autres fichiers");
  } else {
    const texts = HOME_MODULES[state.homeModule];
    $("dz-title").textContent = tr(texts.title);
    $("dz-sub").textContent = tr(texts.sub);
    $("dz-button").textContent = state.homeModule === "thumbnail" ? tr("Choisir une vidéo") : tr("Choisir des fichiers");
    $("dz-formats").textContent = state.homeModule === "thumbnail" ? "MP4 · MOV · MKV · WEBM · AVI"
      : "MP4 · MOV · MKV · MP3 · WAV · M4A · FLAC";
  }
  updateStartButton();
}

// Module Miniature : la vidéo est ouverte sans être transcrite.
async function openVideoProject(file) {
  showSetupNotice("");
  $("dropzone").classList.add("has-file");
  $("dz-title").textContent = file.name;
  $("dz-sub").textContent = tr("Ouverture de la vidéo…");
  const params = new URLSearchParams({ name: file.name });
  if (file.path) params.set("path", file.path);
  let data;
  try {
    data = await (await api(`/api/projects?${params}`, { method: "POST", body: file.path ? null : file })).json();
  } catch (error) {
    setFiles([]);
    showSetupNotice(error.message);
    return;
  }
  state.openModule = "thumbnail";
  openHistoryEntry({ id: data.id });
}

function updateStartButton() {
  const model = $("model-select").value;
  const count = state.files.length;
  const info = state.models.find((m) => m.id === model);
  // Whisper Large V3 Turbo ne sait pas traduire (il recopie la langue parlée).
  const cannotTranslate = $("translate").checked && info && info.translates === false;
  $("start-btn").disabled = !(count && model) || cannotTranslate;
  const toQueue = count > 1 || (count === 1 && queueBusy());
  $("start-btn").textContent = count > 1
    ? tr("Lancer les {n} transcriptions", { n: count })
    : toQueue ? tr("Ajouter à la file d'attente") : tr("Lancer la transcription");
  let hint = "";
  if (!state.modelsLoaded) hint = tr("Chargement des modèles…");
  else if (!model) hint = tr("Téléchargez d'abord un modèle (ci-dessus).");
  else if (cannotTranslate) {
    hint = tr("Le modèle {name} ne sait pas traduire : choisissez un autre modèle (Whisper Large V3 ou Medium de préférence).",
      { name: tr(info.name) });
  } else if (!count) hint = tr("Choisissez d'abord un fichier.");
  else if (toQueue) hint = tr("Les fichiers sont transcrits l'un après l'autre, avec ces réglages. Suivez-les dans la file d'attente.");
  $("start-hint").textContent = hint;
  $("start-hint").hidden = !hint;
}

// Fenêtre de bureau : la fenêtre « Ouvrir » de l'ordinateur donne le chemin
// des fichiers, que l'application lit directement (pas de copie).
async function chooseFilesNative() {
  const desktop = desktopApi();
  try {
    if (desktop.choose_files && state.homeModule !== "thumbnail") {
      const chosen = await desktop.choose_files();
      if (chosen && chosen.length) setFiles(chosen);
    } else {
      const chosen = await desktop.choose_file();
      if (chosen && chosen.path) setFiles([chosen]);
    }
  } catch (error) {
    showError(tr("Impossible d'ouvrir le fichier : {message}", { message: error.message }));
  }
}

// Fichiers déposés dans la fenêtre de bureau : l'application (desktop.py)
// donne leurs chemins juste après l'événement « drop » de la page.
function desktopFileDropped(paths) {
  const pending = state.pendingDrop;
  if (!pending) return;
  clearTimeout(pending.timer);
  state.pendingDrop = null;
  if (typeof paths === "string") paths = [paths];
  if (Array.isArray(paths) && paths.length === pending.files.length) {
    setFiles(pending.files.map((file, i) => ({ path: paths[i], name: file.name, size: file.size })));
  } else {
    setFiles(pending.files); // chemins inconnus : les fichiers sont envoyés à l'application
  }
}
window.desktopFileDropped = desktopFileDropped;

function setupDropzone() {
  const zone = $("dropzone");
  $("file-input").addEventListener("change", (e) => setFiles(e.target.files));
  zone.addEventListener("click", (e) => {
    const desktop = desktopApi();
    if (!desktop || !(desktop.choose_files || desktop.choose_file)) return; // navigateur : fenêtre de choix habituelle
    e.preventDefault();
    chooseFilesNative();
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
    const files = [...e.dataTransfer.files];
    if (!files.length) return;
    if (!desktopKnowsDropPaths()) {
      setFiles(files);
      return;
    }
    // On attend les chemins donnés par l'application ; sans réponse, les fichiers sont envoyés.
    if (state.pendingDrop) clearTimeout(state.pendingDrop.timer);
    state.pendingDrop = { files, timer: setTimeout(() => desktopFileDropped(null), 2000) };
    $("dz-title").textContent = files.length > 1 ? trn(files.length, "{n} fichier", "{n} fichiers") : files[0].name;
    $("dz-sub").textContent = tr("Lecture du fichier…");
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
  // L'accueil garde la colonne des modules à gauche.
  const home = cardId === "setup-card";
  $("home-shell").hidden = !home;
  if (home) markHomeModule(state.homeModule);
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
  $("progress-percent").textContent = tr("{percent} %", { percent });
  $("progress-stage").textContent = stage;
  $("progress-eta").textContent = eta;
  const elapsed = state.jobStartedAt ? Math.floor((Date.now() - state.jobStartedAt) / 1000) : 0;
  $("progress-elapsed").textContent = elapsed >= 5 ? tr("Écoulé : {duration}", { duration: formatDuration(elapsed) }) : "";
}

// Ce qui fait le calcul (processeur, carte graphique NVIDIA, puce Apple), et
// pourquoi la carte graphique n'est pas utilisée, le cas échéant.
const DEVICE_LABELS = { cpu: "le processeur", cuda: "la carte graphique NVIDIA", mlx: "la puce Apple (MLX)" };

function deviceLabel(device) {
  return tr(DEVICE_LABELS[device] || DEVICE_LABELS.cpu);
}

function renderDevice(device, note) {
  const line = $("progress-device");
  line.textContent = tr("Calcul par {device}.", { device: deviceLabel(device) }) + (note ? ` ${tr(note)}` : "");
  line.hidden = false;
}

// Grandes étapes de la transcription : faites, en cours, à venir.
function renderSteps(steps, current) {
  $("progress-steps").replaceChildren(...steps.map((label, i) => {
    const status = i < current ? "done" : i === current ? "current" : "todo";
    const item = el("li", { class: `step ${status}` }, el("span", { class: "step-dot" }, i < current ? icon("check") : null),
      trc("étape", label));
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
  steps.push("Lecture", "Modèle", $("translate").checked ? "Traduction" : "Transcription", "Pauses");
  if (diarize && radioValue("speakers") !== "1") steps.push("Personnes");
  return steps;
}

// Réglages d'une transcription, envoyés au serveur avec le fichier.
function jobParams(file, queued) {
  const params = new URLSearchParams({
    name: file.name,
    model: $("model-select").value,
    language: $("language-select").value,
    translate: $("translate").checked ? "1" : "0",
    diarize: $("diarize").checked ? "1" : "0",
    speakers: radioValue("speakers"),
  });
  if (file.path) params.set("path", file.path);
  if (queued) params.set("queue", "1");
  return params;
}

function startTranscription() {
  const files = state.files;
  if (!files.length) return;
  savePrefs();
  prepareNotifications();
  showSetupNotice("");
  // Plusieurs fichiers, ou une file d'attente déjà en route : tout passe par la file.
  if (files.length > 1 || queueBusy()) {
    addToQueue(files);
    return;
  }
  const file = files[0];
  const params = jobParams(file, false);
  const path = file.path || "";
  state.fileSent = !path;
  state.openModule = state.homeModule; // le studio s'ouvre sur le module choisi sur l'accueil

  $("progress-file").textContent = file.name;
  state.jobStartedAt = Date.now();
  state.jobRunning = true;
  renderSteps(expectedSteps(), 0);
  setProgress(0, path ? tr("Préparation…") : tr("Envoi du fichier à l'application…"));
  $("cancel-btn").disabled = false;
  $("progress-device").hidden = true;
  showOnly("progress-card");

  const xhr = new XMLHttpRequest();
  state.upload = xhr;
  xhr.open("POST", `/api/jobs?${params}`);
  for (const [name, value] of Object.entries(API_HEADERS)) xhr.setRequestHeader(name, value);
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable && !path) setProgress(e.loaded / e.total, tr("Envoi du fichier à l'application…"));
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
      showSetupNotice(data.error ? tr(data.error) : (path ? tr("Le fichier n'a pas pu être lu.") : tr("L'envoi du fichier a échoué.")));
      return;
    }
    state.jobId = data.id;
    setProgress(0, tr("Préparation…"));
    pollJob(data.id);
  };
  xhr.onerror = () => {
    state.upload = null;
    state.jobRunning = false;
    showOnly("setup-card");
    showSetupNotice(tr("Impossible de joindre l'application. Est-elle toujours ouverte ?"));
  };
  xhr.onabort = () => {
    state.upload = null;
    state.jobRunning = false;
    showOnly("setup-card");
  };
  // Fichier lu là où il est : rien à envoyer, juste la demande.
  xhr.send(path ? null : file);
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
    if (jobId !== state.jobId) return;
    if (!error.status) { // l'application n'a pas répondu : on réessaie un peu plus tard
      state.jobTimer = setTimeout(() => pollJob(jobId), 1500);
      return;
    }
    // L'application a répondu par une erreur (projet introuvable…) : inutile de réessayer.
    if (state.jobRunning) {
      state.jobRunning = false;
      showOnly("setup-card");
    }
    showError(error.message);
    refreshHistory();
    return;
  }
  if (jobId !== state.jobId) return;

  if (job.status === "termine") {
    const wasRunning = state.jobRunning;
    state.jobRunning = false;
    showResult(job);
    const result = job.result;
    if (wasRunning && result.transcribed !== false) {
      notifyDone(tr("Transcription terminée"),
        `${job.name} · ${formatDuration(result.duration)}, ${trn(result.word_count, "{n} mot", "{n} mots")}`);
    } else if (wasRunning && result.transcribe_error) { // vidéo ouverte pour sa miniature : elle reste telle quelle
      showError(tr(result.transcribe_error));
      notifyDone(tr("Transcription interrompue"), tr(result.transcribe_error));
    }
    return;
  }
  if (job.status === "erreur") {
    state.jobRunning = false;
    showOnly("setup-card");
    const error = job.error ? tr(job.error) : tr("La transcription a échoué.");
    showSetupNotice(error);
    notifyDone(tr("Transcription interrompue"), error);
    return;
  }
  if (job.status === "annule") {
    state.jobRunning = false;
    showOnly("setup-card");
    return;
  }

  const eta = job.eta_seconds ? tr("Temps restant estimé pour cette étape : {eta}", { eta: formatEta(job.eta_seconds) }) : "";
  // En attente : d'autres fichiers de la file d'attente passent avant.
  const stage = job.status === "en_attente" && state.queueBusy ? tr("En attente de la fin des autres transcriptions…") : tr(job.stage);
  setProgress(job.progress, stage, eta);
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
  return Boolean(state.upload) || state.jobRunning || state.queueSending.length > 0
    || (typeof studio !== "undefined" && studio.rendering);
}

async function cancelTranscription() {
  $("cancel-btn").disabled = true;
  if (state.upload) {
    state.upload.abort();
    return;
  }
  if (state.jobId) {
    await api(`/api/jobs/${state.jobId}/cancel`, { method: "POST" }).catch(() => {});
    setProgress(0, tr("Annulation…"));
  }
}

// ---------------------------------------------------------------------------
// File d'attente : plusieurs fichiers transcrits l'un après l'autre, avec les
// mêmes réglages. Le serveur garde la file (elle continue même si la page est
// rechargée) ; l'accueil la montre, entre la zone de dépôt et l'historique.
// ---------------------------------------------------------------------------

function queueBusy() {
  return state.queueBusy || state.queueSending.length > 0;
}

// Ajoute les fichiers à la file. Ils sont envoyés un par un, dans l'ordre
// (un fichier lu là où il est n'a besoin que de sa demande).
function addToQueue(files) {
  const items = files.map((file) => ({ file, name: file.name, cancelled: false }));
  state.queueSending.push(...items);
  setFiles([]);
  $("file-input").value = "";
  renderQueue();
  for (const item of items) {
    state.queueChain = state.queueChain.then(() => sendQueued(item));
  }
}

async function sendQueued(item) {
  try {
    if (!item.cancelled) await postQueuedJob(item.file, item);
  } catch (error) {
    if (!item.cancelled) showError(tr("« {name} » n'a pas pu être ajouté à la file d'attente : {message}", { name: item.name, message: error.message }));
  }
  state.queueSending = state.queueSending.filter((other) => other !== item);
  await refreshQueue();
}

// `item` : le fichier en attente d'envoi ; son bouton « Annuler » arrête l'envoi (item.xhr).
function postQueuedJob(file, item = null) {
  const params = jobParams(file, true);
  if (file.path) return api(`/api/jobs?${params}`, { method: "POST" });
  return new Promise((resolve, reject) => { // envoi du fichier à l'application
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/jobs?${params}`);
    for (const [name, value] of Object.entries(API_HEADERS)) xhr.setRequestHeader(name, value);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.onload = () => {
      let data = {};
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* réponse illisible */
      }
      if (xhr.status === 200 && data.id) resolve(data);
      else reject(new Error(data.error ? tr(data.error) : tr("L'envoi du fichier a échoué.")));
    };
    xhr.onerror = () => reject(new Error(tr("Impossible de joindre l'application. Est-elle toujours ouverte ?")));
    xhr.onabort = () => reject(new Error(tr("L'envoi du fichier a échoué.")));
    if (item) item.xhr = xhr;
    xhr.send(file);
    refreshQueue(); // le fichier apparaît dans la file pendant son envoi
  });
}

async function refreshQueue() {
  clearTimeout(state.queueTimer);
  let data;
  try {
    data = await (await api("/api/queue")).json();
  } catch (error) {
    console.error(error);
    state.queueTimer = setTimeout(refreshQueue, 3000);
    return;
  }
  const wasBusy = queueBusy();
  const done = new Set(state.queue.filter((job) => job.status === "termine").map((job) => job.id));
  if (!wasBusy) state.queueSeen = new Set(data.jobs.filter((job) => !["en_attente", "en_cours"].includes(job.status)).map((job) => job.id));
  state.queue = data.jobs;
  state.queueBusy = data.busy;
  // Une transcription vient de se terminer : elle rejoint les projets récents.
  if (state.queue.some((job) => job.status === "termine" && !done.has(job.id))) refreshHistory();
  if (wasBusy && !queueBusy()) queueFinished();
  renderQueue();
  updateStartButton();
  if (queueBusy()) state.queueTimer = setTimeout(refreshQueue, 1000);
}

// Toute la file est passée : un son, et une notification si la fenêtre n'est pas devant.
function queueFinished() {
  const series = state.queue.filter((job) => !state.queueSeen.has(job.id));
  const done = series.filter((job) => job.status === "termine").length;
  const failed = series.filter((job) => job.status === "erreur").length;
  if (!done && !failed) return;
  let body = trn(done, "{n} fichier transcrit", "{n} fichiers transcrits");
  if (failed) body += `, ${trn(failed, "{n} erreur", "{n} erreurs")}`;
  notifyDone(tr("File d'attente terminée"), body);
}

function queueStatus(job) {
  if (job.status === "en_attente") {
    return job.stage === "Réception du fichier…" ? tr(job.stage)
      : job.position === 1 ? tr("Prochaine transcription") : tr("En attente");
  }
  if (job.status === "en_cours") {
    const parts = [tr(job.stage), tr("{percent} %", { percent: Math.floor(job.progress * 100) })];
    if (job.eta_seconds) parts.push(tr("reste {eta}", { eta: formatEta(job.eta_seconds) }));
    return parts.join(" · ");
  }
  if (job.status === "termine") {
    const facts = [];
    if (job.duration !== null) facts.push(formatDuration(job.duration));
    if (job.word_count !== null) facts.push(trn(job.word_count, "{n} mot", "{n} mots"));
    return facts.join(" · ") || tr("Terminé");
  }
  if (job.status === "erreur") return job.error ? tr(job.error) : tr("La transcription a échoué.");
  return tr("Annulé");
}

const QUEUE_ICONS = { en_attente: "clock", en_cours: "wave", termine: "check", erreur: "alert", annule: "close" };

// Élément de la liste pour une transcription du serveur. La liste est mise à
// jour sur place (seuls le texte et la barre changent pendant le calcul) : un
// clic ou le survol d'un bouton ne sont pas perdus à chaque rafraîchissement.
function queueItem(job, existing) {
  if (existing && existing.dataset.status === job.status) {
    existing.querySelector(".history-meta").textContent = queueStatus(job);
    const bar = existing.querySelector(".meter > div");
    if (bar) bar.style.width = `${job.progress * 100}%`;
    return existing;
  }
  const kind = el("span", { class: "history-kind" });
  kind.append(job.status === "termine" && job.kind ? kindIcon(job.kind) : icon(QUEUE_ICONS[job.status] || "clock"));
  const meta = el("div", { class: "history-meta" + (job.status === "erreur" ? " error" : "") }, queueStatus(job));
  const actions = el("div", { class: "history-actions" });
  const item = el("li", { class: "history-item", "data-job": job.id, "data-status": job.status }, kind,
    el("div", { class: "history-text" }, el("div", { class: "history-name", title: job.name }, job.name), meta), actions);
  if (job.status === "en_attente" || job.status === "en_cours") {
    actions.append(el("button", { class: "icon-btn", type: "button", title: tr("Annuler"),
      "aria-label": tr("Annuler la transcription de « {name} »", { name: job.name }),
      onclick: () => cancelQueued(job) }, icon("close")));
  }
  if (job.status === "en_cours") {
    item.classList.add("current");
    const meter = el("div", { class: "meter" }, el("div"));
    meter.firstChild.style.width = `${job.progress * 100}%`;
    item.append(meter);
  }
  if (job.status === "termine") {
    item.classList.add("done");
    item.tabIndex = 0;
    item.setAttribute("role", "button");
    actions.append(el("button", { class: "btn small", type: "button" }, tr("Ouvrir")));
    item.addEventListener("click", () => openHistoryEntry(job, state.homeModule));
    item.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openHistoryEntry(job, state.homeModule);
      }
    });
  }
  return item;
}

// Fichier qui attend d'être envoyé à l'application (navigateur seulement).
function sendingItem(item) {
  if (item.node) return item.node;
  const kind = el("span", { class: "history-kind" }, icon("clock"));
  const remove = el("button", { class: "icon-btn", type: "button", title: tr("Annuler"),
    "aria-label": tr("Annuler la transcription de « {name} »", { name: item.name }) }, icon("close"));
  remove.addEventListener("click", () => {
    item.cancelled = true;
    if (item.xhr) item.xhr.abort(); // envoi en cours : arrêté
    state.queueSending = state.queueSending.filter((other) => other !== item);
    renderQueue();
  });
  item.node = el("li", { class: "history-item" }, kind,
    el("div", { class: "history-text" }, el("div", { class: "history-name", title: item.name }, item.name),
      el("div", { class: "history-meta" }, tr("En attente d'envoi"))),
    el("div", { class: "history-actions" }, remove));
  return item.node;
}

function renderQueue() {
  const jobs = state.queue;
  // Le fichier en cours d'envoi est déjà dans la file du serveur.
  const sending = state.queueSending.filter((item) => !item.cancelled && !jobs.some((job) => job.name === item.name
    && job.stage === "Réception du fichier…"));
  $("queue").hidden = !jobs.length && !sending.length;
  const waiting = jobs.filter((job) => job.status === "en_attente" || job.status === "en_cours").length + sending.length;
  const done = jobs.filter((job) => job.status === "termine").length;
  $("queue-count").textContent = waiting
    ? trn(waiting, "{n} à faire", "{n} à faire") + (done ? ` · ${trn(done, "{n} terminée", "{n} terminées")}` : "")
    : trn(done, "{n} terminée", "{n} terminées");
  $("queue-clear").hidden = !jobs.some((job) => !["en_attente", "en_cours"].includes(job.status));
  renderBatchButton(); // « Créer toutes les vidéos » (montage.js)
  const list = $("queue-list");
  const existing = new Map([...list.querySelectorAll("li[data-job]")].map((item) => [item.dataset.job, item]));
  const items = [...jobs.map((job) => queueItem(job, existing.get(job.id))), ...sending.map(sendingItem)];
  // Les éléments déjà en place ne sont pas déplacés (le survol et le focus restent).
  if (items.length !== list.children.length || items.some((item, i) => list.children[i] !== item)) {
    list.replaceChildren(...items);
  }
}

async function cancelQueued(job) {
  await api(`/api/jobs/${job.id}/cancel`, { method: "POST" }).catch((error) => showError(error.message));
  refreshQueue();
}

async function clearQueue() {
  await api("/api/queue/clear", { method: "POST" }).catch((error) => showError(error.message));
  refreshQueue();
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
  // Vidéo ouverte pour sa miniature : pas encore de texte (transcription possible ensuite).
  const transcribed = result.transcribed !== false;
  $("result-card").classList.toggle("not-transcribed", !transcribed);
  const facts = transcribed ? [
    formatDuration(result.duration),
    // Traduction : « français → anglais ».
    result.translated_from ? `${tr(result.source_language_name)} → ${tr(result.language_name)}` : tr(result.language_name),
    trn(result.word_count, "{n} mot", "{n} mots"),
  ] : [formatDuration(result.duration), tr("pas encore transcrite")];
  if (result.has_speakers) facts.push(trn(result.speakers.length, "{n} personne", "{n} personnes"));
  $("result-meta").textContent = facts.join(" · ");
  const details = transcribed ? [tr("Modèle : {name}", { name: tr(result.model_name) })] : [];
  if (result.translated_from) details.push(tr("Traduit en anglais par Whisper"));
  if (job.elapsed) {
    details.push(tr("Calculé en {duration} par {device}", { duration: formatDuration(job.elapsed), device: deviceLabel(job.device) }));
  }
  $("result-meta").title = details.join("\n");
  const warnings = result.warnings.map((w) => el("p", { class: "notice" }, tr(w)));
  if (!result.has_file && !transcribed) {
    warnings.push(el("p", { class: "notice" }, tr("La vidéo n'est plus disponible : elle a été déplacée ou supprimée.")));
  } else if (!result.has_file) {
    warnings.push(el("p", { class: "notice" }, result.video
      ? tr("Transcription rouverte : la vidéo n'est plus disponible. Le texte, les sous-titres et les exports restent utilisables ; pour créer la vidéo sous-titrée, relancez la transcription du fichier.")
      : tr("Transcription rouverte : le fichier audio n'est plus disponible. Le texte et les exports restent utilisables.")));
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


  // Vidéo : modules Sous-titres (ouvert d'abord), Transcription et Miniature ;
  // fichier audio : Transcription seulement, avec le texte cliquable à gauche.
  const isVideo = Boolean(result.video);
  $("result-card").classList.toggle("is-video", isVideo);
  $("result-card").classList.toggle("is-audio", !isVideo);
  // Les mots à vérifier : au-dessus des sous-titres, ou au-dessus de l'export.
  if (isVideo) $("tab-texts").insertBefore($("review-card"), $("cue-list"));
  else $("transcript-slot").prepend($("review-card"));
  // Le module demandé sur l'accueil ; sinon Sous-titres (vidéo), Transcription (audio)
  // ou Miniature (vidéo pas encore transcrite).
  let module = state.openModule || (!transcribed ? "thumbnail" : isVideo ? "subtitles" : "transcript");
  if (!isVideo) module = "transcript";
  state.openModule = "";
  $("result-card").dataset.module = module; // la mise en page, avant de préparer le lecteur
  renderTranscribeCard();

  showOnly("result-card");
  updateExportOptions();
  setupStudio(job); // lecteur, sous-titres incrustés (fichiers vidéo) : studio.js
  setupThumbnail(job); // miniature de la vidéo : thumbnail.js
  setupTranscript(); // texte cliquable (fichiers audio) : transcript.js
  setupReview(); // mots à vérifier : review.js
  selectModule(module); // après le lecteur : le module Miniature en a besoin
  refreshModels(); // le modèle de séparation des voix a pu être téléchargé entre-temps
  refreshHistory(); // la transcription vient d'y être ajoutée
}


// Vidéo pas encore transcrite : la transcription se fait dans le même projet,
// avec les réglages de l'accueil (la miniature est gardée).
function transcriptionSettings() {
  const model = state.models.find((m) => m.id === $("model-select").value);
  const language = $("language-select").selectedOptions[0];
  return model ? tr("Avec les réglages de l'accueil : {model}, {language}.",
    { model: tr(model.name), language: language ? language.textContent.toLowerCase() : "" }) : "";
}

function renderTranscribeCard() {
  const ready = Boolean($("model-select").value);
  $("transcribe-btn").disabled = !ready || !(state.result && state.result.has_file);
  $("transcribe-settings").textContent = !ready
    ? tr("Téléchargez d'abord un modèle de transcription (accueil, « Gérer les modèles… »).")
    : state.result && !state.result.has_file ? tr("La vidéo n'est plus disponible : elle a été déplacée ou supprimée.")
      : transcriptionSettings();
}

async function transcribeProject() {
  const params = new URLSearchParams({
    model: $("model-select").value,
    language: $("language-select").value,
    translate: $("translate").checked ? "1" : "0",
    diarize: $("diarize").checked ? "1" : "0",
    speakers: radioValue("speakers"),
  });
  const jobId = state.jobId;
  try {
    await api(`/api/jobs/${jobId}/transcribe?${params}`, { method: "POST" });
  } catch (error) {
    showError(error.message);
    return;
  }
  prepareNotifications();
  state.openModule = $("result-card").dataset.module; // on revient sur ce module ensuite
  if (state.namesTimer) saveNames();
  state.view += 1;
  resetThumbnail(); // réglages de la miniature en attente : enregistrés avant de partir
  resetStudio();
  resetTranscript();
  resetReview();
  $("progress-file").textContent = $("result-file").textContent;
  state.jobStartedAt = Date.now();
  state.jobRunning = true;
  state.fileSent = false;
  renderSteps(expectedSteps(), 0);
  setProgress(0, tr("Préparation…"));
  $("cancel-btn").disabled = false;
  $("progress-device").hidden = true;
  showOnly("progress-card");
  state.jobId = jobId;
  pollJob(jobId);
}

// Modules du studio : chaque outil a son bouton dans la colonne de gauche et
// son panneau à droite.
function selectModule(name) {
  $("result-card").dataset.module = name;
  for (const button of document.querySelectorAll(".module-btn[data-module]")) {
    button.setAttribute("aria-pressed", String(button.dataset.module === name));
  }
  if (name === "transcript") schedulePreview();
  thumbnailModuleChanged(name === "thumbnail"); // aperçu de la miniature (thumbnail.js)
  drawWave(); // la partie déjà lue de la frise prend la couleur du module (studio.js)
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
  $("download-btn").textContent = tr({
    texte: "Enregistrer le fichier texte",
    word: "Enregistrer le document Word",
    dialogue: "Enregistrer le dialogue",
    srt: "Enregistrer les sous-titres (.srt)",
  }[format]);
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
      longest.textContent = tr("Sous-titre le plus long : {n} caractères (« {text} »). S'il rentre à l'écran, tous les autres rentrent aussi.",
        { n: data.longest.length, text: data.longest });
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
  if (!copied) throw new Error(tr("le presse-papiers n'est pas accessible."));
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
    showToast(tr("Texte copié dans le presse-papiers."));
  } catch (error) {
    showError(tr("Impossible de copier : {message}", { message: error.message }));
  } finally {
    button.disabled = false;
  }
}

async function newTranscription() {
  // Une vidéo en cours de création continue sans la page : on prévient où la retrouver.
  if (studio.rendering && !(await askConfirm(tr("Revenir à l'accueil pendant la création de la vidéo ?"),
    tr("La vidéo continue d'être créée. Pour l'enregistrer, rouvrez ensuite ce projet depuis « Projets récents »."),
    tr("Revenir à l'accueil")))) return;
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
  setFiles([]);
  $("file-input").value = "";
  showOnly("setup-card");
  refreshQueue(); // la file d'attente a pu avancer pendant ce temps
}

// ---------------------------------------------------------------------------
// Démarrage
// ---------------------------------------------------------------------------

async function init() {
  translateDocument(); // textes de index.html, en anglais si besoin (i18n.js)
  renderLangButton();
  setupDropzone();

  try {
    const info = await (await api("/api/info")).json();
    const select = $("language-select");
    for (const lang of info.languages) select.append(el("option", { value: lang.code }, tr(lang.name)));
    $("foot").textContent = tr("ShortForge {version} · Modèles enregistrés dans : {folder}",
      { version: info.version, folder: info.models_dir });
  } catch (error) {
    showSetupNotice(tr("Impossible de joindre l'application. Relancez-la puis rechargez cette page."));
  }
  applyPrefs();

  $("diarize").addEventListener("change", () => {
    $("speakers-row").hidden = !$("diarize").checked;
    savePrefs();
  });
  $("notify").addEventListener("change", savePrefs);
  $("translate").addEventListener("change", () => {
    updateStartButton();
    savePrefs();
  });
  $("models-btn").addEventListener("click", () => $("models-dialog").showModal());
  $("rail-models-btn").addEventListener("click", () => $("models-dialog").showModal());
  $("gpu-tip-close").addEventListener("click", dismissGpuTip);
  $("models-close").addEventListener("click", () => $("models-dialog").close());
  $("models-dialog").addEventListener("click", (event) => {
    if (event.target === $("models-dialog")) $("models-dialog").close(); // clic à côté de la fenêtre
  });
  $("lang-btn").addEventListener("click", switchLanguage);
  $("queue-clear").addEventListener("click", clearQueue);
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
  for (const button of document.querySelectorAll("[data-home-module]")) {
    button.addEventListener("click", () => selectHomeModule(button.dataset.homeModule));
  }
  $("transcribe-btn").addEventListener("click", transcribeProject);
  lightScheme.addEventListener("change", () => applyTheme(themeChoice()));
  applyTheme(themeChoice());

  for (const button of document.querySelectorAll(".module-btn[data-module]")) {
    button.addEventListener("click", () => selectModule(button.dataset.module));
  }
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

  updateStartButton(); // « Chargement des modèles… » en attendant la liste
  await refreshModels();
  refreshHistory();
  refreshQueue(); // une file d'attente en route avant un rechargement de la page
}


init();
