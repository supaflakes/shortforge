"use strict";

// ---------------------------------------------------------------------------
// Sous-titres incrustés dans la vidéo : aperçu en direct, corrections, style
// et création de la vidéo finale.
//
// L'aperçu reproduit les calculs de subtitles.py (le fichier .ass que FFmpeg
// dessine sur la vidéo) : toute modification de l'un doit être reportée dans
// l'autre. Le bouton « Aperçu exact » montre l'image réellement calculée.
// ---------------------------------------------------------------------------

const VIDEO_PREFS_KEY = "auto-transcript-video";

const studio = {
  fonts: {}, // id → { name, file, line_height, widths }
  fontsLoaded: 0, // polices chargées par le navigateur (l'aperçu est redessiné à chaque fois)
  constants: null,
  presets: {},
  defaultStyle: null,
  style: null, // mêmes champs que SubtitleStyle (subtitles.py)
  styleVersion: 0, // change à chaque réglage : l'aperçu est redessiné
  cues: [], // [{ start, end, text, speaker, words: [{ start, end, text }] }]
  edited: false, // le texte a été corrigé à la main
  undo: [], // états précédents des sous-titres : [{ cues, edited }]
  redo: [], // états annulés, pour « Rétablir »
  video: null, // { width, height, duration, fps, playable } (fichiers vidéo seulement)
  player: null, // { duration, playable, kind: "video" | "audio" } : le lecteur, pour tout fichier
  broken: false, // fichier illisible par le navigateur
  virtualTime: 0, // position utilisée quand le fichier est illisible
  search: { query: "", matches: [], current: -1, timer: null, request: 0 }, // recherche dans le texte
  raf: null,
  drawnKey: "",
  listIndex: -1, // sous-titre surligné dans la liste
  listWord: null, // mot en couleur dans ce sous-titre
  timelineIndex: -1, // sous-titre surligné sur la frise
  recutTimer: null,
  renderTimer: null,
  cueRequest: 0,
  drag: null, // sous-titre déplacé à la souris : { startY, startPosition, height, moved }
  ignoreClick: false, // le clic qui termine un déplacement ne lance pas la lecture
  clickTimer: null,
  editing: -1, // sous-titre modifié directement sur la vidéo
};

const videoEl = () => $("video");

// ---------------------------------------------------------------------------
// Mesures (identiques à fonts.py et subtitles.py)
// ---------------------------------------------------------------------------

function textWidth(text, fontId) {
  const widths = studio.fonts[fontId].widths;
  let width = 0;
  for (const ch of text) width += widths[ch] ?? studio.constants.default_width;
  return width;
}

function shownText(text, style) {
  return style.uppercase ? text.toUpperCase() : text;
}

function cueWords(cue, style) {
  return cue.words.length ? cue.words.map((w) => shownText(w.text, style)) : [shownText(cue.text, style)];
}

function neededWidth(cue, style) {
  const C = studio.constants;
  const words = cueWords(cue, style);
  let width = textWidth(words.join(" "), style.font);
  if (style.highlight === "scale") {
    width += (C.highlight_scale - 1) * Math.max(...words.map((w) => textWidth(w, style.font)));
  }
  let border = style.box ? C.box_padding : style.outline;
  if (style.highlight === "box") border = Math.max(border, C.word_box_padding);
  return width + 2 * border;
}

function cueSize(cue, style) {
  const width = neededWidth(cue, style);
  return width <= 0 ? style.size : Math.min(style.size, style.usable_width / width);
}

const centiseconds = (seconds) => Math.round(Math.max(seconds, 0) * 100);

// Mot prononcé au temps t (-1 = aucun), comme les « moments » de build_ass.
function spokenWord(cue, t) {
  if (!cue.words.length) return -1;
  const now = t * 100;
  let active = 0;
  for (let i = 1; i < cue.words.length; i++) {
    if (centiseconds(cue.words[i].start) <= now) active = i;
  }
  return active;
}

// Mot mis en couleur (et agrandi) dans la vidéo (-1 = aucun).
function activeWord(cue, style, t) {
  return style.highlight === "color" || style.highlight === "scale" ? spokenWord(cue, t) : -1;
}

// Durée de l'animation d'apparition : le surligneur n'apparaît qu'après (intro_ms).
function introMs(style) {
  const C = studio.constants;
  return { pop: 2 * C.pop_step_ms, fade: C.fade_ms }[style.animation] || 0;
}

// Rectangle du surligneur derrière le mot n° index (word_box de subtitles.py).
function wordBox(words, index, style, em, cx, cy) {
  const C = studio.constants;
  const font = studio.fonts[style.font];
  let left = cx - (textWidth(words.join(" "), style.font) * em) / 2;
  if (index) left += textWidth(words.slice(0, index).join(" ") + " ", style.font) * em;
  const right = left + textWidth(words[index], style.font) * em;
  const baseline = cy - (em * font.line_height) / 2 + em * font.ascent;
  const pad = C.word_box_padding * em;
  const side = Math.min(C.word_box_padding, C.word_box_space_share * textWidth(" ", style.font)) * em;
  return [left - side, baseline - em * font.cap_height - pad, right + side, baseline + pad];
}

function popScale(elapsedMs) {
  const [a, b, c] = studio.constants.pop_scales;
  const step = studio.constants.pop_step_ms;
  if (elapsedMs >= 2 * step) return c;
  if (elapsedMs >= step) return b + ((c - b) * (elapsedMs - step)) / step;
  return a + ((b - a) * Math.max(elapsedMs, 0)) / step;
}

function hexToRgba(hex, opacity) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${opacity})`;
}

// Contour autour des lettres, pour les vignettes des styles prêts à l'emploi.
function outlineShadow(px, color) {
  if (px <= 0) return "none";
  const shadows = [];
  for (let k = 0; k < 16; k++) {
    const angle = (2 * Math.PI * k) / 16;
    shadows.push(`${(px * Math.cos(angle)).toFixed(2)}px ${(px * Math.sin(angle)).toFixed(2)}px 0 ${color}`);
  }
  return shadows.join(", ");
}

// ---------------------------------------------------------------------------
// Aperçu en direct
// ---------------------------------------------------------------------------

function currentTime() {
  return studio.broken ? studio.virtualTime : videoEl().currentTime || 0;
}

function findCue(t) {
  const cues = studio.cues;
  let low = 0;
  let high = cues.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (cues[mid].start <= t) low = mid + 1;
    else high = mid - 1;
  }
  const i = high;
  return i >= 0 && t < cues[i].end ? i : -1;
}

const SVG_NS = "http://www.w3.org/2000/svg";

// Dessine le sous-titre en SVG, dans les coordonnées de la vidéo (en pixels),
// comme libass : texte centré sur le point (cx, cy), contour arrondi autour
// des lettres, ombre = copie décalée du texte avec son contour, fond = un
// rectangle autour de la ligne entière.
// `active` : mot mis en couleur ; `spoken` : mot prononcé (avec « mots un par
// un », les suivants sont cachés mais gardent leur place) ; `boxed` : mot sur
// le surligneur, sans contour ni ombre (-1 = aucun).
function fillText(textEl, words, active, spoken, boxed, em, style, shadow) {
  const C = studio.constants;
  textEl.replaceChildren();
  words.forEach((word, i) => {
    const tspan = document.createElementNS(SVG_NS, "tspan");
    tspan.textContent = word + (i + 1 < words.length ? " " : "");
    if (i === active) {
      if (!shadow) tspan.setAttribute("fill", style.highlight_color);
      if (style.highlight === "scale") tspan.setAttribute("font-size", (em * C.highlight_scale).toFixed(2));
    }
    if (style.reveal && spoken >= 0 && i > spoken) tspan.setAttribute("visibility", "hidden");
    if (i === boxed) tspan.setAttribute(shadow ? "visibility" : "stroke", shadow ? "hidden" : "none");
    textEl.append(tspan);
  });
}

function drawOverlay(force = false) {
  if (!studio.video || !studio.style) return;
  const group = $("sub-group");
  const t = currentTime();
  const index = findCue(t);
  highlightCueInList(index, t);
  if (index < 0) {
    group.setAttribute("visibility", "hidden");
    studio.drawnKey = "";
    return;
  }
  const style = studio.style;
  const C = studio.constants;
  const font = studio.fonts[style.font];
  const cue = studio.cues[index];
  const { width: W, height: H } = studio.video;
  const em = cueSize(cue, style) * W; // taille de police en pixels de la vidéo
  const fs = em * font.line_height; // hauteur de ligne de libass
  const cx = W / 2;
  const cy = H * (1 - style.position);
  const spoken = spokenWord(cue, t);
  const active = activeWord(cue, style, t);
  const elapsed = (t - cue.start) * 1000;
  const boxed = style.highlight === "box" && spoken >= 0 && elapsed >= introMs(style);
  const key = `${index}|${spoken}|${boxed}|${studio.styleVersion}|${studio.fontsLoaded}`;

  if (force || key !== studio.drawnKey) {
    studio.drawnKey = key;
    const words = cueWords(cue, style);
    const baseline = cy - fs / 2 + font.ascent * em;
    const text = $("sub-text");
    const shadowText = $("sub-shadow-text");
    for (const node of [text, shadowText]) {
      node.setAttribute("x", cx);
      node.setAttribute("y", baseline.toFixed(2));
      node.setAttribute("font-family", `AT-${style.font}`);
      node.setAttribute("font-size", em.toFixed(2));
    }
    const boxedWord = boxed ? spoken : -1;
    fillText(text, words, active, spoken, boxedWord, em, style, false);
    text.setAttribute("fill", cueColor(cue, style));

    // Surligneur : fond arrondi derrière le mot prononcé.
    const wordBoxEl = $("sub-word-box");
    if (boxed) {
      const [x0, y0, x1, y1] = wordBox(words, spoken, style, em, cx, cy);
      const radius = Math.min(C.word_box_radius * em, (x1 - x0) / 2, (y1 - y0) / 2);
      for (const [name, value] of [["x", x0], ["y", y0], ["width", x1 - x0], ["height", y1 - y0], ["rx", radius], ["ry", radius]]) {
        wordBoxEl.setAttribute(name, value.toFixed(2));
      }
      wordBoxEl.setAttribute("fill", style.highlight_color);
      wordBoxEl.removeAttribute("visibility");
    } else {
      wordBoxEl.setAttribute("visibility", "hidden");
    }

    const box = $("sub-box");
    const shadowGroup = $("sub-shadow");
    if (style.box) {
      const pad = C.box_padding * em;
      const width = text.getComputedTextLength();
      box.setAttribute("x", (cx - width / 2 - pad).toFixed(2));
      box.setAttribute("y", (cy - fs / 2 - pad).toFixed(2));
      box.setAttribute("width", (width + 2 * pad).toFixed(2));
      box.setAttribute("height", (fs + 2 * pad).toFixed(2));
      box.setAttribute("fill", style.box_color);
      box.setAttribute("fill-opacity", style.box_opacity);
      box.removeAttribute("visibility");
      text.setAttribute("stroke", "none");
      shadowGroup.setAttribute("visibility", "hidden");
    } else {
      box.setAttribute("visibility", "hidden");
      const outline = style.outline * em;
      for (const [node, color] of [[text, style.outline_color], [shadowText, "#000"]]) {
        node.setAttribute("stroke", outline > 0 ? color : "none");
        node.setAttribute("stroke-width", (2 * outline).toFixed(2));
      }
      if (style.shadow) {
        fillText(shadowText, words, active, spoken, boxedWord, em, style, true);
        shadowText.setAttribute("fill", "#000");
        const offset = C.shadow_offset * em;
        shadowGroup.setAttribute("transform", `translate(${offset.toFixed(2)} ${offset.toFixed(2)})`);
        shadowGroup.setAttribute("opacity", ((255 - C.shadow_alpha) / 255).toFixed(3));
        shadowGroup.removeAttribute("visibility");
      } else {
        shadowGroup.setAttribute("visibility", "hidden");
      }
    }
    group.removeAttribute("visibility");
  }

  const pop = style.animation === "pop" ? popScale(elapsed) : 1;
  group.setAttribute("transform", `translate(${cx} ${cy}) scale(${pop.toFixed(3)}) translate(${-cx} ${-cy})`);
  group.setAttribute("opacity", style.animation === "fade" ? Math.min(1, Math.max(0, elapsed / C.fade_ms)).toFixed(3) : "1");
}

function loop() {
  drawOverlay();
  updateTimeUi();
  if (!videoEl().paused) studio.raf = requestAnimationFrame(loop);
}

function formatClock(seconds) {
  seconds = Math.max(0, seconds);
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function formatCueTime(seconds) {
  const m = Math.floor(seconds / 60);
  const s = (seconds % 60).toFixed(1).padStart(4, "0").replace(".", ",");
  return `${m}:${s}`;
}

function updateTimeUi() {
  const duration = studio.player ? studio.player.duration : 0;
  const t = currentTime();
  const percent = duration > 0 ? Math.min(100, (t / duration) * 100) : 0;
  $("time").textContent = `${formatClock(t)} / ${formatClock(duration)}`;
  if (document.activeElement !== $("seek") && duration > 0) $("seek").value = Math.round((t / duration) * 1000);
  $("playhead").style.left = `${percent}%`;
  $("wave-played").style.clipPath = `inset(0 ${(100 - percent).toFixed(2)}% 0 0)`; // partie déjà lue
  $("play-icon").setAttribute("d", videoEl().paused ? "M8 5v14l11-7z" : "M6 5h4v14H6zM14 5h4v14h-4z");
}

function seekTo(t) {
  hideExact();
  const duration = studio.player ? studio.player.duration : 0;
  t = Math.max(0, Math.min(t, duration));
  if (studio.broken) studio.virtualTime = t;
  else videoEl().currentTime = t;
  drawOverlay(true);
  updateTimeUi();
}

function togglePlay() {
  if (studio.broken) return;
  hideExact();
  const v = videoEl();
  if (v.paused) v.play().catch(() => {});
  else v.pause();
}

// ---------------------------------------------------------------------------
// Forme d'onde : le volume du son, dessiné dans la frise (calculé par le serveur,
// 1 200 tranches). Deux dessins identiques : gris, et en couleur pour la partie
// déjà lue (découpée par clip-path, mise à jour avec la position de lecture).
// ---------------------------------------------------------------------------

function drawWave() {
  const timeline = $("timeline");
  const peaks = state.result && state.result.peaks ? state.result.peaks : [];
  const width = Math.round(timeline.clientWidth);
  const height = Math.round(timeline.clientHeight);
  const ratio = window.devicePixelRatio || 1;
  const colors = getComputedStyle(document.documentElement);
  for (const [id, color] of [["wave", colors.getPropertyValue("--wave")], ["wave-played", colors.getPropertyValue("--wave-played")]]) {
    const canvas = $(id);
    canvas.width = Math.max(1, Math.round(width * ratio));
    canvas.height = Math.max(1, Math.round(height * ratio));
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (!peaks.length || width < 4 || !studio.player) continue;
    ctx.fillStyle = color.trim() || "#888";
    const bar = 2;
    const gap = 1;
    const columns = Math.floor(width / (bar + gap));
    const top = 9; // place pour les points orange en haut et les sous-titres en bas
    const available = Math.max(2, height - 2 * top);
    for (let c = 0; c < columns; c++) {
      const first = Math.floor((c / columns) * peaks.length);
      const last = Math.max(first + 1, Math.floor(((c + 1) / columns) * peaks.length));
      let value = 0;
      for (let i = first; i < last; i++) value = Math.max(value, peaks[i]);
      const h = Math.max(1.5, (value / 100) * available);
      ctx.fillRect(c * (bar + gap), (height - h) / 2, bar, h);
    }
  }
}

// ---------------------------------------------------------------------------
// Sur la vidéo : double-clic sur le sous-titre pour le modifier, glisser pour
// changer sa hauteur à l'écran. Un clic ailleurs lance ou arrête la lecture.
// ---------------------------------------------------------------------------

// Le pointeur est-il sur le sous-titre affiché (à quelques pixels près) ?
function onSubtitle(event) {
  if (!studio.style || $("sub-group").getAttribute("visibility") === "hidden") return false;
  const r = $(studio.style.box ? "sub-box" : "sub-text").getBoundingClientRect();
  const margin = 8;
  return event.clientX >= r.left - margin && event.clientX <= r.right + margin
    && event.clientY >= r.top - margin && event.clientY <= r.bottom + margin;
}

function onOverlayPointerDown(event) {
  if (event.button !== 0 || !onSubtitle(event)) return;
  studio.drag = {
    startY: event.clientY,
    startPosition: studio.style.position,
    height: $("player").getBoundingClientRect().height,
    moved: false,
  };
  $("overlay").setPointerCapture(event.pointerId);
}

function onOverlayPointerMove(event) {
  const overlay = $("overlay");
  const drag = studio.drag;
  if (!drag) {
    const over = onSubtitle(event);
    if (over !== overlay.classList.contains("on-subtitle")) { // seulement quand ça change : l'infobulle reste stable
      overlay.classList.toggle("on-subtitle", over);
      overlay.title = over ? "Double-clic : modifier le texte · Glisser : changer la hauteur" : "";
    }
    return;
  }
  if (!drag.moved && Math.abs(event.clientY - drag.startY) < 4) return; // simple clic
  drag.moved = true;
  overlay.classList.add("dragging");
  // Même pas que le curseur « Hauteur à l'écran » : 1 %, de 5 à 95 %.
  const percent = Math.round((drag.startPosition - (event.clientY - drag.startY) / drag.height) * 100);
  const position = Math.min(95, Math.max(5, percent)) / 100;
  if (position !== studio.style.position) {
    const style = { ...studio.style, position };
    writeStyleControls(style);
    setStyle(style);
  }
}

function onOverlayPointerUp() {
  if (!studio.drag) return;
  studio.ignoreClick = studio.drag.moved;
  studio.drag = null;
  $("overlay").classList.remove("dragging");
}

function onOverlayClick(event) {
  if (studio.ignoreClick) {
    studio.ignoreClick = false;
    return;
  }
  clearTimeout(studio.clickTimer);
  if (!onSubtitle(event)) {
    togglePlay();
    return;
  }
  // Sur le sous-titre, on attend de savoir si c'est un double-clic.
  studio.clickTimer = setTimeout(togglePlay, 250);
}

function onOverlayDoubleClick(event) {
  if (!onSubtitle(event)) return;
  clearTimeout(studio.clickTimer);
  openSubtitleEditor();
}

// Champ de texte posé sur le sous-titre, à la même taille, dans la même police.
function openSubtitleEditor() {
  const index = findCue(currentTime());
  if (index < 0) return;
  videoEl().pause();
  hideExact();
  const cue = studio.cues[index];
  const style = studio.style;
  const player = $("player").getBoundingClientRect();
  const em = cueSize(cue, style) * player.width; // taille du texte à l'écran
  const height = Math.max(36, em * 1.5);
  const input = $("sub-editor");
  input.value = cue.text;
  input.style.fontFamily = `"AT-${style.font}", var(--font)`;
  input.style.fontSize = `${Math.max(14, em).toFixed(1)}px`;
  input.style.height = `${height.toFixed(1)}px`;
  input.style.top = `${(player.height * (1 - style.position) - height / 2).toFixed(1)}px`;
  studio.editing = index;
  $("sub-svg").style.visibility = "hidden"; // le champ prend la place du sous-titre
  input.hidden = false;
  input.focus();
  input.select();
}

function closeSubtitleEditor(save) {
  const input = $("sub-editor");
  if (input.hidden) return;
  input.hidden = true; // d'abord : le champ perd alors le focus, ce qui rappelle cette fonction pour rien
  $("sub-svg").style.visibility = "";
  const cue = studio.cues[studio.editing];
  const index = studio.editing;
  studio.editing = -1;
  const text = input.value.trim();
  if (!save || !cue || text === cue.text) return;
  const ids = cueWordIds(cue);
  pushUndo();
  if (text) setCueText(cue, text);
  else studio.cues.splice(index, 1); // texte vidé : sous-titre supprimé, comme dans la liste
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  reviewCueEdited(ids);
  markEdited();
}

// ---------------------------------------------------------------------------
// Aperçu exact (image calculée par FFmpeg)
// ---------------------------------------------------------------------------

function hideExact() {
  $("exact-img").hidden = true;
  $("exact-label").hidden = true;
  $("player-note").hidden = !studio.broken;
}

async function showExact() {
  const button = $("exact-btn");
  button.disabled = true;
  videoEl().pause();
  try {
    const response = await api(`/api/jobs/${state.jobId}/frame`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cues: studio.cues, style: studio.style, time: currentTime() }),
    });
    const url = URL.createObjectURL(await response.blob());
    const img = $("exact-img");
    img.onload = () => URL.revokeObjectURL(url);
    img.src = url;
    img.hidden = false;
    $("exact-label").hidden = false;
    $("player-note").hidden = true;
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Style
// ---------------------------------------------------------------------------

function readStyleControls() {
  const style = { ...studio.style };
  style.font = $("vs-font").value;
  style.by_speaker = $("vs-by-speaker").checked;
  style.speaker_colors = [...(studio.style.speaker_colors || [])];
  for (const input of document.querySelectorAll("#vs-speaker-colors input[type=color]")) {
    style.speaker_colors[Number(input.dataset.speaker)] = input.value;
  }
  style.highlight = radioValue("vs-highlight");
  style.size = Number($("vs-size").value) / 100;
  style.position = Number($("vs-pos").value) / 100;
  style.color = $("vs-color").value;
  style.highlight_color = $("vs-highlight-color").value;
  style.outline_color = $("vs-outline-color").value;
  style.box_color = $("vs-box-color").value;
  style.outline = Number($("vs-outline").value) / 100;
  style.animation = radioValue("vs-animation");
  style.reveal = $("vs-reveal").checked;
  style.uppercase = $("vs-upper").checked;
  style.shadow = $("vs-shadow").checked;
  style.box = $("vs-box").checked;
  return style;
}

function writeStyleControls(style) {
  $("vs-font").value = style.font;
  setRadio("vs-highlight", style.highlight);
  $("vs-size").value = style.size * 100;
  $("vs-pos").value = Math.round(style.position * 100);
  $("vs-color").value = style.color.toLowerCase();
  $("vs-highlight-color").value = style.highlight_color.toLowerCase();
  $("vs-outline-color").value = style.outline_color.toLowerCase();
  $("vs-box-color").value = style.box_color.toLowerCase();
  $("vs-outline").value = Math.round(style.outline * 100);
  setRadio("vs-animation", style.animation);
  $("vs-reveal").checked = style.reveal;
  $("vs-upper").checked = style.uppercase;
  $("vs-shadow").checked = style.shadow;
  $("vs-box").checked = style.box;
  $("vs-by-speaker").checked = Boolean(style.by_speaker);
  for (const input of document.querySelectorAll("#vs-speaker-colors input[type=color]")) {
    const color = (style.speaker_colors || [])[Number(input.dataset.speaker)];
    if (color) input.value = color.toLowerCase();
  }
  updateStyleLabels();
  paintRanges();
}

// Couleur du texte d'un sous-titre : celle de la personne qui parle, si demandé
// (cue_color de subtitles.py).
function cueColor(cue, style) {
  if (style.by_speaker && cue.speaker !== null && cue.speaker !== undefined && style.speaker_colors) {
    return style.speaker_colors[cue.speaker % style.speaker_colors.length];
  }
  return style.color;
}

// Onglet Style : une pastille de couleur par personne (quand les personnes sont distinguées).
function renderSpeakerColorControls() {
  const wrap = $("vs-speakers-wrap");
  const box = $("vs-speaker-colors");
  const speakers = state.result && state.result.has_speakers ? state.result.speakers : [];
  wrap.hidden = !speakers.length || !studio.video;
  box.replaceChildren(...speakers.map((speaker) => {
    const input = el("input", { type: "color", "data-speaker": String(speaker), "aria-label": `Couleur de ${speakerName(speaker)}` });
    input.value = ((studio.style.speaker_colors || [])[speaker % 8] || "#ffffff").toLowerCase();
    input.addEventListener("input", () => setStyle(readStyleControls()));
    return el("label", { class: "color-chip" }, input, el("span", { class: "vs-speaker-label", "data-speaker": String(speaker) }, speakerName(speaker)));
  }));
  box.hidden = !$("vs-by-speaker").checked;
}

// Les noms des personnes ont changé (app.js) : étiquettes mises à jour sur place.
function speakerNamesChanged() {
  for (const node of document.querySelectorAll(".vs-speaker-label[data-speaker], .cue-who[data-speaker]")) {
    node.textContent = speakerName(Number(node.dataset.speaker));
  }
  for (const node of document.querySelectorAll(".cue-speaker[data-speaker], .timeline-cues span[data-speaker]")) {
    node.title = speakerName(Number(node.dataset.speaker));
  }
}

function updateStyleLabels() {
  const style = studio.style;
  $("vs-size-value").textContent = formatNumber(style.size * 100); // 0,07 × 100 vaut 7,000000000000001 en JavaScript
  $("vs-pos-value").textContent = Math.round(style.position * 100);
  $("vs-outline-value").textContent = Math.round(style.outline * 100);
  $("vs-outline-wrap").hidden = style.box;
  $("vs-outline-color-wrap").hidden = style.box;
  $("vs-shadow-wrap").hidden = style.box;
  $("vs-box-color-wrap").hidden = !style.box;
  $("vs-highlight-color").parentElement.hidden = style.highlight === "none";
  $("vs-speaker-colors").hidden = !style.by_speaker;
  $("vs-font").style.fontFamily = `"AT-${style.font}", var(--font)`;
}

// Réglages qui changent la largeur du texte, donc le découpage.
const WIDTH_FIELDS = ["font", "size", "uppercase", "highlight", "outline", "box"];

function setStyle(style) {
  const previous = studio.style;
  studio.style = style;
  studio.styleVersion += 1;
  updateStyleLabels();
  updatePresetSelection();
  saveVideoPrefs();
  hideExact();
  drawOverlay(true);
  updateShrinkNotice();
  const widthChanged = previous && WIDTH_FIELDS.some((f) => previous[f] !== style[f]);
  if (widthChanged && !studio.edited && studio.video) {
    clearTimeout(studio.recutTimer);
    studio.recutTimer = setTimeout(() => makeCues(), 350);
  }
}

function updateShrinkNotice() {
  const notice = $("shrink-notice");
  if (!studio.style || !studio.cues.length) {
    notice.hidden = true;
    return;
  }
  const shrunk = studio.cues.filter((c) => cueSize(c, studio.style) < studio.style.size - 1e-9).length;
  notice.hidden = shrunk === 0;
  notice.textContent = shrunk === 1
    ? "1 sous-titre est affiché un peu plus petit pour tenir dans l'image."
    : `${shrunk} sous-titres sont affichés un peu plus petits pour tenir dans l'image.`;
  if (shrunk && studio.edited) notice.textContent += " Pour les recouper : onglet « Découpage » › « Recréer les sous-titres ».";
}

function renderPresets() {
  const box = $("presets");
  box.replaceChildren();
  for (const [id, preset] of Object.entries(studio.presets)) {
    const sample = el("span", { class: "preset-sample" }, preset.uppercase ? "LE" : "Le");
    sample.style.fontFamily = `"AT-${preset.font}", sans-serif`;
    sample.style.color = preset.color;
    if (preset.box) {
      sample.style.background = hexToRgba(preset.box_color, preset.box_opacity);
      sample.style.padding = "0 4px";
    } else {
      sample.style.textShadow = outlineShadow(Math.max(1.5, preset.outline * 18), preset.outline_color);
    }
    const accent = el("span", { class: "preset-sample" }, preset.uppercase ? " MOT" : " mot");
    accent.style.cssText = sample.style.cssText;
    if (preset.highlight === "box") { // surligneur : fond de couleur derrière le mot
      accent.textContent = accent.textContent.trim();
      accent.style.marginLeft = "0.25em";
      accent.style.padding = "0 3px";
      accent.style.borderRadius = "4px";
      accent.style.background = preset.highlight_color;
    } else if (preset.highlight !== "none") {
      accent.style.color = preset.highlight_color;
    }
    const button = el("button", { class: "preset", type: "button", "data-preset": id, "aria-pressed": "false",
      title: `Style « ${preset.name} »` },
      el("span", { class: "preset-preview" }, el("span", {}, sample, accent)), el("span", {}, preset.name));
    button.addEventListener("click", () => {
      const { name, ...fields } = preset;
      const style = { ...studio.style, ...fields };
      writeStyleControls(style);
      setStyle(style);
    });
    box.append(button);
  }
  updatePresetSelection();
}

// Entoure le style prêt à l'emploi qui correspond exactement aux réglages.
function updatePresetSelection() {
  const style = studio.style;
  for (const button of document.querySelectorAll(".preset")) {
    const { name, ...fields } = studio.presets[button.dataset.preset] || {};
    const same = Boolean(style) && Object.entries(fields).every(([key, value]) =>
      String(style[key]).toLowerCase() === String(value).toLowerCase());
    button.setAttribute("aria-pressed", String(same));
  }
}

// ---------------------------------------------------------------------------
// Découpage et corrections
// ---------------------------------------------------------------------------

function cuttingOptions() {
  return {
    words_per_subtitle: Number($("vc-wps").value),
    remove_punctuation: $("vc-punct").checked,
    split_on_sentences: $("vc-sentences").checked,
    pause_split: Number($("vc-pause").value),
  };
}

async function makeCues() {
  if (!state.jobId || !studio.video) return;
  const request = ++studio.cueRequest;
  try {
    const response = await api(`/api/jobs/${state.jobId}/cues`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...cuttingOptions(), style: studio.style }),
    });
    const data = await response.json();
    if (request !== studio.cueRequest) return; // une demande plus récente est en cours
    if (studio.edited) pushUndo(); // un nouveau découpage remplace des corrections : on pourra revenir
    studio.cues = data.cues;
    studio.edited = false;
    renderCueList();
    drawOverlay(true);
    updateShrinkNotice();
  } catch (error) {
    showError(error.message);
  }
}

function markEdited() {
  studio.edited = true;
  studio.listWord = null; // le texte affiché dans la liste a pu changer
  hideExact();
  renderTimeline();
  drawOverlay(true);
  updateShrinkNotice();
}

// ---------------------------------------------------------------------------
// Annuler / rétablir : chaque modification des sous-titres (texte, horaires,
// couper, fusionner, supprimer, correction d'un mot, nouveau découpage) est
// précédée d'une copie de l'état, que l'on peut rappeler.
// ---------------------------------------------------------------------------

const UNDO_LIMIT = 100;

function snapshot() {
  return { cues: structuredClone(studio.cues), edited: studio.edited };
}

function pushUndo() {
  studio.undo.push(snapshot());
  if (studio.undo.length > UNDO_LIMIT) studio.undo.shift();
  studio.redo = [];
  updateUndoButtons();
}

function restoreSnapshot(saved) {
  studio.cues = saved.cues;
  studio.edited = saved.edited;
  studio.listWord = null;
  closeSubtitleEditor(false);
  hideExact();
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  refreshCueMarks();
  drawOverlay(true);
  updateShrinkNotice();
  updateUndoButtons();
}

function undoEdit() {
  if (!studio.undo.length) return;
  studio.redo.push(snapshot());
  restoreSnapshot(studio.undo.pop());
}

function redoEdit() {
  if (!studio.redo.length) return;
  studio.undo.push(snapshot());
  restoreSnapshot(studio.redo.pop());
}

function updateUndoButtons() {
  $("undo-btn").disabled = !studio.undo.length;
  $("redo-btn").disabled = !studio.redo.length;
}

// ---------------------------------------------------------------------------
// Recherche dans le texte (serveur : review.search). Chaque passage trouvé est
// affiché avec son horaire ; cliquer dessus (ou Entrée) va à ce moment.
// ---------------------------------------------------------------------------

function openSearch() {
  if (!state.jobId) return;
  $("search-box").hidden = false;
  $("search-input").focus();
  $("search-input").select();
}

function closeSearch() {
  $("search-box").hidden = true;
  for (const item of $("cue-list").querySelectorAll(".cue.found")) item.classList.remove("found");
}

function searchChanged() {
  clearTimeout(studio.search.timer);
  studio.search.timer = setTimeout(runSearch, 200);
}

async function runSearch() {
  const query = $("search-input").value.trim();
  const request = ++studio.search.request;
  if (!query || !state.jobId) {
    studio.search = { ...studio.search, query: "", matches: [], current: -1 };
    renderSearchResults();
    return;
  }
  try {
    const data = await (await api(`/api/jobs/${state.jobId}/search?q=${encodeURIComponent(query)}`)).json();
    if (request !== studio.search.request) return; // une recherche plus récente est en cours
    studio.search = { ...studio.search, query, matches: data.matches, current: data.matches.length ? 0 : -1 };
    renderSearchResults();
  } catch (error) {
    showError(error.message);
  }
}

function renderSearchResults() {
  const { query, matches, current } = studio.search;
  const list = $("search-results");
  $("search-count").textContent = matches.length ? `${current + 1} / ${matches.length}` : "";
  $("search-prev").disabled = $("search-next").disabled = matches.length < 2;
  if (!query) {
    list.replaceChildren();
    return;
  }
  if (!matches.length) {
    list.replaceChildren(el("li", { class: "search-none" }, "Aucun passage ne correspond."));
    return;
  }
  list.replaceChildren(...matches.map((match, i) => {
    const item = el("li", { class: `search-hit${i === current ? " current" : ""}`, "data-index": String(i) },
      el("span", { class: "mono" }, formatCueTime(match.start)),
      el("span", {}, match.before ? `… ${match.before} ` : "", el("mark", {}, match.text), match.after ? ` ${match.after} …` : ""));
    item.addEventListener("click", () => goToMatch(i));
    return item;
  }));
  const shown = list.children[current];
  if (shown) shown.scrollIntoView({ block: "nearest" });
}

function goToMatch(index) {
  const { matches } = studio.search;
  if (!matches.length) return;
  studio.search.current = ((index % matches.length) + matches.length) % matches.length;
  const match = matches[studio.search.current];
  renderSearchResults();
  if (studio.player) {
    videoEl().pause();
    seekTo(match.start + 0.01);
  }
  if (!studio.video) return;
  for (const item of $("cue-list").querySelectorAll(".cue.found")) item.classList.remove("found");
  const cueIndex = findCueByWordId(match.ids[0]);
  if (cueIndex >= 0) {
    scrollCueIntoView(cueIndex);
    $("cue-list").children[cueIndex].classList.add("found");
  }
}

function findCueByWordId(id) {
  return studio.cues.findIndex((cue) => cue.words.some((w) => w.id === id));
}

// Nouveau texte d'un sous-titre : les mots gardent leur minutage s'ils sont
// aussi nombreux, sinon le temps est réparti selon la longueur des mots.
function setCueText(cue, text) {
  const tokens = text.trim().split(/\s+/).filter(Boolean);
  if (tokens.length === cue.words.length) {
    tokens.forEach((token, i) => { cue.words[i].text = token; });
  } else {
    const total = tokens.reduce((sum, t) => sum + t.length + 1, 0);
    let t = cue.start;
    cue.words = tokens.map((token) => {
      const length = ((token.length + 1) / total) * (cue.end - cue.start);
      const word = { start: t, end: t + length, text: token };
      t += length;
      return word;
    });
  }
  cue.text = tokens.join(" ");
}

function setCueTimes(index, start, end) {
  const cue = studio.cues[index];
  const previous = studio.cues[index - 1];
  const next = studio.cues[index + 1];
  start = Math.max(start, previous ? previous.end : 0);
  end = Math.min(end, next ? next.start : studio.player.duration);
  if (!(end - start >= 0.1)) return false;
  const ratio = (end - start) / (cue.end - cue.start || 1);
  for (const w of cue.words) {
    w.start = start + (w.start - cue.start) * ratio;
    w.end = start + (w.end - cue.start) * ratio;
  }
  cue.start = start;
  cue.end = end;
  return true;
}

function splitCue(index) {
  const cue = studio.cues[index];
  if (cue.words.length < 2) return;
  const k = Math.ceil(cue.words.length / 2);
  const middle = cue.words[k].start;
  const second = { start: middle, end: cue.end, words: cue.words.slice(k), speaker: cue.speaker };
  cue.words = cue.words.slice(0, k);
  cue.end = middle;
  for (const part of [cue, second]) part.text = part.words.map((w) => w.text).join(" ");
  studio.cues.splice(index + 1, 0, second);
}

function mergeCue(index) {
  const cue = studio.cues[index];
  const next = studio.cues[index + 1];
  if (!next) return;
  cue.words = cue.words.concat(next.words);
  cue.end = next.end;
  cue.text = cue.words.map((w) => w.text).join(" ");
  studio.cues.splice(index + 1, 1);
}

function formatSeconds(seconds) {
  return `${seconds.toFixed(1).replace(".", ",")} s`;
}

// Couleur de la personne qui parle (la même que dans l'export), ou null.
function speakerColor(cue) {
  if (!state.result || !state.result.has_speakers || cue.speaker === null || cue.speaker === undefined) return null;
  return SPEAKER_COLORS[cue.speaker % SPEAKER_COLORS.length];
}

function cueItem(cue, index) {
  const actionButton = (action, label, name, extra = "") =>
    el("button", { type: "button", class: `icon-btn ${extra}`, "data-action": action, title: label, "aria-label": label }, icon(name));
  const time = el("button", { class: "cue-time", type: "button", "data-action": "seek", title: "Aller à ce moment" },
    formatCueTime(cue.start));
  const color = speakerColor(cue);
  if (color) {
    const dot = el("span", { class: "cue-speaker", "data-speaker": String(cue.speaker), title: speakerName(cue.speaker) });
    dot.style.setProperty("--speaker", color);
    time.prepend(dot);
    const previous = studio.cues[index - 1];
    if (!previous || previous.speaker !== cue.speaker) { // la personne change : son nom
      const who = el("span", { class: "cue-who", "data-speaker": String(cue.speaker) }, speakerName(cue.speaker));
      who.style.setProperty("--speaker", color);
      time.append(who);
    }
  }
  const text = el("input", { class: "cue-text", type: "text", value: cue.text, "aria-label": `Texte du sous-titre ${index + 1}` });
  const start = el("input", { class: "cue-start", type: "number", step: "0.05", min: "0", value: cue.start.toFixed(2), "aria-label": "Début (secondes)" });
  const end = el("input", { class: "cue-end", type: "number", step: "0.05", min: "0", value: cue.end.toFixed(2), "aria-label": "Fin (secondes)" });
  const times = el("div", { class: "cue-times" }, "De ", start, " à ", end, " s");
  const side = el("div", { class: "cue-side" },
    el("span", { class: "cue-actions" },
      actionButton("split", "Couper en deux sous-titres", "split"),
      actionButton("merge", "Fusionner avec le sous-titre suivant", "merge"),
      actionButton("delete", "Supprimer ce sous-titre", "trash", "danger")),
    el("span", { class: "cue-dur" }, formatSeconds(cue.end - cue.start)));
  const karaoke = el("div", { class: "cue-karaoke", "aria-hidden": "true" });
  const item = el("li", { class: "cue", "data-index": String(index) },
    time, el("div", { class: "cue-main" }, text, karaoke, times), side);
  if (cue.words.some((w) => doubtOfWord(w.id) >= 0)) { // mots à vérifier, soulignés (review.js)
    item.classList.add("marked");
    karaoke.replaceChildren(...cueWordSpans(cue, -1));
  }
  return item;
}

// Texte d'un sous-titre mot par mot : le mot prononcé (indice `active`) en
// couleur, les mots à vérifier soulignés.
function cueWordSpans(cue, active) {
  const words = cue.words.length ? cue.words : [{ text: cue.text }];
  const parts = [];
  words.forEach((word, i) => {
    if (i) parts.push(" ");
    const doubt = doubtOfWord(word.id);
    const classes = [];
    if (i === active) classes.push("now");
    if (doubt >= 0) classes.push(doubt === review.current ? "doubt current" : "doubt");
    parts.push(el("span", classes.length ? { class: classes.join(" ") } : {}, word.text));
  });
  return parts;
}

function renderCueList() {
  const list = $("cue-list");
  list.replaceChildren(...studio.cues.map(cueItem));
  studio.listIndex = -1;
  const n = studio.cues.length;
  $("cue-count").textContent = `${n} sous-titre${n > 1 ? "s" : ""}`;
  renderTimeline();
}

// Frise sous la vidéo : un trait par sous-titre (pour un fichier audio : un trait
// par prise de parole, de la couleur de la personne).
function renderTimeline() {
  const duration = studio.player ? studio.player.duration : 0;
  const box = $("timeline-cues");
  if (!duration) {
    box.replaceChildren();
    return;
  }
  const segments = studio.video ? studio.cues : (state.result ? state.result.blocks : []);
  box.replaceChildren(...segments.map((segment) => {
    const mark = el("span");
    mark.style.left = `${(segment.start / duration) * 100}%`;
    mark.style.width = `${(Math.max(segment.end - segment.start - 0.04, 0) / duration) * 100}%`;
    const color = speakerColor(segment);
    if (color) {
      mark.style.setProperty("--speaker", hexToRgba(color, 0.7));
      mark.dataset.speaker = String(segment.speaker);
      mark.title = speakerName(segment.speaker);
    }
    return mark;
  }));
  studio.timelineIndex = -1;
}

// Au-dessus de la liste des sous-titres : une pastille et un nom par personne.
function renderSpeakersBar() {
  const bar = $("speakers-bar");
  const speakers = state.result && state.result.has_speakers && studio.video ? state.result.speakers : [];
  bar.hidden = !speakers.length;
  bar.replaceChildren(el("span", { class: "label" }, "Personnes"), ...speakers.map((speaker) => {
    const dot = el("span", { class: "dot" });
    dot.style.background = SPEAKER_COLORS[speaker % SPEAKER_COLORS.length];
    return el("label", { class: "speaker-chip", title: "Le nom sert aussi aux exports du texte" }, dot, nameInput(speaker));
  }));
}

// Sous-titre en cours : surligné dans la liste et sur la frise, avec le mot
// prononcé en couleur (comme un karaoké).
function highlightCueInList(index, t) {
  const list = $("cue-list");
  if (index !== studio.listIndex) {
    for (const old of list.querySelectorAll(".cue.playing")) {
      old.classList.remove("playing", "karaoke");
      const oldCue = studio.cues[Number(old.dataset.index)];
      if (oldCue && old.classList.contains("marked")) old.querySelector(".cue-karaoke").replaceChildren(...cueWordSpans(oldCue, -1));
    }
    studio.listIndex = index;
    studio.listWord = null;
    const item = list.children[index];
    if (item) {
      item.classList.add("playing");
      if (!videoEl().paused && !$("tab-texts").hidden && !list.contains(document.activeElement)) {
        const top = item.offsetTop - list.offsetTop;
        if (top < list.scrollTop || top > list.scrollTop + list.clientHeight - item.offsetHeight) {
          list.scrollTop = top - list.clientHeight / 3;
        }
      }
    }
  }
  if (index !== studio.timelineIndex) {
    const marks = $("timeline-cues").children;
    if (marks[studio.timelineIndex]) marks[studio.timelineIndex].classList.remove("playing");
    if (marks[index]) marks[index].classList.add("playing");
    studio.timelineIndex = index;
  }
  const item = list.children[index];
  if (index < 0 || !item) return;
  const cue = studio.cues[index];
  const word = spokenWord(cue, t);
  if (word === studio.listWord) return;
  studio.listWord = word;
  item.querySelector(".cue-karaoke").replaceChildren(...cueWordSpans(cue, word));
  item.classList.add("karaoke");
}

function onCueListClick(event) {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const index = Number(button.closest(".cue").dataset.index);
  const action = button.dataset.action;
  if (action === "seek") {
    videoEl().pause();
    seekTo(studio.cues[index].start + 0.01);
    return;
  }
  pushUndo();
  if (action === "split") splitCue(index);
  else if (action === "merge") mergeCue(index);
  else if (action === "delete") reviewCueEdited(cueWordIds(studio.cues.splice(index, 1)[0]));
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  markEdited();
}

function onCueListChange(event) {
  const item = event.target.closest(".cue");
  if (!item) return;
  const index = Number(item.dataset.index);
  const cue = studio.cues[index];
  pushUndo();
  if (event.target.classList.contains("cue-text")) {
    const ids = cueWordIds(cue);
    if (!event.target.value.trim()) {
      studio.cues.splice(index, 1);
      renderCueList();
    } else {
      setCueText(cue, event.target.value);
      event.target.value = cue.text;
    }
    reviewCueEdited(ids); // les mots à vérifier de ce sous-titre ont été vus
  } else {
    const start = Number(item.querySelector(".cue-start").value);
    const end = Number(item.querySelector(".cue-end").value);
    if (!setCueTimes(index, start, end)) showError("Horaires impossibles : le sous-titre doit durer au moins 0,1 seconde, sans chevaucher ses voisins.");
    item.querySelector(".cue-start").value = cue.start.toFixed(2);
    item.querySelector(".cue-end").value = cue.end.toFixed(2);
    item.querySelector(".cue-time").textContent = formatCueTime(cue.start);
    item.querySelector(".cue-dur").textContent = formatSeconds(cue.end - cue.start);
  }
  markEdited();
}

function onCueListFocus(event) {
  if (!event.target.classList.contains("cue-text")) return;
  const cue = studio.cues[Number(event.target.closest(".cue").dataset.index)];
  if (cue && videoEl().paused) seekTo(cue.start + 0.01);
  const doubt = cue ? cue.words.map((w) => doubtOfWord(w.id)).find((d) => d >= 0) : undefined;
  if (doubt !== undefined) showDoubt(doubt, false); // la carte « À vérifier » montre ce mot
}

function cueWordIds(cue) {
  return cue ? cue.words.map((w) => w.id).filter((id) => id !== undefined) : [];
}

// Fichier .srt des sous-titres corrigés (fabriqué dans la page).
async function downloadSrt(event) {
  event.preventDefault();
  const stamp = (s) => {
    const ms = Math.round(s * 1000);
    const pad = (n, w = 2) => String(n).padStart(w, "0");
    return `${pad(Math.floor(ms / 3600000))}:${pad(Math.floor(ms / 60000) % 60)}:${pad(Math.floor(ms / 1000) % 60)},${pad(ms % 1000, 3)}`;
  };
  const text = studio.cues.map((c, i) => `${i + 1}\n${stamp(c.start)} --> ${stamp(c.end)}\n${shownText(c.text, studio.style)}\n`).join("\n");
  const name = ($("result-file").textContent.replace(/\.[^.]+$/, "") || "sous-titres") + ".srt";
  try {
    await saveFile({ name, text });
  } catch (error) {
    showError(error.message);
  }
}

// ---------------------------------------------------------------------------
// Création de la vidéo finale
// ---------------------------------------------------------------------------

function showRenderNotice(content, kind = "") {
  const notice = $("render-notice");
  notice.className = `notice ${kind}`;
  notice.replaceChildren(...[].concat(content));
  notice.hidden = false;
}

async function startRender() {
  if (!studio.cues.length) return;
  videoEl().pause();
  $("render-btn").disabled = true;
  $("render-notice").hidden = true;
  try {
    await api(`/api/jobs/${state.jobId}/render`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cues: studio.cues, style: studio.style }),
    });
    $("render-progress").hidden = false;
    $("render-cancel").disabled = false;
    setRenderProgress(0, "Création de la vidéo…");
    pollRender();
  } catch (error) {
    $("render-btn").disabled = false;
    showRenderNotice(error.message, "error");
  }
}

function setRenderProgress(fraction, stage) {
  const percent = Math.floor(Math.max(0, Math.min(fraction, 1)) * 100);
  $("render-bar").style.width = `${percent}%`;
  $("render-percent").textContent = `${percent} %`;
  $("render-stage").textContent = stage;
}

async function pollRender() {
  clearTimeout(studio.renderTimer);
  const jobId = state.jobId;
  let render;
  try {
    render = await (await api(`/api/jobs/${jobId}/render`)).json();
  } catch (error) {
    studio.renderTimer = setTimeout(pollRender, 1500);
    return;
  }
  if (jobId !== state.jobId) return;
  if (render.status === "en_cours" || render.status === "en_attente") {
    const eta = render.eta_seconds ? ` · encore ${formatEta(render.eta_seconds)}` : "";
    setRenderProgress(render.progress, `Création de la vidéo${eta}`);
    studio.renderTimer = setTimeout(pollRender, 700);
    return;
  }
  $("render-progress").hidden = true;
  $("render-btn").disabled = false;
  if (render.status === "termine") {
    const save = el("button", { class: "btn primary", type: "button" }, `Enregistrer la vidéo (${formatBytes(render.size)})`);
    save.addEventListener("click", async () => {
      save.disabled = true;
      try {
        await saveFile({ name: render.filename, url: `/api/jobs/${jobId}/render/file` });
      } catch (error) {
        showError(error.message);
      } finally {
        save.disabled = false;
      }
    });
    showRenderNotice([icon("check"), el("span", {}, `Vidéo prête : « ${render.filename} »`), save], "success");
  } else if (render.status === "erreur") {
    showRenderNotice(render.error || "La vidéo n'a pas pu être créée.", "error");
  }
}

async function cancelRender() {
  $("render-cancel").disabled = true;
  await api(`/api/jobs/${state.jobId}/render/cancel`, { method: "POST" }).catch(() => {});
}

// ---------------------------------------------------------------------------
// Préférences
// ---------------------------------------------------------------------------

function saveVideoPrefs() {
  try {
    localStorage.setItem(VIDEO_PREFS_KEY, JSON.stringify({ style: studio.style, cutting: cuttingOptions() }));
  } catch {
    /* stockage indisponible : sans importance */
  }
}

function loadVideoPrefs() {
  try {
    return JSON.parse(localStorage.getItem(VIDEO_PREFS_KEY)) || {};
  } catch {
    return {};
  }
}

// ---------------------------------------------------------------------------
// Mise en place
// ---------------------------------------------------------------------------

function selectTab(name) {
  for (const button of document.querySelectorAll(".tab-btn")) {
    button.setAttribute("aria-selected", String(button.dataset.tab === name));
  }
  for (const tab of ["texts", "style"]) $(`tab-${tab}`).hidden = tab !== name;
}

async function initStudio() {
  try {
    const data = await (await api("/api/fonts")).json();
    studio.constants = data.constants;
    studio.presets = data.presets;
    studio.defaultStyle = data.default_style;
    const select = $("vs-font");
    for (const font of data.fonts) {
      studio.fonts[font.id] = font;
      select.append(el("option", { value: font.id }, font.name));
      try {
        const face = new FontFace(`AT-${font.id}`, `url(/static/fonts/${font.file})`);
        document.fonts.add(face);
        face.load().then(() => {
          studio.fontsLoaded += 1;
          drawOverlay(true);
        }, () => {});
      } catch {
        /* navigateur sans FontFace : police de secours */
      }
    }
  } catch (error) {
    console.error(error);
    return;
  }

  const prefs = loadVideoPrefs();
  const style = { ...studio.defaultStyle, ...(prefs.style || {}) };
  if (!studio.fonts[style.font]) style.font = studio.defaultStyle.font;
  const cutting = prefs.cutting || {};
  if (cutting.words_per_subtitle) $("vc-wps").value = cutting.words_per_subtitle;
  if (cutting.remove_punctuation !== undefined) $("vc-punct").checked = cutting.remove_punctuation;
  if (cutting.split_on_sentences !== undefined) $("vc-sentences").checked = cutting.split_on_sentences;
  if (cutting.pause_split && $("vc-pause").querySelector(`option[value="${cutting.pause_split}"]`)) {
    $("vc-pause").value = String(cutting.pause_split);
  }
  showWordsPerSubtitle();
  studio.style = style;
  writeStyleControls(style);
  renderPresets();

  for (const button of document.querySelectorAll(".tab-btn")) {
    button.addEventListener("click", () => selectTab(button.dataset.tab));
  }
  const styleInputs = ["vs-font", "vs-size", "vs-pos", "vs-color", "vs-highlight-color",
    "vs-outline-color", "vs-box-color", "vs-outline", "vs-reveal", "vs-upper", "vs-shadow", "vs-box"].map($);
  styleInputs.push(...document.querySelectorAll('input[name="vs-highlight"], input[name="vs-animation"]'));
  for (const input of styleInputs) {
    input.addEventListener("input", () => setStyle(readStyleControls()));
  }
  $("vc-wps-minus").addEventListener("click", () => setWordsPerSubtitle(Number($("vc-wps").value) - 1));
  $("vc-wps-plus").addEventListener("click", () => setWordsPerSubtitle(Number($("vc-wps").value) + 1));
  for (const id of ["vc-punct", "vc-sentences", "vc-pause"]) $(id).addEventListener("change", cuttingChanged);
  $("recut-btn").addEventListener("click", async () => {
    if (studio.edited && !(await askConfirm("Recréer les sous-titres ?",
      "Vos corrections de texte et d'horaires seront remplacées par un nouveau découpage (Annuler permet d'y revenir).", "Recréer"))) return;
    makeCues();
  });
  $("undo-btn").addEventListener("click", undoEdit);
  $("redo-btn").addEventListener("click", redoEdit);
  $("vs-by-speaker").addEventListener("change", () => setStyle(readStyleControls()));
  $("search-btn").addEventListener("click", openSearch);
  $("search-close").addEventListener("click", closeSearch);
  $("search-prev").addEventListener("click", () => goToMatch(studio.search.current - 1));
  $("search-next").addEventListener("click", () => goToMatch(studio.search.current + 1));
  $("search-input").addEventListener("input", searchChanged);
  $("search-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      if (studio.search.query !== $("search-input").value.trim()) runSearch().then(() => goToMatch(0));
      else goToMatch(studio.search.current + (event.shiftKey ? -1 : 1));
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeSearch();
    }
  });
  document.addEventListener("keydown", onStudioKey);

  const v = videoEl();
  v.addEventListener("play", () => {
    hideExact();
    cancelAnimationFrame(studio.raf);
    loop();
  });
  for (const type of ["pause", "seeked", "timeupdate", "loadeddata"]) {
    v.addEventListener(type, () => {
      drawOverlay();
      updateTimeUi();
    });
  }
  v.addEventListener("error", () => {
    if (!studio.player) return;
    studio.broken = true;
    $("player-note").hidden = !studio.video;
    $("audio-note").hidden = Boolean(studio.video);
    $("play-btn").disabled = true;
  });
  const overlay = $("overlay");
  overlay.addEventListener("click", onOverlayClick);
  overlay.addEventListener("dblclick", onOverlayDoubleClick);
  overlay.addEventListener("pointerdown", onOverlayPointerDown);
  overlay.addEventListener("pointermove", onOverlayPointerMove);
  overlay.addEventListener("pointerup", onOverlayPointerUp);
  overlay.addEventListener("pointercancel", onOverlayPointerUp);
  const editor = $("sub-editor");
  editor.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === "Escape") {
      event.preventDefault();
      closeSubtitleEditor(event.key === "Enter");
    }
  });
  editor.addEventListener("blur", () => closeSubtitleEditor(true));
  $("play-btn").addEventListener("click", togglePlay);
  $("seek").addEventListener("input", () => {
    const duration = studio.player ? studio.player.duration : 0;
    seekTo((Number($("seek").value) / 1000) * duration);
  });
  $("exact-btn").addEventListener("click", showExact);
  $("exact-img").addEventListener("click", hideExact);

  const list = $("cue-list");
  list.addEventListener("click", onCueListClick);
  list.addEventListener("change", onCueListChange);
  list.addEventListener("focusin", onCueListFocus);

  $("render-btn").addEventListener("click", startRender);
  $("render-cancel").addEventListener("click", cancelRender);
  $("srt-link").addEventListener("click", downloadSrt);
  new ResizeObserver(fitPlayer).observe($("stage-body"));
  new ResizeObserver(drawWave).observe($("timeline"));
}

// Raccourcis clavier du studio : Espace (lecture / pause), ← et → (1 seconde,
// 5 secondes avec Maj). Jamais pendant la saisie d'un texte ni dans une fenêtre.
function onStudioKey(event) {
  if (!studio.player || $("result-card").hidden || event.altKey) return;
  const target = event.target;
  const typing = Boolean(target.closest("input, textarea, [contenteditable]"));
  const key = event.key.toLowerCase();
  if (event.ctrlKey || event.metaKey) {
    if (key === "f") { // recherche dans le texte
      event.preventDefault();
      openSearch();
    } else if (!typing && studio.video && key === "z") { // annuler, rétablir (Maj+Z)
      event.preventDefault();
      if (event.shiftKey) redoEdit();
      else undoEdit();
    } else if (!typing && studio.video && key === "y") {
      event.preventDefault();
      redoEdit();
    }
    return;
  }
  // Un bouton ou un champ qui a le focus garde ses touches (Espace active le bouton).
  if (target.closest("input, textarea, select, button, a, summary, [contenteditable], dialog")) return;
  if (event.key === " ") {
    event.preventDefault();
    togglePlay();
  } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    const step = (event.shiftKey ? 5 : 1) * (event.key === "ArrowLeft" ? -1 : 1);
    seekTo(currentTime() + step);
  }
}

// Nombre de mots maximum par sous-titre (boutons − et +).
const WPS_MIN = 1;
const WPS_MAX = 8;

function showWordsPerSubtitle() {
  const value = Number($("vc-wps").value);
  $("vc-wps-value").textContent = value;
  $("vc-wps-minus").disabled = value <= WPS_MIN;
  $("vc-wps-plus").disabled = value >= WPS_MAX;
}

function setWordsPerSubtitle(value) {
  $("vc-wps").value = Math.min(WPS_MAX, Math.max(WPS_MIN, value));
  showWordsPerSubtitle();
  cuttingChanged();
}

// Réglages du découpage : les sous-titres sont recréés aussitôt, sauf s'ils
// ont été corrigés à la main (il faut alors cliquer sur « Recréer »).
function cuttingChanged() {
  saveVideoPrefs();
  if (studio.edited || !studio.video) return;
  clearTimeout(studio.recutTimer);
  studio.recutTimer = setTimeout(() => makeCues(), 250);
}

// La vidéo occupe toute la place disponible, sans être déformée.
function fitPlayer() {
  if (!studio.video) return;
  const body = $("stage-body");
  const style = getComputedStyle(body);
  const width = body.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  const height = body.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
  if (width <= 0 || height <= 0) return;
  const ratio = studio.video.width / studio.video.height;
  const fitted = width / height > ratio ? [height * ratio, height] : [width, width / ratio];
  $("player").style.width = `${Math.floor(fitted[0])}px`;
  $("player").style.height = `${Math.floor(fitted[1])}px`;
}

function setupStudio(job) {
  resetStudio();
  if (!studio.constants) return;
  const info = job.result.video;
  const audio = job.result.audio;
  const source = info || audio;
  if (!source) return;
  studio.player = { duration: source.duration, playable: source.playable, kind: info ? "video" : "audio" };
  studio.broken = !source.playable;
  const v = videoEl();
  if (source.playable) v.src = `/api/jobs/${state.jobId}/media`;
  $("play-btn").disabled = !source.playable;
  $("audio-note").hidden = Boolean(info) || source.playable || !job.result.has_file;
  if (info) {
    studio.video = info;
    $("sub-svg").setAttribute("viewBox", `0 0 ${info.width} ${info.height}`);
    $("result-card").classList.toggle("landscape", info.width > info.height);
    fitPlayer();
    $("player-note").hidden = info.playable || !job.result.has_file;
    $("render-btn").disabled = !job.result.has_file; // sans le fichier, pas de vidéo à créer
    $("exact-btn").disabled = !job.result.has_file;
    selectTab("texts");
    renderSpeakersBar();
    renderSpeakerColorControls();
    makeCues();
  }
  updateTimeUi();
  renderTimeline();
  drawWave();
}

function resetStudio() {
  closeSubtitleEditor(false);
  closeSearch();
  const v = videoEl();
  v.pause();
  v.removeAttribute("src");
  v.load();
  cancelAnimationFrame(studio.raf);
  clearTimeout(studio.renderTimer);
  clearTimeout(studio.recutTimer);
  clearTimeout(studio.search.timer);
  studio.video = null;
  studio.player = null;
  studio.cues = [];
  studio.edited = false;
  studio.undo = [];
  studio.redo = [];
  studio.search = { query: "", matches: [], current: -1, timer: null, request: studio.search.request };
  studio.broken = false;
  studio.virtualTime = 0;
  studio.drawnKey = "";
  studio.listIndex = -1;
  studio.timelineIndex = -1;
  $("result-card").classList.remove("landscape");
  $("sub-group").setAttribute("visibility", "hidden");
  $("cue-list").replaceChildren();
  $("timeline-cues").replaceChildren();
  $("speakers-bar").hidden = true;
  $("vs-speakers-wrap").hidden = true;
  $("search-input").value = "";
  $("search-results").replaceChildren();
  $("search-count").textContent = "";
  $("cue-count").textContent = "";
  $("render-progress").hidden = true;
  $("render-notice").hidden = true;
  $("render-btn").disabled = false;
  $("exact-btn").disabled = false;
  $("audio-note").hidden = true;
  updateUndoButtons();
  hideExact();
  updateTimeUi();
  drawWave();
}
