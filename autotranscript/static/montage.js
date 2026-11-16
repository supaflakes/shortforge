"use strict";

// ---------------------------------------------------------------------------
// Montage de la vidéo créée (module Sous-titres) : extrait gardé (meilleurs
// passages), passages coupés à la main, zooms sur les moments forts, cadrage
// qui suit le visage, son, musique de fond, logo et barre de progression ;
// texte de publication et annonce d'une nouvelle version.
//
// L'aperçu reproduit les calculs de video.py (zoom_at, track_at, le logo de
// _picture_graph) et de subtitles.py (progress_event) : toute modification
// de l'un doit être reportée dans l'autre.
// ---------------------------------------------------------------------------

const MONTAGE_PREFS_KEY = "shortforge-montage";
const MONTAGE_PROJECTS_MAX = 100; // les plus anciens projets sont oubliés

const montage = {
  normalize: false, // volume mis au niveau des plateformes
  denoise: false, // bruit de fond atténué
  progress: false, // barre de progression en haut de l'image
  follow: false, // format vertical : le cadre suit le visage
  logo: { enabled: true, corner: "tr", size: 0.18, opacity: 1 },
  music: { enabled: true, volume: 0.2, duck: true },
  assets: { logo: null, music: null }, // fichiers gardés par l'application : { name, version }
  logoRatio: 0, // hauteur / largeur de l'image du logo (0 : pas encore connue)
  projects: {}, // réglages propres à chaque projet : { manual, trim }
  manual: [], // passages coupés à la main dans ce projet : [[début, fin]]
  trim: null, // extrait gardé : [début, fin], ou null pour toute la vidéo
  track: [], // cadrage qui suit le visage : [[moment, cadrage de 0 à 1]]
  trackState: "", // "", "loading", "ok", "none" (aucun visage), "error"
  trackRequest: 0,
  trackTrim: "", // extrait sur lequel le visage a été suivi (trimKey) : recalculé seulement s'il change
  logoSrc: "", // adresse de l'image du logo posée sur l'aperçu (changée seulement si besoin)
  zoomSpans: null, // zooms réunis (début, fin), recalculés quand les sous-titres changent
  zoomShown: 1,
};

// --- Préférences -----------------------------------------------------------

function saveMontagePrefs() {
  if (state.jobId) {
    if (montage.manual.length || montage.trim) {
      delete montage.projects[state.jobId]; // (remis à la fin : le plus récent)
      montage.projects[state.jobId] = { manual: montage.manual, trim: montage.trim };
    } else {
      delete montage.projects[state.jobId];
    }
    const ids = Object.keys(montage.projects);
    for (const id of ids.slice(0, Math.max(0, ids.length - MONTAGE_PROJECTS_MAX))) delete montage.projects[id];
  }
  try {
    localStorage.setItem(MONTAGE_PREFS_KEY, JSON.stringify({
      normalize: montage.normalize, denoise: montage.denoise, progress: montage.progress, follow: montage.follow,
      logo: montage.logo, music: montage.music, projects: montage.projects,
    }));
  } catch {
    /* stockage indisponible : sans importance */
  }
}

function loadMontagePrefs() {
  let prefs = {};
  try {
    prefs = JSON.parse(localStorage.getItem(MONTAGE_PREFS_KEY)) || {};
  } catch {
    prefs = {};
  }
  const share = (value, low, high, fallback) =>
    (typeof value === "number" && value >= low && value <= high ? value : fallback);
  montage.normalize = prefs.normalize === true;
  montage.denoise = prefs.denoise === true;
  montage.progress = prefs.progress === true;
  montage.follow = prefs.follow === true;
  const logo = prefs.logo || {};
  montage.logo = {
    enabled: logo.enabled !== false,
    corner: ["tl", "tr", "bl", "br"].includes(logo.corner) ? logo.corner : "tr",
    size: share(logo.size, 0.05, 0.5, 0.18),
    opacity: share(logo.opacity, 0.1, 1, 1),
  };
  const music = prefs.music || {};
  montage.music = { enabled: music.enabled !== false, volume: share(music.volume, 0, 1, 0.2), duck: music.duck !== false };
  if (prefs.projects && typeof prefs.projects === "object") montage.projects = prefs.projects;
}

// --- Demandes envoyées à l'application --------------------------------------

// Coupes : blancs, hésitations, passages coupés à la main et extrait gardé.
function cutsRequest() {
  return { ...studio.cutSettings, manual: montage.manual, trim: montage.trim };
}

const logoWanted = () => Boolean(montage.assets.logo && montage.logo.enabled);
const musicWanted = () => Boolean(montage.assets.music && montage.music.enabled);

// Toutes les retouches de la vidéo créée (video.Edit, construit par le serveur).
function montageBody() {
  return {
    crop: cropRequest(),
    cuts: cutsRequest(),
    sound: { normalize: montage.normalize, denoise: montage.denoise },
    progress: montage.progress,
    logo: logoWanted() ? { corner: montage.logo.corner, size: montage.logo.size, opacity: montage.logo.opacity } : null,
    music: musicWanted() ? { volume: montage.music.volume, duck: montage.music.duck } : null,
  };
}

// --- Temps de la vidéo créée -------------------------------------------------

// Moment de la vidéo d'origine → moment de la vidéo créée (passages retirés en moins).
function outputTime(t) {
  let before = 0;
  for (const [start, end] of studio.removed) {
    if (t <= start) break;
    before += Math.min(t, end) - start;
  }
  return t - before;
}

function outputDuration() {
  const duration = studio.player ? studio.player.duration : 0;
  return Math.max(0, duration - studio.removed.reduce((sum, [start, end]) => sum + end - start, 0));
}

// --- Zooms (zoom_at de video.py) ---------------------------------------------

function zoomSpansNow() {
  if (!montage.zoomSpans) {
    const ramp = studio.constants.zoom_ramp;
    const spans = [];
    for (const cue of [...studio.cues].filter((c) => c.zoom).sort((a, b) => a.start - b.start)) {
      const last = spans[spans.length - 1];
      if (last && cue.start <= last[1] + ramp) last[1] = Math.max(last[1], cue.end);
      else if (cue.end > cue.start) spans.push([cue.start, cue.end]);
    }
    montage.zoomSpans = spans;
  }
  return montage.zoomSpans;
}

function zoomAt(t) {
  const C = studio.constants;
  const ramp = (x) => Math.min(Math.max(x / C.zoom_ramp, 0), 1);
  let amount = 0;
  for (const [start, end] of zoomSpansNow()) amount += ramp(t - start) - ramp(t - end);
  return 1 + (C.zoom_scale - 1) * amount;
}

// --- Cadrage qui suit le visage (track_at de video.py) ------------------------

const followActive = () => montage.follow && studio.crop.enabled && montage.track.length > 1;

function trackPosition(t) {
  const points = montage.track;
  let position = points[0][1];
  for (let k = 0; k + 1 < points.length; k++) {
    const [t0, a] = points[k];
    const [t1, b] = points[k + 1];
    if (t1 > t0) position += (b - a) * Math.min(Math.max((t - t0) / (t1 - t0), 0), 1);
  }
  return position;
}

function renderFollowOption() {
  $("vs-follow-wrap").hidden = !(canCrop() && studio.crop.enabled);
  $("vs-follow").checked = montage.follow;
  $("vs-crop-pos-wrap").classList.toggle("dimmed", followActive());
  const hints = {
    loading: tr("Recherche du visage dans la vidéo…"),
    none: tr("Aucun visage trouvé : le cadrage choisi ci-dessus est gardé."),
    error: tr("Le visage n'a pas pu être suivi : le cadrage choisi ci-dessus est gardé."),
  };
  $("vs-follow-hint").textContent = (montage.follow && hints[montage.trackState])
    || tr("Le cadre se déplace tout seul pour garder la personne au centre.");
}

const trimKey = () => (montage.trim ? montage.trim.join("|") : "");

async function loadTrack() {
  const request = ++montage.trackRequest;
  montage.trackTrim = trimKey();
  montage.track = [];
  montage.trackState = "";
  if (!montage.follow || !studio.crop.enabled || !canCrop() || !state.jobId) {
    renderFollowOption();
    refreshMontagePreview();
    return;
  }
  montage.trackState = "loading";
  renderFollowOption();
  try {
    const data = await (await api(`/api/jobs/${state.jobId}/track`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cutsRequest()),
    })).json();
    if (request !== montage.trackRequest) return;
    montage.track = data.track || [];
    montage.trackState = montage.track.length ? "ok" : "none";
  } catch (error) {
    if (request !== montage.trackRequest) return;
    console.error(error);
    montage.trackState = "error";
  }
  renderFollowOption();
  refreshMontagePreview();
}

function refreshMontagePreview() {
  if (!studio.video) return;
  renderCropShade();
  renderSafeZones();
  renderLogo();
  hideExact();
  drawOverlay(true);
}

// --- Aperçu : zoom, barre de progression, logo --------------------------------

// Appelé à chaque image dessinée (drawOverlay de studio.js).
function drawMontage(t) {
  if (!studio.video) return;
  const following = followActive();
  if (following) renderCropShade(); // le cadre a pu bouger
  const frame = outputFrame();
  // Zoom : l'image de la vidéo est agrandie autour du centre de la partie gardée.
  const zoom = zoomAt(t);
  if (Math.abs(zoom - montage.zoomShown) > 0.0005 || following) {
    montage.zoomShown = zoom;
    const v = videoEl();
    v.style.transformOrigin = `${((frame.x + frame.width / 2) / studio.video.width) * 100}% 50%`;
    v.style.transform = zoom > 1.0005 ? `scale(${zoom.toFixed(4)})` : "";
  }
  const bar = $("sub-progress");
  if (!montage.progress) {
    bar.setAttribute("visibility", "hidden");
  } else {
    const total = outputDuration();
    const done = total > 0 ? Math.min(1, outputTime(t) / total) : 0;
    const height = Math.max(2, Math.round(frame.height * studio.constants.progress_height));
    for (const [name, value] of [["x", frame.x], ["y", 0], ["width", frame.width * done], ["height", height]]) {
      bar.setAttribute(name, value.toFixed(2));
    }
    bar.setAttribute("fill", studio.style.highlight_color);
    bar.removeAttribute("visibility");
  }
  if (following) renderLogo();
}

// Place du logo, comme dans _picture_graph (video.py).
function renderLogo() {
  const image = $("logo-image");
  if (!studio.video || !logoWanted() || !montage.logoRatio) {
    image.setAttribute("visibility", "hidden");
    return;
  }
  const frame = outputFrame();
  const width = Math.max(2, Math.round(frame.width * montage.logo.size));
  const height = width * montage.logoRatio;
  const margin = Math.round(frame.width * studio.constants.logo_margin);
  const left = montage.logo.corner[1] === "l" ? frame.x + margin : frame.x + frame.width - width - margin;
  const top = montage.logo.corner[0] === "t" ? margin : frame.height - height - margin;
  for (const [name, value] of [["x", left], ["y", top], ["width", width], ["height", height]]) image.setAttribute(name, value);
  const src = `/api/montage/logo?v=${montage.assets.logo.version}`;
  if (src !== montage.logoSrc) { // (pas à chaque image : l'image serait rechargée)
    montage.logoSrc = src;
    image.setAttribute("href", src);
  }
  image.setAttribute("opacity", montage.logo.opacity);
  image.removeAttribute("visibility");
}

function measureLogo() {
  montage.logoRatio = 0;
  if (!montage.assets.logo) {
    renderLogo();
    return;
  }
  const src = `/api/montage/logo?v=${montage.assets.logo.version}`;
  const current = () => montage.assets.logo && `/api/montage/logo?v=${montage.assets.logo.version}` === src;
  const probe = new Image();
  probe.onload = () => {
    if (!current()) return; // un autre logo a été choisi entre-temps
    montage.logoRatio = probe.naturalWidth ? probe.naturalHeight / probe.naturalWidth : 0;
    renderLogo();
  };
  probe.onerror = () => {
    if (!current()) return;
    montage.logoRatio = 0; // image illisible : pas de logo sur l'aperçu
    renderLogo();
  };
  probe.src = src;
}

// --- Musique de fond : jouée avec l'aperçu -------------------------------------

function syncMusic() {
  const audio = $("music-audio");
  const v = videoEl();
  const wanted = musicWanted() && studio.video && $("result-card").dataset.module === "subtitles";
  if (!wanted || v.paused || studio.broken) {
    audio.pause();
    return;
  }
  audio.volume = Math.min(1, Math.max(0, montage.music.volume));
  const length = audio.duration;
  if (Number.isFinite(length) && length > 0) {
    const target = outputTime(v.currentTime) % length;
    if (Math.abs(audio.currentTime - target) > 0.4) audio.currentTime = target;
  }
  if (audio.paused) audio.play().catch(() => {});
}

function loadMusicPreview() {
  const audio = $("music-audio");
  audio.pause();
  if (montage.assets.music) audio.src = `/api/montage/music?v=${montage.assets.music.version}`;
  else audio.removeAttribute("src");
}

// --- Réglages « Son et habillage » ----------------------------------------------

const percentText = (share) => tr("{percent} %", { percent: Math.round(share * 100) });

function renderMontageOptions() {
  $("vs-normalize").checked = montage.normalize;
  $("vs-denoise").checked = montage.denoise;
  $("vs-progress").checked = montage.progress;
  for (const kind of ["logo", "music"]) {
    const asset = montage.assets[kind];
    $(`vs-${kind}-name`).hidden = !asset;
    $(`vs-${kind}-name`).textContent = asset ? (asset.name || (kind === "logo" ? tr("Logo choisi") : tr("Musique choisie"))) : "";
    $(`vs-${kind}-remove`).hidden = !asset;
    $(`vs-${kind}-options`).hidden = !asset;
    $(`vs-${kind}-choose`).textContent = asset
      ? tr("Changer…") : (kind === "logo" ? tr("Choisir un logo…") : tr("Choisir une musique…"));
  }
  $("vs-logo").checked = montage.logo.enabled;
  setRadio("vs-logo-corner", montage.logo.corner);
  $("vs-logo-size").value = Math.round(montage.logo.size * 100);
  $("vs-logo-size-value").textContent = percentText(montage.logo.size);
  $("vs-logo-opacity").value = Math.round(montage.logo.opacity * 100);
  $("vs-logo-opacity-value").textContent = percentText(montage.logo.opacity);
  $("vs-music").checked = montage.music.enabled;
  $("vs-music-volume").value = Math.round(montage.music.volume * 100);
  $("vs-music-volume-value").textContent = percentText(montage.music.volume);
  $("vs-music-duck").checked = montage.music.duck;
  paintRanges();
}

function montageOptionsChanged() {
  montage.normalize = $("vs-normalize").checked;
  montage.denoise = $("vs-denoise").checked;
  montage.progress = $("vs-progress").checked;
  montage.logo = {
    enabled: $("vs-logo").checked,
    corner: radioValue("vs-logo-corner") || "tr",
    size: Number($("vs-logo-size").value) / 100,
    opacity: Number($("vs-logo-opacity").value) / 100,
  };
  montage.music = {
    enabled: $("vs-music").checked,
    volume: Number($("vs-music-volume").value) / 100,
    duck: $("vs-music-duck").checked,
  };
  saveMontagePrefs();
  renderMontageOptions();
  refreshMontagePreview();
  syncMusic();
}

function assetsChanged(assets) {
  montage.assets = { logo: assets.logo || null, music: assets.music || null };
  renderMontageOptions();
  measureLogo();
  loadMusicPreview();
  refreshMontagePreview();
}

async function loadAssets() {
  try {
    assetsChanged(await (await api("/api/montage")).json());
  } catch (error) {
    console.error(error);
  }
}

async function uploadAsset(kind, file) {
  if (!file) return;
  const button = $(`vs-${kind}-choose`);
  button.disabled = true;
  try {
    const response = await api(`/api/montage/${kind}?name=${encodeURIComponent(file.name)}`, { method: "PUT", body: file });
    montage[kind].enabled = true;
    saveMontagePrefs();
    assetsChanged(await response.json());
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
}

async function removeAsset(kind) {
  try {
    assetsChanged(await (await api(`/api/montage/${kind}`, { method: "DELETE" })).json());
  } catch (error) {
    showError(error.message);
  }
}

// --- Passages coupés à la main ---------------------------------------------------

const insideSpan = (t, spans) => spans.some(([start, end]) => t >= start && t < end);
const cueMiddle = (cue) => (cue.start + cue.end) / 2;
const cueIsCut = (cue) => insideSpan(cueMiddle(cue), montage.manual);
const cueOutsideTrim = (cue) => Boolean(montage.trim) && (cueMiddle(cue) < montage.trim[0] || cueMiddle(cue) >= montage.trim[1]);

// Retire ce sous-titre de la vidéo créée, ou l'y remet.
function toggleCueCut(index) {
  const cue = studio.cues[index];
  if (!cue) return;
  if (cueIsCut(cue)) { // remis : son moment est enlevé des passages coupés
    const kept = [];
    for (const [start, end] of montage.manual) {
      if (end <= cue.start || start >= cue.end) kept.push([start, end]);
      else {
        if (cue.start - start > 0.08) kept.push([start, cue.start]);
        if (end - cue.end > 0.08) kept.push([cue.end, end]);
      }
    }
    montage.manual = kept;
  } else {
    // Le petit silence avant le sous-titre suivant part avec lui : pas de saccade.
    const next = studio.cues[index + 1];
    const end = next && next.start - cue.end < 0.5 ? Math.max(cue.end, next.start) : cue.end;
    montage.manual = [...montage.manual, [cue.start, end]].sort((a, b) => a[0] - b[0]);
  }
  projectCutsChanged();
}

function projectCutsChanged() {
  saveMontagePrefs();
  hideExact();
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  renderTrimChip();
  loadCuts();
  // L'extrait a changé : le visage est suivi sur lui (une coupe à la main ne change rien au suivi).
  if (montage.follow && trimKey() !== montage.trackTrim) loadTrack();
}

// --- Meilleurs passages ----------------------------------------------------------

function renderTrimChip() {
  $("trim-chip").hidden = !montage.trim;
  if (montage.trim) {
    $("trim-chip-text").textContent = tr("Extrait : {start} → {end}",
      { start: formatClock(montage.trim[0]), end: formatClock(montage.trim[1]) });
  }
  const duration = studio.player ? studio.player.duration : 0;
  $("passages-btn").hidden = !studio.video || duration < 45;
}

function setTrim(trim) {
  montage.trim = trim;
  projectCutsChanged();
  if (trim) {
    videoEl().pause();
    let begin = trim[0]; // le premier moment gardé de l'extrait
    for (const [start, end] of montage.manual) if (begin >= start - 0.05 && begin < end) begin = end;
    seekTo(begin + 0.01);
    const first = studio.cues.findIndex((cue) => !cueOutsideTrim(cue));
    const item = first >= 0 ? $("cue-list").children[first] : null;
    if (item) item.scrollIntoView({ block: "start" });
  }
}

async function openPassages() {
  const list = $("passage-list");
  const empty = $("passages-empty");
  list.replaceChildren();
  empty.hidden = false;
  empty.textContent = tr("Recherche des meilleurs passages…");
  $("passages-all").hidden = !montage.trim;
  $("passages-dialog").showModal();
  const view = state.view;
  try {
    const data = await (await api(`/api/jobs/${state.jobId}/passages`)).json();
    if (!stillShowing(view)) return;
    if (!data.passages.length) {
      empty.textContent = tr("Aucun passage à proposer : la vidéo est trop courte, ou la parole trop rare.");
      return;
    }
    empty.hidden = true;
    list.replaceChildren(...data.passages.map((passage, k) => {
      const chosen = montage.trim && Math.abs(montage.trim[0] - passage.start) < 0.01 && Math.abs(montage.trim[1] - passage.end) < 0.01;
      const listen = el("button", { type: "button", class: "btn quiet small" }, tr("Écouter"));
      listen.addEventListener("click", () => {
        $("passages-dialog").close();
        seekTo(passage.start + 0.01);
        videoEl().play().catch(() => {});
      });
      const keep = el("button", { type: "button", class: `btn small ${chosen ? "raised" : "primary"}` },
        chosen ? tr("Passage gardé") : tr("Garder ce passage"));
      keep.addEventListener("click", () => {
        $("passages-dialog").close();
        setTrim([passage.start, passage.end]);
        showToast(tr("Seul ce passage sera dans la vidéo créée ({duration}).", { duration: formatDuration(passage.end - passage.start) }),
          tr("Annuler"), () => setTrim(null));
      });
      return el("li", { class: `passage${chosen ? " chosen" : ""}` },
        el("span", { class: "passage-rank mono" }, String(k + 1)),
        el("div", { class: "passage-main" },
          el("strong", {}, passage.title || tr("Passage {n}", { n: k + 1 })),
          el("span", { class: "hint mono" }, `${formatClock(passage.start)} → ${formatClock(passage.end)} · ${
            formatDuration(passage.end - passage.start)} · ${tr("note {score}/100", { score: passage.score })}`)),
        el("div", { class: "passage-actions" }, listen, keep));
    }));
  } catch (error) {
    if (stillShowing(view)) empty.textContent = error.message;
  }
}

// --- Texte de publication ----------------------------------------------------------

async function copyAndTell(text, done) {
  try {
    await copyText(text); // (app.js)
    showToast(done);
  } catch (error) {
    showError(error.message);
  }
}

async function openPublish() {
  const empty = $("publish-empty");
  $("publish-titles").replaceChildren();
  $("publish-description").value = "";
  $("publish-hashtags").value = "";
  empty.hidden = false;
  empty.textContent = tr("Préparation des propositions…");
  $("publish-dialog").showModal();
  const view = state.view;
  try {
    const data = await (await api(`/api/jobs/${state.jobId}/publish`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cutsRequest()),
    })).json();
    if (!stillShowing(view)) return;
    empty.hidden = Boolean(data.titles.length || data.description);
    empty.textContent = tr("Rien à proposer : la vidéo n'a pas assez de texte.");
    $("publish-titles-wrap").hidden = !data.titles.length;
    $("publish-titles").replaceChildren(...data.titles.map((title) => {
      const button = el("button", { type: "button", class: "publish-title", title: tr("Copier ce titre") }, title);
      button.addEventListener("click", () => copyAndTell(title, tr("Titre copié.")));
      return el("li", {}, button);
    }));
    $("publish-description").value = data.description;
    $("publish-hashtags").value = data.hashtags.join(" ");
  } catch (error) {
    if (stillShowing(view)) empty.textContent = error.message;
  }
}

// --- Traitement en série : toutes les vidéos de la file d'attente -------------------

const batchState = { running: false, items: [], timer: null, shown: false };

// Vidéos transcrites de la file d'attente, dont on peut créer la vidéo.
const batchReady = () => state.queue.filter((job) => job.status === "termine" && job.kind === "video" && job.word_count);

function renderBatchButton() {
  $("batch-btn").hidden = !studio.style || batchState.running || queueBusy() || !batchReady().length;
}

async function startBatch() {
  const count = batchReady().length;
  if (!count || !studio.style) return;
  const vertical = studio.crop.enabled ? ` ${tr("Les vidéos horizontales passent au format vertical.")}` : "";
  if (!(await askConfirm(trn(count, "Créer la vidéo de {n} fichier ?", "Créer les vidéos de {n} fichiers ?"),
    tr("Chaque vidéo de la file est créée avec le style et les réglages actuels du module Sous-titres (découpage, coupe des blancs, son, logo, musique…), puis enregistrée à côté du fichier d'origine. Un projet dont vous avez déjà corrigé les sous-titres garde ses corrections.")
      + vertical, tr("Créer les vidéos")))) return;
  prepareNotifications();
  const body = {
    style: studio.style,
    cutting: cuttingOptions(),
    hardware: Boolean(studio.hardware && studio.useHardware),
    ...montageBody(),
    crop: studio.crop.enabled ? { position: 0.5, follow: montage.follow } : null, // pas de cadrage propre à un projet
    cuts: studio.cutSettings,
  };
  try {
    const data = await (await api("/api/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })).json();
    batchState.shown = true;
    batchChanged(data);
  } catch (error) {
    showError(error.message);
  }
}

function batchChanged(data) {
  const wasRunning = batchState.running;
  batchState.running = data.running;
  batchState.items = data.items;
  renderBatch();
  renderBatchButton();
  clearTimeout(batchState.timer);
  if (data.running) batchState.timer = setTimeout(pollBatch, 1000);
  else if (wasRunning) {
    const done = data.items.filter((item) => item.status === "termine").length;
    if (done) notifyDone(tr("Vidéos créées"), trn(done, "{n} vidéo créée", "{n} vidéos créées"));
  }
}

async function pollBatch() {
  try {
    batchChanged(await (await api("/api/batch")).json());
  } catch (error) {
    console.error(error);
    batchState.timer = setTimeout(pollBatch, 3000);
  }
}

function renderBatch() {
  const items = batchState.items;
  $("batch-status").hidden = !batchState.shown || !items.length;
  if ($("batch-status").hidden) return;
  const done = items.filter((item) => item.status === "termine");
  const failed = items.filter((item) => item.status === "erreur");
  const current = items.find((item) => item.status === "en_cours");
  const finished = items.filter((item) => !["en_attente", "en_cours"].includes(item.status)).length;
  let text;
  if (batchState.running) {
    text = tr("Création des vidéos : {done} sur {total}", { done: Math.min(finished + 1, items.length), total: items.length });
    if (current) text += ` · ${current.name} · ${tr("{percent} %", { percent: Math.floor(current.progress * 100) })}`;
  } else {
    text = trn(done.length, "{n} vidéo créée", "{n} vidéos créées");
    if (done.some((item) => item.path)) text += ` ${tr("(à côté des fichiers d'origine)")}`;
    else if (done.length) text += ` ${tr("(ouvrez chaque projet pour l'enregistrer)")}`;
    if (failed.length) text += ` · ${trn(failed.length, "{n} erreur", "{n} erreurs")} : ${tr(failed[0].error)}`;
    if (items.some((item) => item.status === "annule")) text += ` · ${tr("Annulé")}`;
  }
  $("batch-text").textContent = text;
  const total = items.reduce((sum, item) => sum + (["termine", "erreur", "annule"].includes(item.status) ? 1 : item.progress), 0);
  $("batch-bar").style.width = `${(total / items.length) * 100}%`;
  $("batch-meter").hidden = !batchState.running;
  $("batch-cancel").textContent = batchState.running ? tr("Annuler") : tr("Fermer");
  const last = [...done].reverse().find((item) => item.path);
  $("batch-reveal").hidden = batchState.running || !last || !desktopApi();
  $("batch-reveal").onclick = () => desktopApi().reveal(last.path);
}

async function cancelBatch() {
  if (!batchState.running) { // série terminée : le bandeau est fermé
    batchState.shown = false;
    renderBatch();
    return;
  }
  await api("/api/batch/cancel", { method: "POST" }).catch((error) => showError(error.message));
}

// --- Nouvelle version ---------------------------------------------------------------

async function checkForUpdate() {
  try {
    const data = await (await api("/api/update")).json();
    if (!data.available) return;
    const link = $("update-link");
    link.href = data.url;
    link.textContent = tr("Nouvelle version {version} disponible : la télécharger", { version: data.latest });
    link.hidden = false;
  } catch (error) {
    console.error(error); // pas de connexion : rien n'est affiché
  }
}

// --- Mise en place --------------------------------------------------------------------

function initMontage() {
  loadMontagePrefs();
  renderMontageOptions();
  const inputs = ["vs-normalize", "vs-denoise", "vs-progress", "vs-logo", "vs-logo-size", "vs-logo-opacity",
    "vs-music", "vs-music-volume", "vs-music-duck"].map($);
  inputs.push(...document.querySelectorAll('input[name="vs-logo-corner"]'));
  for (const input of inputs) input.addEventListener("input", montageOptionsChanged);
  for (const kind of ["logo", "music"]) {
    $(`vs-${kind}-choose`).addEventListener("click", () => $(`vs-${kind}-input`).click());
    $(`vs-${kind}-input`).addEventListener("change", (event) => {
      const file = event.target.files[0];
      event.target.value = ""; // le même fichier pourra être choisi à nouveau
      uploadAsset(kind, file);
    });
    $(`vs-${kind}-remove`).addEventListener("click", () => removeAsset(kind));
  }
  $("vs-follow").addEventListener("change", () => {
    montage.follow = $("vs-follow").checked;
    saveMontagePrefs();
    loadTrack();
  });
  $("passages-btn").addEventListener("click", openPassages);
  $("passages-close").addEventListener("click", () => $("passages-dialog").close());
  $("passages-all").addEventListener("click", () => {
    $("passages-dialog").close();
    setTrim(null);
  });
  $("trim-clear").addEventListener("click", () => setTrim(null));
  $("publish-btn").addEventListener("click", openPublish);
  $("publish-close").addEventListener("click", () => $("publish-dialog").close());
  $("publish-copy").addEventListener("click", () => copyAndTell(
    [$("publish-description").value.trim(), $("publish-hashtags").value.trim()].filter(Boolean).join("\n\n"),
    tr("Description et mots-dièse copiés.")));
  $("publish-copy-tags").addEventListener("click", () => copyAndTell($("publish-hashtags").value.trim(), tr("Mots-dièse copiés.")));
  const v = videoEl();
  for (const type of ["play", "pause", "seeked", "ended"]) v.addEventListener(type, syncMusic);
  $("music-audio").addEventListener("loadedmetadata", syncMusic);
  $("batch-btn").addEventListener("click", startBatch);
  $("batch-cancel").addEventListener("click", cancelBatch);
  loadAssets();
  checkForUpdate();
  api("/api/batch").then((response) => response.json()).then((data) => { // une série déjà en route (page rechargée)
    batchState.shown = data.running;
    batchChanged(data);
  }).catch(() => {});
}

// Un projet vient d'être ouvert dans le studio (setupStudio de studio.js).
function setupMontage() {
  const saved = montage.projects[state.jobId] || {};
  const duration = studio.player ? studio.player.duration : 0;
  const valid = (span) => Array.isArray(span) && span.length === 2 && span.every((v) => typeof v === "number")
    && span[0] >= 0 && span[1] > span[0] && span[0] < duration;
  montage.manual = Array.isArray(saved.manual) ? saved.manual.filter(valid) : [];
  montage.trim = valid(saved.trim) ? saved.trim : null;
  montage.zoomSpans = null;
  renderTrimChip();
  renderMontageOptions();
  renderLogo();
  loadTrack();
}

function resetMontage() {
  montage.manual = [];
  montage.trim = null;
  montage.track = [];
  montage.trackState = "";
  montage.trackRequest += 1; // un suivi encore en route pour l'ancien projet sera ignoré
  montage.zoomSpans = null;
  montage.zoomShown = 1;
  const v = videoEl();
  v.style.transform = "";
  $("music-audio").pause();
  $("sub-progress").setAttribute("visibility", "hidden");
  $("logo-image").setAttribute("visibility", "hidden");
  $("trim-chip").hidden = true;
  for (const id of ["passages-dialog", "publish-dialog"]) if ($(id).open) $(id).close();
}
