"use strict";

// ---------------------------------------------------------------------------
// Module Musique : des morceaux instrumentaux créés sur l'ordinateur par
// ACE-Step (music.py, music_generation.py), et leur bibliothèque.
//
// À droite : les versions du modèle (proposées d'après la carte graphique ou
// la mémoire de l'ordinateur, à télécharger une fois) puis la demande (style,
// description, morceau à reprendre, plan du morceau, morceau de référence,
// durée, tempo, nombre de morceaux ; ou une variante d'un morceau de la
// bibliothèque, ou un de ses passages à refaire). À gauche : la création en
// cours et la bibliothèque (écoute, recherche, favoris, variante, passage,
// renommer, enregistrer, supprimer). Les morceaux sont des fichiers WAV rangés
// dans le dossier Musique de l'ordinateur.
// ---------------------------------------------------------------------------

const MUSIC_PREFS_KEY = "auto-transcript-music";
const MUSIC_STAGES = {
  preparation: "Préparation…",
  chargement: "Chargement du modèle…",
  composition: "Composition…",
  creation: "Création du son…",
  finition: "Finition…",
};
// Sans compositeur (le modèle qui prépare la structure du morceau), pourquoi.
const MUSIC_COMPOSER_NOTES = {
  processeur: "Sans carte graphique, le compositeur n'est pas utilisé : les morceaux sont plus simples.",
  memoire: "La carte graphique n'a pas assez de mémoire pour le compositeur : les morceaux sont plus simples.",
  erreur: "Le compositeur n'a pas pu être chargé (détails dans le journal musique.log) : les morceaux sont plus simples.",
};
const MUSIC_FIT_NOTES = {
  lent: "Sans carte graphique adaptée, la musique est créée par le processeur : comptez plusieurs minutes par morceau.",
  trop_lourd: "Trop lourde pour cet ordinateur.",
};

Object.assign(ICONS, {
  play: "M8 5.5v13l10.5-6.5z",
  pause: "M8 5v14M16 5v14",
  star: "M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z",
  pencil: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4",
  download: "M12 4v11M7 10l5 5 5-5M5 20h14",
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  variant: "M4 7h11l-3-3M20 17H9l3 3M18 7a3 3 0 0 1 0 6M6 17a3 3 0 0 1 0-6",
  passage: "M3 12h2M19 12h2M7 5h10v14H7zM10 9v6M12 7v10M14 9v6",
});
const MIN_PASSAGE = 3; // secondes (comme music_generation.py)
const MAX_PASSAGE = 90;

const music = {
  data: null, // état reçu de l'application (/api/music)
  open: false, // écran Musique affiché
  timer: null,
  showVersions: false, // liste des versions dépliée (une fois une version installée)
  audio: null, // lecteur des morceaux
  playing: null, // morceau en cours d'écoute (identifiant)
  renaming: null, // morceau en cours de renommage (identifiant)
  taskId: null, // création suivie (pour prévenir quand elle est finie)
  pendingStyle: "", // style, plan et version de la dernière fois, choisis dès que la liste arrive
  pendingPlan: "",
  pendingVersion: "",
  variant: null, // variante en préparation : morceau d'origine { id, title }
  passage: null, // passage à refaire : { id, title, duration, start, end }
  preview: null, // écoute du passage choisi
  preparing: { reference: false, cover: false }, // morceau de référence, ou à reprendre, en cours de préparation
  versionsKey: null, // listes reconstruites seulement quand elles changent
  listKey: null,
};

// ---------------------------------------------------------------------------
// Réglages gardés d'une fois sur l'autre
// ---------------------------------------------------------------------------

function loadMusicPrefs() {
  try {
    return JSON.parse(localStorage.getItem(MUSIC_PREFS_KEY) || "{}") || {};
  } catch {
    return {};
  }
}

function saveMusicPrefs() {
  const prefs = {
    version: $("music-version").value,
    style: selectedStyle(),
    prompt: $("music-prompt").value,
    plan: $("music-plan").value,
    structure: $("music-structure").value,
    duration: Number($("music-duration").value),
    bpm: $("music-bpm").value,
    count: Number(radioValue("music-number")) || 1,
    creativity: radioValue("music-creativity"),
    variation: radioValue("music-variation"),
    fidelity: radioValue("music-fidelity"),
    melody: $("music-cover-melody").checked,
    exact: $("music-cover-exact").checked,
  };
  try {
    localStorage.setItem(MUSIC_PREFS_KEY, JSON.stringify(prefs));
  } catch {
    /* stockage indisponible : les réglages valent pour cette fois */
  }
}

function applyMusicPrefs() {
  const prefs = loadMusicPrefs();
  if (prefs.prompt) $("music-prompt").value = prefs.prompt;
  if (prefs.duration) $("music-duration").value = prefs.duration;
  if (prefs.bpm !== undefined) $("music-bpm").value = prefs.bpm; // valeur inconnue : « Automatique »
  if (prefs.count) setRadio("music-number", String(prefs.count));
  if (prefs.creativity) setRadio("music-creativity", prefs.creativity);
  if (prefs.variation) setRadio("music-variation", prefs.variation);
  if (prefs.fidelity) setRadio("music-fidelity", prefs.fidelity);
  $("music-cover-melody").checked = Boolean(prefs.melody);
  $("music-cover-exact").checked = Boolean(prefs.exact);
  if (prefs.structure) $("music-structure").value = prefs.structure;
  music.pendingStyle = prefs.style || "";
  music.pendingPlan = prefs.plan || "";
  music.pendingVersion = prefs.version || "";
  updateDurationLabel();
}

// ---------------------------------------------------------------------------
// Ouverture de l'écran, et état reçu de l'application
// ---------------------------------------------------------------------------

function openMusic() {
  showOnly("music-card");
  music.open = true;
  refreshMusic();
}

// Un autre module choisi dans la colonne de gauche. Une création en cours continue
// (et l'état est toujours suivi, pour prévenir quand elle est finie).
function closeMusic() {
  music.open = false;
  stopTrack();
  stopPreview();
  showOnly("setup-card");
}

async function refreshMusic() {
  clearTimeout(music.timer);
  try {
    music.data = await (await api("/api/music")).json();
  } catch (error) {
    console.error(error);
    if (music.open) music.timer = setTimeout(refreshMusic, 3000);
    return;
  }
  renderMusic();
  // Pendant un téléchargement ou une création, l'état est redemandé régulièrement.
  const versions = music.data.versions || [];
  const task = music.data.task;
  const busy = versions.some((v) => v.status === "en_cours") || (task && task.status === "en_cours");
  if (busy) music.timer = setTimeout(refreshMusic, 1000);
}

function renderMusic() {
  const data = music.data;
  if (!data) return;
  const installed = data.versions.filter((v) => v.installed);
  const setupVisible = !installed.length || music.showVersions;
  $("music-setup").hidden = !setupVisible;
  $("music-form").hidden = !installed.length;
  $("music-versions-btn").setAttribute("aria-expanded", String(music.showVersions));
  $("music-empty-ready").hidden = !installed.length;
  $("music-empty-setup").hidden = Boolean(installed.length);
  renderHardware(data);
  renderVersions(data);
  renderVersionSelect(installed);
  renderStyles(data.styles);
  renderPlans(data.plans);
  renderChosen("reference");
  renderChosen("cover");
  renderComposer();
  renderVariant();
  renderPassage();
  renderCover();
  renderTask(data.task);
  renderTracks();
  updateMusicStart();
}

function renderHardware(data) {
  const hw = data.hardware;
  let text;
  if (hw.kind === "nvidia") {
    text = tr("Votre ordinateur : {name}, {memory} Go de mémoire graphique.", { name: hw.name, memory: formatNumber(hw.memory_gb) });
  } else if (hw.kind === "apple") {
    text = tr("Votre ordinateur : Mac à puce Apple ({memory} Go utilisables pour la musique).", { memory: formatNumber(hw.memory_gb) });
  } else if (hw.kind === "cpu") {
    text = tr("Votre ordinateur : pas de carte graphique adaptée, la musique sera créée par le processeur (lent).");
  } else {
    text = "";
  }
  $("music-hardware").textContent = text;
  $("music-hardware").hidden = !text;
  $("music-blocker").textContent = tr(data.blocker || "");
  $("music-blocker").hidden = !data.blocker;
}

// ---------------------------------------------------------------------------
// Versions du modèle : téléchargement, suppression
// ---------------------------------------------------------------------------

function versionItem(version, blocked) {
  const name = el("div", { class: "model-name" }, tr(version.name));
  if (version.recommended) name.append(el("span", { class: "badge" }, tr("Conseillée pour cet ordinateur")));
  const actions = el("div", { class: "model-actions" });
  const item = el("li", { class: "model", "data-model": version.id, "data-state": version.status }, name, actions);
  const heavy = version.fit === "trop_lourd" || version.fit === "impossible";
  if (version.installed) {
    actions.append(
      el("span", { class: "model-state" }, icon("check"), tr("Installée")),
      el("button", { class: "icon-btn danger", type: "button", title: tr("Supprimer cette version"),
        "aria-label": tr("Supprimer la version {name}", { name: version.name }), onclick: () => deleteVersion(version) }, icon("trash")),
    );
  } else if (version.status === "en_cours") {
    actions.append(
      el("span", { class: "mono faint model-percent" }, `${Math.floor(version.progress * 100)} %`),
      el("button", { class: "icon-btn", type: "button", title: tr("Annuler le téléchargement"),
        "aria-label": tr("Annuler le téléchargement"), onclick: () => cancelVersionDownload(version) }, icon("close")),
    );
  } else if (!heavy && !blocked) {
    actions.append(el("button", { class: "btn small" + (version.recommended ? " primary" : ""), type: "button",
      onclick: () => downloadVersion(version) }, version.status === "erreur" ? tr("Réessayer") : tr("Télécharger")));
  }
  const size = version.installed
    ? formatSize(version.size_mb)
    : tr("{size} à télécharger", { size: formatSize(version.download_mb) });
  item.append(el("div", { class: "model-desc" }, `${size} · ${tr(version.description)}`));
  const note = MUSIC_FIT_NOTES[version.fit];
  if (note && !version.installed) item.append(el("div", { class: "model-note" + (heavy ? " heavy" : "") }, tr(note)));
  if (heavy && !version.installed) item.classList.add("unavailable");
  if (version.status === "en_cours") {
    const meter = el("div", { class: "meter" }, el("div"));
    meter.firstChild.style.width = `${version.progress * 100}%`;
    item.append(meter);
  }
  if (version.error) item.append(el("div", { class: "model-error" }, tr(version.error)));
  return item;
}

function renderVersions(data) {
  const list = $("music-versions");
  // Pendant un téléchargement, seule la progression change : mise à jour sur place.
  const key = JSON.stringify(data.versions.map((v) => [v.id, v.status, v.installed, v.error, v.download_mb])) + data.blocker;
  if (key === music.versionsKey) {
    for (const version of data.versions.filter((v) => v.status === "en_cours")) {
      const item = list.querySelector(`[data-model="${version.id}"]`);
      if (!item) continue;
      item.querySelector(".model-percent").textContent = `${Math.floor(version.progress * 100)} %`;
      item.querySelector(".meter > div").style.width = `${version.progress * 100}%`;
    }
    return;
  }
  music.versionsKey = key;
  list.replaceChildren(...data.versions.map((v) => versionItem(v, Boolean(data.blocker))));
}

function renderVersionSelect(installed) {
  const select = $("music-version");
  const key = installed.map((v) => v.id).join(",");
  if (select.dataset.key === key) return;
  select.dataset.key = key;
  const previous = select.value || music.pendingVersion;
  select.replaceChildren(...installed.map((v) => el("option", { value: v.id }, tr(v.name))));
  const best = installed.find((v) => v.recommended) || installed[installed.length - 1];
  if (installed.some((v) => v.id === previous)) select.value = previous;
  else if (best) select.value = best.id;
}

async function downloadVersion(version) {
  const size = formatSize(version.download_mb);
  const ok = await askConfirm(tr("Télécharger {name} ?", { name: version.name }),
    tr("Environ {size} à télécharger, une seule fois. Ensuite, la musique se crée sans Internet.", { size }),
    tr("Télécharger"));
  if (!ok) return;
  try {
    await api(`/api/music/versions/${version.id}/download`, { method: "POST" });
  } catch (error) {
    showError(error.message);
  }
  music.versionsKey = null;
  refreshMusic();
}

async function cancelVersionDownload(version) {
  await api(`/api/music/versions/${version.id}/cancel`, { method: "POST" }).catch(() => {});
  setTimeout(refreshMusic, 600);
}

async function deleteVersion(version) {
  const others = music.data.versions.filter((v) => v.installed && v.id !== version.id).length;
  const text = others
    ? tr("Il faudra la télécharger à nouveau pour l'utiliser. Les morceaux déjà créés sont gardés.")
    : tr("C'est la seule version installée : le moteur de calcul est supprimé aussi. Les morceaux déjà créés sont gardés.");
  const ok = await askConfirm(tr("Supprimer la version « {name} » ?", { name: version.name }), text, tr("Supprimer"));
  if (!ok) return;
  try {
    await api(`/api/music/versions/${version.id}`, { method: "DELETE" });
  } catch (error) {
    showError(error.message);
  }
  music.versionsKey = null;
  refreshMusic();
}

// ---------------------------------------------------------------------------
// Demande : style, description, durée, tempo, nombre de morceaux
// ---------------------------------------------------------------------------

function selectedStyle() {
  const chosen = document.querySelector("#music-styles [aria-pressed='true']");
  return chosen ? chosen.dataset.style : "";
}

function renderStyles(styles) {
  const box = $("music-styles");
  if (box.childElementCount) return;
  for (const style of styles) {
    const chip = el("button", { class: "music-style", type: "button", "data-style": style.id, "aria-pressed": "false",
      title: style.prompt }, tr(style.name));
    chip.addEventListener("click", () => chooseMusicStyle(style, chip));
    box.append(chip);
  }
  const pending = styles.find((s) => s.id === music.pendingStyle);
  if (!pending) return;
  box.querySelector(`[data-style="${pending.id}"]`).setAttribute("aria-pressed", "true");
  // Description gardée d'une version d'avant de ce style : la nouvelle, plus riche, la remplace.
  if (pending.former.includes($("music-prompt").value.trim())) $("music-prompt").value = pending.prompt;
}

// Un style choisi remplit la description (sauf si l'utilisateur l'a écrite lui-même).
function chooseMusicStyle(style, chip) {
  const previous = music.data.styles.find((s) => s.id === selectedStyle());
  const wasOn = chip.getAttribute("aria-pressed") === "true";
  for (const other of $("music-styles").children) other.setAttribute("aria-pressed", "false");
  const prompt = $("music-prompt");
  const untouched = !prompt.value.trim() || (previous && prompt.value.trim() === previous.prompt);
  if (wasOn) {
    if (untouched) prompt.value = "";
  } else {
    chip.setAttribute("aria-pressed", "true");
    if (untouched) prompt.value = style.prompt;
  }
  saveMusicPrefs();
  updateMusicStart();
}

// Plan du morceau : « Automatique », un plan proposé (qui remplit les étapes),
// ou « Personnalisé ». Les étapes restent modifiables.
function renderPlans(plans) {
  const select = $("music-plan");
  if (select.options.length > 2) return;
  const custom = select.querySelector('option[value="perso"]');
  for (const plan of plans) select.insertBefore(el("option", { value: plan.id }, tr(plan.name)), custom);
  const pending = music.pendingPlan;
  if (pending === "perso" || plans.some((p) => p.id === pending)) select.value = pending;
  if (plans.some((p) => p.id === pending)) $("music-structure").value = plans.find((p) => p.id === pending).text;
  showStructure();
}

function showStructure() {
  $("music-structure").hidden = !$("music-plan").value;
}

function choosePlan() {
  const plan = (music.data.plans || []).find((p) => p.id === $("music-plan").value);
  if (plan) $("music-structure").value = plan.text;
  showStructure();
  saveMusicPrefs();
}

// Étapes changées à la main : ce n'est plus le plan proposé.
function structureEdited() {
  const select = $("music-plan");
  const plan = (music.data.plans || []).find((p) => p.id === select.value);
  if (plan && $("music-structure").value.trim() !== plan.text) select.value = "perso";
  saveMusicPrefs();
}

// Les étapes à envoyer ("" : le modèle décide).
function chosenStructure() {
  return $("music-plan").value ? $("music-structure").value.trim() : "";
}

// Morceau de référence (`kind` « reference » : son son) et morceau à reprendre
// (« cover » : sa mélodie, son rythme, ses accords) : choisis dans l'ordinateur,
// préparés par l'application.
function renderChosen(kind) {
  const chosen = music.data[kind];
  const running = Boolean(music.data.task && music.data.task.status === "en_cours");
  const preparing = music.preparing[kind];
  $(`music-${kind}-choose`).hidden = Boolean(chosen);
  $(`music-${kind}-choose`).disabled = preparing || running;
  $(`music-${kind}-choose-text`).textContent = preparing ? tr("Préparation…") : tr("Choisir un fichier audio…");
  $(`music-${kind}-file`).hidden = !chosen;
  $(`music-${kind}-clear`).disabled = running;
  if (!chosen) return;
  $(`music-${kind}-name`).textContent = chosen.name;
  $(`music-${kind}-name`).title = chosen.name;
  $(`music-${kind}-duration`).textContent = formatDuration(chosen.duration);
}

async function chooseTrackFile(kind) {
  const desktop = desktopApi();
  if (!desktop || !desktop.choose_file) {
    $(`music-${kind}-input`).click(); // navigateur : fenêtre de choix habituelle
    return;
  }
  try {
    const chosen = await desktop.choose_file();
    if (chosen && chosen.path) await sendTrackFile(kind, `?path=${encodeURIComponent(chosen.path)}`);
  } catch (error) {
    showError(tr("Impossible d'ouvrir le fichier : {message}", { message: error.message }));
  }
}

async function sendTrackFile(kind, query, file = null) {
  music.preparing[kind] = true;
  renderChosen(kind);
  try {
    await api(`/api/music/${kind}${query}`, { method: "POST", body: file });
  } catch (error) {
    showError(error.message);
  }
  music.preparing[kind] = false;
  refreshMusic();
}

async function clearTrackFile(kind) {
  try {
    await api(`/api/music/${kind}`, { method: "DELETE" });
  } catch (error) {
    showError(error.message);
  }
  refreshMusic();
}

// Une reprise : un morceau à reprendre est choisi (un passage refait n'en est jamais une).
function isCover() {
  return Boolean(music.data && music.data.cover) && !music.passage;
}

// Une reprise garde la durée, le tempo et les étapes de l'original : ces
// réglages laissent la place à ceux de la reprise. Pour une reprise ou un
// passage refait, ACE-Step se passe du compositeur : sa créativité est cachée.
function renderCover() {
  const cover = isCover();
  $("music-cover-field").hidden = Boolean(music.passage);
  $("music-cover-options").hidden = !cover;
  $("music-prompt-cover").hidden = !cover;
  $("music-plan-field").hidden = cover;
  $("music-creativity-field").hidden = cover || Boolean(music.passage);
  $("music-bpm-field").hidden = cover;
  $("music-duration-field").hidden = cover || Boolean(music.passage); // un passage garde la durée de son morceau
}

// Le compositeur (le modèle qui prépare la structure du morceau) a-t-il servi
// la dernière fois avec cette version ? Connu après une première création.
function composerNote(used, reason) {
  return used ? tr("Compositeur actif : il prépare la structure de chaque morceau avant le son.")
    : tr(MUSIC_COMPOSER_NOTES[reason] || MUSIC_COMPOSER_NOTES.erreur);
}

function renderComposer() {
  const known = music.data.composers[$("music-version").value];
  const note = $("music-composer");
  note.hidden = !$("music-version").value;
  note.textContent = known ? composerNote(known.used, known.reason)
    : tr("Le compositeur (il prépare la structure de chaque morceau) sera indiqué après la première création avec cette version.");
  note.classList.toggle("off", Boolean(known) && !known.used);
}

// Variante ou passage refait : le formulaire reprend les réglages du morceau d'origine.
function fillFromTrack(track) {
  $("music-prompt").value = track.prompt || "";
  for (const chip of $("music-styles").children) chip.setAttribute("aria-pressed", String(chip.dataset.style === track.style));
  $("music-duration").value = Math.round(track.duration / 5) * 5;
  updateDurationLabel();
  const bpm = [...$("music-bpm").options].some((o) => o.value === String(track.bpm)) ? String(track.bpm) : "";
  $("music-bpm").value = bpm;
  const structure = track.structure || "";
  const plan = (music.data.plans || []).find((p) => p.text === structure);
  $("music-plan").value = structure ? (plan ? plan.id : "perso") : "";
  if (structure) $("music-structure").value = structure;
  showStructure();
  if ([...$("music-version").options].some((o) => o.value === track.version)) $("music-version").value = track.version;
  if (track.creativity) setRadio("music-creativity", track.creativity);
  if (track.cover) {
    setRadio("music-fidelity", track.cover.fidelity);
    $("music-cover-melody").checked = Boolean(track.cover.melody);
    $("music-cover-exact").checked = Boolean(track.cover.exact);
  }
  saveMusicPrefs();
}

function startVariant(track) {
  closePassage(false);
  music.variant = { id: track.id, title: track.title, cover: track.cover ? track.cover.of : "" };
  fillFromTrack(track);
  renderMusic();
  $("music-variant").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function closeVariant() {
  music.variant = null;
  renderMusic();
}

// Refaire un passage : par défaut, 10 secondes au milieu du morceau.
function startPassage(track) {
  music.variant = null;
  stopPreview();
  const duration = Math.floor(track.duration * 2) / 2;
  const length = Math.min(10, duration);
  const start = Math.max(0, Math.round(duration - length) / 2);
  music.passage = { id: track.id, title: track.title, duration, start, end: Math.min(duration, start + length) };
  fillFromTrack(track);
  for (const input of [$("music-passage-start"), $("music-passage-end")]) input.max = duration;
  renderMusic();
  $("music-passage").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function closePassage(render = true) {
  stopPreview();
  music.passage = null;
  if (render) renderMusic();
}

// Les deux curseurs : le passage dure de 3 s à 1 min 30 ; celui qu'on ne
// touche pas suit si besoin.
function movePassage(which) {
  const passage = music.passage;
  const value = Number($(`music-passage-${which}`).value);
  const limit = Math.min(MIN_PASSAGE, passage.duration);
  if (which === "start") {
    passage.start = Math.min(value, passage.duration - limit);
    passage.end = Math.min(Math.max(passage.end, passage.start + limit), passage.start + MAX_PASSAGE, passage.duration);
  } else {
    passage.end = Math.max(value, limit);
    passage.start = Math.max(Math.min(passage.start, passage.end - limit), passage.end - MAX_PASSAGE, 0);
  }
  stopPreview();
  renderPassage();
}

function renderPassage() {
  const passage = music.passage;
  if (passage && !music.data.tracks.some((t) => t.id === passage.id)) music.passage = null; // morceau supprimé
  $("music-passage").hidden = !music.passage;
  if (!music.passage) return;
  $("music-passage-title").textContent = tr("Refaire un passage de « {name} »", { name: passage.title });
  for (const which of ["start", "end"]) {
    const input = $(`music-passage-${which}`);
    input.value = passage[which];
    paintRange(input);
    $(`music-passage-${which}-value`).textContent = formatCueTime(passage[which]);
  }
  const zone = $("music-passage-zone");
  zone.style.left = `${(passage.start / passage.duration) * 100}%`;
  zone.style.width = `${((passage.end - passage.start) / passage.duration) * 100}%`;
  $("music-passage-play-text").textContent = music.preview ? tr("Arrêter l'écoute") : tr("Écouter ce passage");
}

// Écoute du passage choisi, dans le morceau d'origine.
function togglePreview() {
  if (music.preview) {
    stopPreview();
    renderPassage();
    return;
  }
  stopTrack();
  const passage = music.passage;
  const audio = new Audio(`/api/music/tracks/${passage.id}/audio`);
  music.preview = audio;
  audio.addEventListener("loadedmetadata", () => {
    audio.currentTime = passage.start;
  });
  audio.addEventListener("timeupdate", () => {
    if (audio.currentTime >= passage.end) {
      stopPreview();
      renderPassage();
    }
  });
  audio.play().catch(() => {
    if (music.preview !== audio) return; // écoute arrêtée avant de commencer : pas une erreur
    stopPreview();
    renderPassage();
    showError(tr("Ce morceau ne peut pas être lu."));
  });
  renderPassage();
}

function stopPreview() {
  if (!music.preview) return;
  music.preview.pause();
  music.preview.removeAttribute("src");
  music.preview.load();
  music.preview = null;
}

function renderVariant() {
  // Morceau d'origine supprimé : plus de variante.
  if (music.variant && !music.data.tracks.some((t) => t.id === music.variant.id)) music.variant = null;
  const variant = music.variant;
  $("music-variant").hidden = !variant;
  if (!variant) return;
  $("music-variant-title").textContent = tr("Variante de « {name} »", { name: variant.title });
  // Variante d'une reprise : elle ne suit l'original que s'il est encore le morceau à reprendre.
  const lost = Boolean(variant.cover) && !(music.data.cover && music.data.cover.name === variant.cover);
  $("music-variant-cover").hidden = !lost;
  if (lost) {
    $("music-variant-cover").textContent = tr("Pour que la variante suive encore « {name} », choisissez-le comme morceau à reprendre.",
      { name: variant.cover });
  }
}

function updateDurationLabel() {
  const seconds = Number($("music-duration").value);
  $("music-duration-value").textContent = formatDuration(seconds);
  paintRange($("music-duration"));
}

function updateMusicStart() {
  const data = music.data;
  const button = $("music-start");
  const task = data && data.task;
  const running = Boolean(task && task.status === "en_cours");
  const downloading = Boolean(data && data.versions.some((v) => v.status === "en_cours"));
  const prompt = $("music-prompt").value.trim();
  let hint = "";
  if (running) hint = tr("Une création est en cours.");
  else if (downloading) hint = tr("Attendez la fin du téléchargement.");
  else if (!prompt && !isCover()) hint = tr("Choisissez un style ou écrivez une description.");
  button.disabled = Boolean(hint) || !$("music-version").value;
  const count = Number(radioValue("music-number")) || 1;
  if (music.variant) button.textContent = count > 1 ? tr("Créer {n} variantes", { n: count }) : tr("Créer la variante");
  else if (music.passage) button.textContent = count > 1 ? tr("Refaire le passage {n} fois", { n: count }) : tr("Refaire le passage");
  else if (isCover()) button.textContent = count > 1 ? tr("Créer {n} reprises", { n: count }) : tr("Créer la reprise");
  else button.textContent = count > 1 ? tr("Créer {n} morceaux", { n: count }) : tr("Créer la musique");
  $("music-start-hint").textContent = hint;
}

async function startMusic() {
  prepareNotifications(); // son de fin : permis par ce clic
  const body = {
    version: $("music-version").value,
    style: selectedStyle(),
    prompt: $("music-prompt").value,
    structure: chosenStructure(),
    reference: Boolean(music.data.reference),
    duration: Number($("music-duration").value),
    bpm: $("music-bpm").value ? Number($("music-bpm").value) : null,
    count: Number(radioValue("music-number")) || 1,
    creativity: radioValue("music-creativity") || "normale",
  };
  if (music.variant) body.variant = { track: music.variant.id, amount: radioValue("music-variation") || "proche" };
  if (music.passage) body.passage = { track: music.passage.id, start: music.passage.start, end: music.passage.end };
  if (isCover()) {
    body.cover = { fidelity: radioValue("music-fidelity") || "fidele", melody: $("music-cover-melody").checked,
      exact: $("music-cover-exact").checked };
  }
  stopPreview();
  $("music-notice").hidden = true;
  try {
    const task = await (await api("/api/music/generate", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    })).json();
    music.taskId = task.id;
  } catch (error) {
    $("music-notice").textContent = error.message;
    $("music-notice").classList.add("error");
    $("music-notice").hidden = false;
    return;
  }
  saveMusicPrefs();
  refreshMusic();
}

async function cancelMusic() {
  await api("/api/music/cancel", { method: "POST" }).catch(() => {});
  setTimeout(refreshMusic, 400);
}

// ---------------------------------------------------------------------------
// Création en cours
// ---------------------------------------------------------------------------

function renderTask(task) {
  const box = $("music-task");
  if (!task || task.status !== "en_cours") {
    box.hidden = true;
    if (task && music.taskId === task.id) taskFinished(task);
    return;
  }
  music.taskId = task.id;
  box.hidden = false;
  let title;
  if (task.passage_of) {
    title = task.count > 1
      ? tr("Passage refait {index} sur {count} de « {name} »", { index: task.index + 1, count: task.count, name: task.passage_of })
      : tr("Passage refait de « {name} »", { name: task.passage_of });
  } else if (task.variant_of) {
    title = task.count > 1
      ? tr("Variante {index} sur {count} de « {name} »", { index: task.index + 1, count: task.count, name: task.variant_of })
      : tr("Variante de « {name} »", { name: task.variant_of });
  } else if (task.cover_of) {
    title = task.count > 1
      ? tr("Reprise {index} sur {count} de « {name} »", { index: task.index + 1, count: task.count, name: task.cover_of })
      : tr("Reprise de « {name} »", { name: task.cover_of });
  } else {
    title = task.count > 1
      ? tr("Création du morceau {index} sur {count}", { index: task.index + 1, count: task.count })
      : tr("Création du morceau");
  }
  $("music-task-title").textContent = title;
  let stage = tr(MUSIC_STAGES[task.stage] || MUSIC_STAGES.creation);
  if (task.stage === "chargement") stage += " " + tr("(la première fois, une minute ou plus)");
  $("music-task-stage").textContent = `${stage} · ${formatDuration(task.elapsed)}`;
  const withoutComposer = task.composer === false;
  $("music-task-composer").hidden = !withoutComposer;
  if (withoutComposer) $("music-task-composer").textContent = composerNote(false, task.composer_reason);
  const percent = Math.floor(task.progress * 100);
  $("music-task-percent").textContent = `${percent} %`;
  $("music-task-bar").style.width = `${percent}%`;
}

// Fin d'une création : un mot, et le carillon si demandé (réglage de l'accueil).
function taskFinished(task) {
  music.taskId = null;
  const made = task.tracks.length;
  if (task.status === "termine") {
    const message = trn(made, "{n} morceau créé.", "{n} morceaux créés.");
    showToast(message);
    notifyDone(tr("Musique prête"), message);
  } else if (task.status === "erreur") {
    showError(tr(task.error));
  } else if (task.status === "annule" && made) {
    showToast(trn(made, "Création annulée : {n} morceau a été gardé.", "Création annulée : {n} morceaux ont été gardés."));
  }
}

// ---------------------------------------------------------------------------
// Bibliothèque : liste, écoute, favoris, renommer, enregistrer, supprimer
// ---------------------------------------------------------------------------

function trackFacts(track) {
  const facts = [formatDuration(track.duration)];
  if (track.bpm) facts.push(`${track.bpm} BPM`);
  if (track.keyscale) facts.push(track.keyscale);
  const style = music.data.styles.find((s) => s.id === track.style);
  if (style) facts.push(tr(style.name));
  if (track.cover) facts.push(tr("reprise de {name}", { name: track.cover.of }));
  if (track.reference) facts.push(tr("réf. {name}", { name: track.reference }));
  if (track.composer === false) facts.push(tr("sans compositeur"));
  else if (track.composer && track.creativity === "inventive") facts.push(tr("compositeur inventif"));
  facts.push(formatDate(track.created_at));
  return facts.join(" · ");
}

function visibleTracks() {
  const words = $("music-search").value.toLowerCase().split(/\s+/).filter(Boolean);
  const favorites = $("music-favorites").checked;
  return music.data.tracks.filter((track) => {
    if (favorites && !track.favorite) return false;
    const style = music.data.styles.find((s) => s.id === track.style);
    const text = `${track.title} ${track.prompt} ${style ? tr(style.name) : ""}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

function renderTracks() {
  const tracks = music.data.tracks;
  const shown = visibleTracks();
  const key = JSON.stringify([shown.map((t) => [t.id, t.title, t.favorite]), music.playing, music.renaming]);
  $("music-count").textContent = tracks.length ? trn(tracks.length, "{n} morceau", "{n} morceaux") : "";
  $("music-tools").hidden = !tracks.length;
  $("music-empty").hidden = Boolean(tracks.length);
  $("music-none").hidden = !tracks.length || Boolean(shown.length);
  if (key === music.listKey) return; // rien de changé : la lecture en cours n'est pas interrompue
  music.listKey = key;
  $("music-list").replaceChildren(...shown.map(trackItem));
}

function trackItem(track) {
  const playing = music.playing === track.id;
  const play = el("button", { class: "history-kind play-btn", type: "button",
    title: playing ? tr("Pause") : tr("Écouter"), "aria-label": playing ? tr("Pause") : tr("Écouter") }, icon(playing ? "pause" : "play"));
  play.addEventListener("click", () => toggleTrack(track));

  const name = music.renaming === track.id
    ? renameInput(track)
    : el("div", { class: "history-name", title: track.title }, track.title);
  const text = el("div", { class: "history-text" }, name,
    el("div", { class: "history-meta", title: track.prompt }, trackFacts(track)));

  const favorite = el("button", { class: "icon-btn star" + (track.favorite ? " on" : ""), type: "button",
    "aria-pressed": String(Boolean(track.favorite)),
    title: track.favorite ? tr("Retirer des favoris") : tr("Ajouter aux favoris"),
    "aria-label": track.favorite ? tr("Retirer des favoris") : tr("Ajouter aux favoris") }, icon("star"));
  favorite.addEventListener("click", () => updateTrack(track, { favorite: !track.favorite }));
  const rename = el("button", { class: "icon-btn", type: "button", title: tr("Renommer"), "aria-label": tr("Renommer") }, icon("pencil"));
  rename.addEventListener("click", () => {
    music.renaming = track.id;
    renderTracks();
  });
  const variant = el("button", { class: "icon-btn", type: "button", title: tr("Créer une variante de ce morceau"),
    "aria-label": tr("Créer une variante de « {name} »", { name: track.title }) }, icon("variant"));
  variant.addEventListener("click", () => startVariant(track));
  const passage = el("button", { class: "icon-btn", type: "button", title: tr("Refaire un passage de ce morceau"),
    "aria-label": tr("Refaire un passage de « {name} »", { name: track.title }) }, icon("passage"));
  passage.addEventListener("click", () => startPassage(track));
  const save = el("button", { class: "icon-btn", type: "button", title: tr("Enregistrer une copie…"),
    "aria-label": tr("Enregistrer une copie…") }, icon("download"));
  save.addEventListener("click", () => saveFile({ name: track.file, url: `/api/music/tracks/${track.id}/audio` }));
  const actions = el("div", { class: "history-actions" }, favorite, variant, passage, rename, save);
  const desktop = desktopApi();
  if (desktop && desktop.reveal) {
    const reveal = el("button", { class: "icon-btn", type: "button", title: tr("Afficher dans le dossier"),
      "aria-label": tr("Afficher dans le dossier") }, icon("folder"));
    reveal.addEventListener("click", () => desktop.reveal(track.path));
    actions.append(reveal);
  }
  const remove = el("button", { class: "icon-btn danger", type: "button", title: tr("Supprimer"),
    "aria-label": tr("Supprimer « {name} »", { name: track.title }) }, icon("trash"));
  remove.addEventListener("click", () => deleteTrack(track));
  actions.append(remove);

  const item = el("li", { class: "history-item music-track" + (playing ? " playing" : ""), "data-track": track.id },
    play, text, actions);
  if (playing) {
    const meter = el("div", { class: "meter seek", title: tr("Aller à ce moment") }, el("div"));
    meter.addEventListener("click", (event) => {
      const box = meter.getBoundingClientRect();
      if (music.audio && music.audio.duration) {
        music.audio.currentTime = ((event.clientX - box.left) / box.width) * music.audio.duration;
      }
    });
    item.append(meter);
    updateSeek();
  }
  return item;
}

function renameInput(track) {
  const input = el("input", { type: "text", class: "music-rename", value: track.title, maxlength: "80",
    "aria-label": tr("Nouveau titre"), spellcheck: "false" });
  let done = false;
  const finish = (save) => {
    if (done) return;
    done = true;
    music.renaming = null;
    const title = input.value.trim();
    if (save && title && title !== track.title) updateTrack(track, { title });
    else renderTracks();
  };
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") finish(true);
    else if (event.key === "Escape") finish(false);
  });
  input.addEventListener("blur", () => finish(true));
  setTimeout(() => {
    input.focus();
    input.select();
  }, 0);
  return input;
}

async function updateTrack(track, changes) {
  if (changes.title && music.playing === track.id) stopTrack(); // le fichier est renommé : la lecture s'arrête
  try {
    await api(`/api/music/tracks/${track.id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(changes),
    });
  } catch (error) {
    showError(error.message);
  }
  refreshMusic();
}

async function deleteTrack(track) {
  const ok = await askConfirm(tr("Supprimer « {name} » ?", { name: track.title }),
    tr("Le fichier sera supprimé de l'ordinateur."), tr("Supprimer"));
  if (!ok) return;
  if (music.playing === track.id) stopTrack();
  try {
    await api(`/api/music/tracks/${track.id}`, { method: "DELETE" });
  } catch (error) {
    showError(error.message);
  }
  refreshMusic();
}

// Un seul lecteur pour toute la liste.
function toggleTrack(track) {
  if (music.playing === track.id && music.audio) {
    if (music.audio.paused) music.audio.play().catch(() => {});
    else music.audio.pause();
    return;
  }
  stopTrack();
  if (music.preview) {
    stopPreview();
    renderPassage();
  }
  const audio = new Audio(`/api/music/tracks/${track.id}/audio`);
  music.audio = audio;
  music.playing = track.id;
  audio.addEventListener("timeupdate", updateSeek);
  audio.addEventListener("play", updatePlayButton);
  audio.addEventListener("pause", updatePlayButton);
  audio.addEventListener("ended", () => {
    stopTrack();
  });
  audio.play().catch((error) => {
    console.error(error);
    showError(tr("Ce morceau ne peut pas être lu."));
    stopTrack();
  });
  renderTracks();
}

function stopTrack() {
  if (music.audio) {
    music.audio.pause();
    music.audio.removeAttribute("src");
    music.audio.load(); // le fichier est relâché (il peut être renommé ou supprimé)
  }
  music.audio = null;
  const wasPlaying = music.playing;
  music.playing = null;
  if (wasPlaying && music.data) renderTracks();
}

function updateSeek() {
  const audio = music.audio;
  const bar = document.querySelector(".music-track.playing .meter > div");
  if (!audio || !bar) return;
  bar.style.width = audio.duration ? `${(audio.currentTime / audio.duration) * 100}%` : "0%";
}

function updatePlayButton() {
  const button = document.querySelector(".music-track.playing .play-btn");
  if (!button || !music.audio) return;
  const paused = music.audio.paused;
  button.replaceChildren(icon(paused ? "play" : "pause"));
  button.title = paused ? tr("Écouter") : tr("Pause");
  button.setAttribute("aria-label", button.title);
}

function openMusicFolder() {
  const desktop = desktopApi();
  if (desktop && desktop.open_folder) desktop.open_folder(music.data.folder);
  else showToast(tr("Les morceaux sont dans : {folder}", { folder: music.data.folder }));
}

// ---------------------------------------------------------------------------
// Démarrage (appelé par app.js)
// ---------------------------------------------------------------------------

function initMusic() {
  applyMusicPrefs();
  $("music-start").addEventListener("click", startMusic);
  $("music-cancel").addEventListener("click", cancelMusic);
  $("music-folder").addEventListener("click", openMusicFolder);
  $("music-versions-btn").addEventListener("click", () => {
    music.showVersions = !music.showVersions;
    renderMusic();
  });
  $("music-search").addEventListener("input", renderTracks);
  $("music-favorites").addEventListener("change", renderTracks);
  $("music-duration").addEventListener("input", () => {
    updateDurationLabel();
    saveMusicPrefs();
  });
  $("music-prompt").addEventListener("input", () => {
    // Description changée à la main : le style choisi n'y correspond plus forcément, il reste affiché.
    updateMusicStart();
    saveMusicPrefs();
  });
  for (const input of [$("music-version"), $("music-bpm"), ...document.querySelectorAll('input[name="music-number"]'),
    ...document.querySelectorAll('input[name="music-creativity"]'),
    ...document.querySelectorAll('input[name="music-variation"]'), ...document.querySelectorAll('input[name="music-fidelity"]'),
    $("music-cover-melody"), $("music-cover-exact")]) {
    input.addEventListener("change", () => {
      saveMusicPrefs();
      updateMusicStart();
      if (music.data) renderComposer();
    });
  }
  $("music-plan").addEventListener("change", choosePlan);
  $("music-structure").addEventListener("input", structureEdited);
  for (const kind of ["reference", "cover"]) {
    $(`music-${kind}-choose`).addEventListener("click", () => chooseTrackFile(kind));
    $(`music-${kind}-clear`).addEventListener("click", () => clearTrackFile(kind));
    $(`music-${kind}-input`).addEventListener("change", (event) => {
      const file = event.target.files[0];
      event.target.value = ""; // le même fichier pourra être choisi à nouveau
      if (file) sendTrackFile(kind, `?name=${encodeURIComponent(file.name)}`, file);
    });
  }
  $("music-variant-close").addEventListener("click", closeVariant);
  $("music-passage-close").addEventListener("click", () => closePassage());
  $("music-passage-start").addEventListener("input", () => movePassage("start"));
  $("music-passage-end").addEventListener("input", () => movePassage("end"));
  $("music-passage-play").addEventListener("click", togglePreview);
}
