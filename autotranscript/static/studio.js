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
  cuesVersion: 0, // change à chaque modification des sous-titres : l'image exacte de la miniature est refaite
  cues: [], // [{ start, end, text, speaker, words: [{ id, start, end, text, color }] }]
  edited: false, // le texte a été corrigé à la main
  undo: [], // états précédents des sous-titres : [{ cues, edited, transcript }]
  redo: [], // états annulés, pour « Rétablir »
  cuesDirty: false, // les sous-titres corrigés doivent être enregistrés avec la transcription
  saveTimer: null,
  saveFor: null, // transcription pour laquelle l'enregistrement est en attente
  colorsIndex: -1, // sous-titre dont le panneau « mots en valeur » est ouvert
  emojiIndex: -1, // sous-titre dont le panneau « emoji » est ouvert
  wordColor: "#FFE14D", // couleur choisie pour les mots (gardée d'une fois sur l'autre)
  wordBig: true, // les mots cliqués sont aussi agrandis (mots-clés)
  emojis: [], // catalogue des emojis : [{ code, char }] (emojis.py)
  myStyles: [], // styles enregistrés par l'utilisateur : [{ id, name, style }]
  crop: { enabled: false, position: 0.5 }, // format vertical (9:16) et cadrage, de 0 (gauche) à 1 (droite)
  cropPositions: {}, // cadrage choisi pour chaque projet
  cutSettings: { silence: 0, fillers: false }, // blancs et hésitations coupés dans la vidéo créée
  removed: [], // passages retirés de la vidéo créée : [[début, fin]] en secondes (cuts.py)
  cutRequest: 0,
  hardware: undefined, // encodeur de la carte graphique : { profile, name }, null si aucun, undefined avant la détection
  useHardware: true, // réglage « Utiliser la carte graphique »
  rendering: false, // une vidéo est en cours de création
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

// Ce qui dépasse du texte de chaque côté : contour, fond ou surligneur (_side_margin de subtitles.py).
function sideMargin(style) {
  const C = studio.constants;
  const margin = style.box ? C.box_padding : style.outline;
  return style.highlight === "box" ? Math.max(margin, C.word_box_padding) : margin;
}

// Agrandissement de chaque mot affiché : les mots-clés mis en valeur sont plus
// gros, l'espace qui les suit aussi (word_scales de subtitles.py).
function wordScales(cue) {
  return cue.words.length ? cue.words.map((w) => (w.big ? studio.constants.emphasis_scale : 1)) : [1];
}

const isScaled = (scales) => Boolean(scales) && scales.some((s) => s !== 1);

// Les agrandissements (un par mot, tous les mots à la suite), ligne par ligne (_split_scales).
function splitScales(lines, scales) {
  if (!isScaled(scales)) return lines.map(() => null);
  let first = 0;
  return lines.map((line) => {
    const part = scales.slice(first, first + line.length);
    first += line.length;
    return part;
  });
}

// Largeur du texte d'une ligne, sans contour (_text_width de subtitles.py).
function lineTextWidth(words, style, scales) {
  if (!isScaled(scales)) return textWidth(words.join(" "), style.font);
  const space = textWidth(" ", style.font);
  let width = 0;
  words.forEach((word, i) => {
    width += textWidth(word, style.font) * scales[i];
    if (i + 1 < words.length) width += space * scales[i];
  });
  return width;
}

// Largeur d'une ligne de mots affichés, en multiples de la taille de police,
// avec le contour (ou le fond) et l'agrandissement du mot prononcé (line_width de subtitles.py).
// `scales` : l'agrandissement de chaque mot (mots-clés), ou rien.
function lineWidth(words, style, scales = null) {
  if (!words.length) return 0;
  let width = lineTextWidth(words, style, scales);
  if (style.highlight === "scale") {
    const sizes = words.map((w, i) => textWidth(w, style.font) * (isScaled(scales) ? scales[i] : 1));
    width += (studio.constants.highlight_scale - 1) * Math.max(...sizes);
  }
  return width + 2 * sideMargin(style);
}

// Répartit les mots sur `count` lignes (jamais plus que de mots), la ligne la
// plus large la plus étroite possible, puis les largeurs les plus égales
// (_balanced_lines de subtitles.py : même calcul, même résultat).
function balancedLines(words, count, style, scales = null) {
  const n = words.length;
  count = Math.max(1, Math.min(count, n));
  if (count === 1) return [words.slice()];
  const scaled = isScaled(scales);
  const widths = words.map((w, i) => textWidth(w, style.font) * (scaled ? scales[i] : 1));
  const space = textWidth(" ", style.font);
  const extra = style.highlight === "scale" ? studio.constants.highlight_scale - 1 : 0;
  const margin = 2 * sideMargin(style);
  const prefix = [0];
  for (const w of widths) prefix.push(prefix[prefix.length - 1] + w);
  const spaces = [0]; // espaces après chaque mot, à la taille du mot (mots-clés agrandis)
  for (let i = 0; i < n; i++) spaces.push(spaces[i] + space * (scaled ? scales[i] : 1));
  // best[k][j] : [largeur de la ligne la plus large, somme des carrés, début de la dernière ligne]
  const best = Array.from({ length: count + 1 }, () => Array.from({ length: n + 1 }, () => [Infinity, Infinity, -1]));
  best[0][0] = [0, 0, -1];
  for (let k = 1; k <= count; k++) {
    for (let j = k; j <= n; j++) {
      let widest = 0;
      for (let i = j - 1; i >= k - 1; i--) { // la dernière ligne est words[i:j]
        widest = Math.max(widest, widths[i]);
        const previous = best[k - 1][i];
        if (previous[0] === Infinity) continue;
        const gaps = scaled ? spaces[j - 1] - spaces[i] : (j - i - 1) * space;
        const width = prefix[j] - prefix[i] + gaps + extra * widest + margin;
        const candidate = [Math.max(previous[0], width), previous[1] + width * width, i];
        const current = best[k][j];
        if (candidate[0] < current[0] || (candidate[0] === current[0] && candidate[1] < current[1])) best[k][j] = candidate;
      }
    }
  }
  const lines = [];
  let j = n;
  for (let k = count; k >= 1; k--) {
    const i = best[k][j][2];
    lines.push(words.slice(i, j));
    j = i;
  }
  return lines.reverse();
}

// Les lignes d'un sous-titre : une seule si elle tient dans l'image à la
// taille demandée, sinon le moins de lignes possible (au plus style.max_lines),
// aux largeurs les plus égales ; si cela ne suffit pas, le texte sera réduit
// (wrap_words de subtitles.py).
function wrapWords(words, style, scales = null) {
  if (words.length <= 1) return [words.slice()];
  const limit = style.usable_width / style.size;
  const maxLines = Math.max(1, Math.min(Number(style.max_lines) || 1, words.length));
  let lines = [words.slice()];
  for (let count = 1; count <= maxLines; count++) {
    lines = balancedLines(words, count, style, scales);
    const parts = splitScales(lines, scales);
    if (Math.max(...lines.map((line, k) => lineWidth(line, style, parts[k]))) <= limit + 1e-9) break;
  }
  return lines;
}

function cueLines(cue, style) {
  return wrapWords(cueWords(cue, style), style, wordScales(cue));
}

function neededWidth(cue, style) {
  const lines = cueLines(cue, style);
  const parts = splitScales(lines, wordScales(cue));
  return Math.max(...lines.map((line, k) => lineWidth(line, style, parts[k])));
}

// Taille de police pour ces lignes : celle du style, réduite si la ligne la
// plus large déborderait de l'image (size_for_lines de subtitles.py).
// `scales` : l'agrandissement de chaque mot, tous les mots à la suite.
function sizeForLines(lines, style, scales = null) {
  const parts = splitScales(lines, scales);
  const width = Math.max(...lines.map((line, k) => lineWidth(line, style, parts[k])));
  return width <= 0 ? style.size : Math.min(style.size, style.usable_width / width);
}

function cueSize(cue, style) {
  return sizeForLines(cueLines(cue, style), style, wordScales(cue));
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
  return { pop: 2 * C.pop_step_ms, fade: C.fade_ms, slide: C.slide_ms,
    bounce: (C.bounce_scales.length - 1) * C.bounce_step_ms }[style.animation] || 0;
}

// Lignes de base de chaque ligne d'un sous-titre centré sur cy, comme libass :
// les lignes (de hauteur em × line_height) sont empilées autour du centre.
function lineBaselines(count, style, em, cy) {
  const font = studio.fonts[style.font];
  const height = em * font.line_height;
  const top = cy - (count * height) / 2;
  return Array.from({ length: count }, (_, k) => top + k * height + em * font.ascent);
}

// Rectangle du surligneur derrière le mot n° index, qui compte tous les mots,
// ligne après ligne (word_box de subtitles.py).
function wordBox(lines, index, style, em, cx, cy, scales = null) {
  const C = studio.constants;
  const font = studio.fonts[style.font];
  let row = 0;
  let first = 0;
  for (row = 0; row < lines.length; row++) {
    if (index < first + lines[row].length) break;
    first += lines[row].length;
  }
  row = Math.min(row, lines.length - 1);
  const line = lines[row];
  const position = index - first;
  const lineScales = splitScales(lines, scales)[row];
  let left = cx - (lineTextWidth(line, style, lineScales) * em) / 2;
  let factor = 1;
  if (!lineScales) {
    if (position) left += textWidth(line.slice(0, position).join(" ") + " ", style.font) * em;
  } else {
    const space = textWidth(" ", style.font);
    for (let k = 0; k < position; k++) left += (textWidth(line[k], style.font) + space) * lineScales[k] * em;
    factor = lineScales[position];
  }
  const right = left + textWidth(line[position], style.font) * factor * em;
  const baseline = lineBaselines(lines.length, style, em, cy)[row];
  const pad = C.word_box_padding * em;
  const side = Math.min(C.word_box_padding, C.word_box_space_share * textWidth(" ", style.font)) * em;
  return [left - side, baseline - em * factor * font.cap_height - pad, right + side, baseline + pad];
}

// Taille du sous-titre pendant son apparition (« pop », « rebond ») : elle
// passe d'une taille à la suivante toutes les `step` ms (_scale_tags de subtitles.py).
function popScale(elapsedMs, scales = studio.constants.pop_scales, step = studio.constants.pop_step_ms) {
  const last = scales.length - 1;
  const elapsed = Math.max(elapsedMs, 0);
  if (elapsed >= last * step) return scales[last];
  const k = Math.floor(elapsed / step);
  return scales[k] + ((scales[k + 1] - scales[k]) * (elapsed - k * step)) / step;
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
// `lines` : les mots affichés, ligne par ligne ; chaque ligne est un tspan
// placé à sa ligne de base (`baselines`), centré sur cx, qui contient un
// tspan par mot.
function fillText(textEl, lines, active, spoken, boxed, em, style, shadow, colors = [], cx = 0, baselines = [], scales = []) {
  const C = studio.constants;
  textEl.replaceChildren();
  let i = 0;
  lines.forEach((line, row) => {
    const lineEl = document.createElementNS(SVG_NS, "tspan");
    lineEl.setAttribute("x", cx);
    lineEl.setAttribute("y", (baselines[row] ?? 0).toFixed(2));
    line.forEach((word, column) => {
      const tspan = document.createElementNS(SVG_NS, "tspan");
      tspan.textContent = word + (column + 1 < line.length ? " " : "");
      // Un mot mis en couleur à la main garde sa couleur, même prononcé (word_color de subtitles.py).
      if (!shadow && colors[i]) tspan.setAttribute("fill", colors[i]);
      // Taille du mot : mot-clé agrandi, mot prononcé agrandi (_event_text de subtitles.py).
      let factor = scales[i] || 1;
      if (i === active) {
        if (!shadow && !colors[i]) tspan.setAttribute("fill", style.highlight_color);
        if (style.highlight === "scale") factor *= C.highlight_scale;
      }
      if (factor !== 1) tspan.setAttribute("font-size", (em * factor).toFixed(2));
      if (style.reveal && spoken >= 0 && i > spoken) tspan.setAttribute("visibility", "hidden");
      if (i === boxed) tspan.setAttribute(shadow ? "visibility" : "stroke", shadow ? "hidden" : "none");
      lineEl.append(tspan);
      i += 1;
    });
    textEl.append(lineEl);
  });
}

// Largeur de la ligne la plus large d'un texte dessiné par fillText (en pixels de la vidéo).
function widestLine(textEl) {
  let width = 0;
  for (const line of textEl.children) width = Math.max(width, line.getComputedTextLength());
  return width;
}

// Partie de l'image gardée dans la vidéo créée (pixels de la vidéo d'origine) :
// toute l'image, ou la bande verticale 9:16 choisie (vertical_crop de video.py).
function outputFrame() {
  const { width: W, height: H } = studio.video;
  if (studio.crop.enabled && studio.constants.vertical) {
    const [a, b] = studio.constants.vertical;
    const width = Math.floor((H * a) / b / 2) * 2;
    if (width >= 2 && width < W - 1) {
      const chosen = followActive() ? trackPosition(currentTime()) : studio.crop.position; // (montage.js)
      const position = Math.min(1, Math.max(0, chosen));
      const x = Math.floor(Math.floor((W - width) * position + 0.5) / 2) * 2;
      return { x: Math.min(x, W - width), width, height: H, cropped: true };
    }
  }
  return { x: 0, width: W, height: H, cropped: false };
}

// La vidéo peut-elle passer en vertical ? (plus large que le format 9:16)
function canCrop() {
  if (!studio.video || !studio.constants.vertical) return false;
  const [a, b] = studio.constants.vertical;
  return Math.floor((studio.video.height * a) / b / 2) * 2 < studio.video.width - 1;
}

// Place de l'emoji d'un sous-titre (emoji_box de emojis.py), dans la partie
// gardée `frame` : [gauche, haut, côté] en pixels de la vidéo d'origine.
function emojiBox(cue, style, frame) {
  const C = studio.constants;
  const W = frame.width;
  const H = frame.height;
  const lines = cueLines(cue, style);
  const em = sizeForLines(lines, style, wordScales(cue)) * W;
  const block = lines.length * em * studio.fonts[style.font].line_height;
  const size = Math.max(2, Math.floor(C.emoji_scale * em + 0.5));
  const cy = H * (1 - style.position);
  let top = cy - block / 2 - C.emoji_gap * em - size;
  if (top < 0) top = cy + block / 2 + C.emoji_gap * em; // texte tout en haut : l'emoji passe dessous
  top = Math.floor(Math.min(Math.max(top, 0), H - size) + 0.5);
  return [frame.x + Math.floor(W / 2 - size / 2 + 0.5), top, size];
}

function drawEmoji(cue, frame) {
  const image = $("sub-emoji");
  if (!cue || !cue.emoji) {
    image.setAttribute("visibility", "hidden");
    return;
  }
  const [x, y, size] = emojiBox(cue, studio.style, frame);
  image.setAttribute("href", `/static/emojis/${cue.emoji}.png`);
  for (const [name, value] of [["x", x], ["y", y], ["width", size], ["height", size]]) image.setAttribute(name, value);
  image.removeAttribute("visibility");
}

// Format vertical : ce qui sera coupé est assombri sur l'aperçu.
function renderCropShade() {
  const shade = $("crop-shade");
  if (!studio.video) return;
  const frame = outputFrame();
  if (!frame.cropped) {
    shade.setAttribute("visibility", "hidden");
  } else {
    const { width: W, height: H } = studio.video;
    const set = (id, attrs) => { for (const [k, v] of Object.entries(attrs)) $(id).setAttribute(k, v); };
    set("crop-left", { x: 0, y: 0, width: frame.x, height: H });
    set("crop-right", { x: frame.x + frame.width, y: 0, width: W - frame.x - frame.width, height: H });
    set("crop-border", { x: frame.x, y: 0, width: frame.width, height: H, "stroke-width": W / 400 });
    shade.removeAttribute("visibility");
  }
  // Aperçu exact : l'image calculée a la taille de la vidéo créée.
  const img = $("exact-img");
  img.style.left = frame.cropped ? `${(frame.x / studio.video.width) * 100}%` : "";
  img.style.width = frame.cropped ? `${(frame.width / studio.video.width) * 100}%` : "";
}

function drawOverlay(force = false) {
  if (!studio.video || !studio.style) return;
  const group = $("sub-group");
  const t = currentTime();
  drawMontage(t); // zoom, barre de progression, cadre qui suit le visage (montage.js)
  const index = findCue(t);
  highlightCueInList(index, t);
  if (index < 0) {
    group.setAttribute("visibility", "hidden");
    $("sub-emoji").setAttribute("visibility", "hidden");
    studio.drawnKey = "";
    return;
  }
  const style = studio.style;
  const C = studio.constants;
  const font = studio.fonts[style.font];
  const cue = studio.cues[index];
  const frame = outputFrame(); // les sous-titres sont placés dans la partie gardée
  const W = frame.width;
  const H = frame.height;
  const lines = cueLines(cue, style); // les mots affichés, ligne par ligne
  const scales = wordScales(cue); // mots-clés agrandis
  const em = sizeForLines(lines, style, scales) * W; // taille de police en pixels de la vidéo
  const fs = em * font.line_height; // hauteur de ligne de libass
  const cx = frame.x + W / 2;
  const cy = H * (1 - style.position);
  const spoken = spokenWord(cue, t);
  const active = activeWord(cue, style, t);
  const elapsed = (t - cue.start) * 1000;
  const boxed = style.highlight === "box" && spoken >= 0 && elapsed >= introMs(style);
  const key = `${index}|${spoken}|${boxed}|${studio.styleVersion}|${studio.fontsLoaded}|${frame.x}|${frame.width}`;

  if (force || key !== studio.drawnKey) {
    studio.drawnKey = key;
    drawEmoji(cue, frame);
    const colors = cue.words.map((w) => w.color || "");
    const baselines = lineBaselines(lines.length, style, em, cy);
    const text = $("sub-text");
    const shadowText = $("sub-shadow-text");
    for (const node of [text, shadowText]) {
      node.setAttribute("x", cx);
      node.setAttribute("y", baselines[0].toFixed(2));
      node.setAttribute("font-family", `AT-${style.font}`);
      node.setAttribute("font-size", em.toFixed(2));
    }
    const boxedWord = boxed ? spoken : -1;
    fillText(text, lines, active, spoken, boxedWord, em, style, false, colors, cx, baselines, scales);
    text.setAttribute("fill", cueColor(cue, style));

    // Surligneur : fond arrondi derrière le mot prononcé.
    const wordBoxEl = $("sub-word-box");
    if (boxed) {
      const [x0, y0, x1, y1] = wordBox(lines, spoken, style, em, cx, cy, scales);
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
      const width = widestLine(text); // un seul fond autour de toutes les lignes
      box.setAttribute("x", (cx - width / 2 - pad).toFixed(2));
      box.setAttribute("y", (cy - (lines.length * fs) / 2 - pad).toFixed(2));
      box.setAttribute("width", (width + 2 * pad).toFixed(2));
      box.setAttribute("height", (lines.length * fs + 2 * pad).toFixed(2));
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
        fillText(shadowText, lines, active, spoken, boxedWord, em, style, true, colors, cx, baselines, scales);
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

  let pop = 1;
  if (style.animation === "pop") pop = popScale(elapsed);
  else if (style.animation === "bounce") pop = popScale(elapsed, C.bounce_scales, C.bounce_step_ms);
  // « Glissé » : le sous-titre monte jusqu'à sa place (_slide_tags de subtitles.py).
  const slide = style.animation === "slide" ? C.slide_offset * em * Math.max(0, 1 - Math.max(elapsed, 0) / C.slide_ms) : 0;
  group.setAttribute("transform", `translate(${cx} ${cy + slide}) scale(${pop.toFixed(3)}) translate(${-cx} ${-cy})`);
  const fading = style.animation === "fade" || style.animation === "slide";
  group.setAttribute("opacity", fading ? Math.min(1, Math.max(0, elapsed / C.fade_ms)).toFixed(3) : "1");
}

// Lecture de l'aperçu : les passages qui seront coupés sont sautés.
function skipRemoved() {
  const v = videoEl();
  if (!studio.removed.length || v.paused || studio.broken || $("result-card").dataset.module !== "subtitles") return;
  const t = v.currentTime;
  for (const [start, end] of studio.removed) {
    if (start > t) return;
    if (t < end - 0.03) {
      v.currentTime = end;
      return;
    }
  }
}

function loop() {
  skipRemoved();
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
  const s = (seconds % 60).toFixed(1).padStart(4, "0").replace(".", DECIMAL); // virgule en français
  return `${m}:${s}`;
}

function updateTimeUi() {
  const duration = studio.player ? studio.player.duration : 0;
  const t = currentTime();
  const percent = duration > 0 ? Math.min(100, (t / duration) * 100) : 0;
  // Pendant la lecture (environ 60 fois par seconde) : on ne réécrit que ce qui change.
  const clock = `${formatClock(t)} / ${formatClock(duration)}`;
  if ($("time").textContent !== clock) $("time").textContent = clock;
  if (document.activeElement !== $("seek") && duration > 0) $("seek").value = Math.round((t / duration) * 1000);
  $("playhead").style.left = `${percent}%`;
  $("wave-played").style.clipPath = `inset(0 ${(100 - percent).toFixed(2)}% 0 0)`; // partie déjà lue
  const playPath = videoEl().paused ? "M8 5v14l11-7z" : "M6 5h4v14H6zM14 5h4v14h-4z";
  if ($("play-icon").getAttribute("d") !== playPath) $("play-icon").setAttribute("d", playPath);
  syncTranscript(t); // le texte cliquable suit la lecture (fichiers audio : transcript.js)
  thumbTimeChanged(t); // l'image de la miniature suit le moment choisi (thumbnail.js)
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
  const colors = getComputedStyle(timeline); // la partie lue, dans la couleur du module choisi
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

// Vidéo ouverte sans transcription : la forme d'onde est calculée à part par
// l'application ; elle arrive quelques instants après l'ouverture.
async function loadWave(jobId, view) {
  let data;
  try {
    data = await (await api(`/api/jobs/${jobId}/peaks`)).json();
  } catch {
    return; // la frise reste sans forme d'onde
  }
  if (view !== state.view) return; // un autre projet a été ouvert entre-temps
  if (data.peaks.length) {
    state.result.peaks = data.peaks;
    drawWave();
  } else if (data.pending) {
    setTimeout(() => loadWave(jobId, view), 1000);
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
      overlay.title = over ? tr("Double-clic : modifier le texte · Glisser : changer la hauteur") : "";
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
  applyCueText(index, text); // texte vidé : sous-titre supprimé, comme dans la liste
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
  const view = state.view;
  try {
    const response = await api(`/api/jobs/${state.jobId}/frame`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cues: studio.cues, style: studio.style, time: currentTime(), ...montageBody() }),
    });
    const blob = await response.blob();
    if (!stillShowing(view)) return;
    const url = URL.createObjectURL(blob);
    const img = $("exact-img");
    img.onload = () => URL.revokeObjectURL(url);
    img.onerror = () => URL.revokeObjectURL(url); // image illisible : l'adresse est libérée aussi
    img.src = url;
    img.hidden = false;
    $("exact-label").hidden = false;
    $("player-note").hidden = true;
  } catch (error) {
    if (stillShowing(view)) showError(error.message);
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Repères : les zones de l'image souvent cachées par l'interface des
// applications (boutons, nom, légende, barres), pour placer le sous-titre en
// dehors. Dessinés sur l'aperçu seulement, jamais dans la vidéo. Valeurs
// approximatives (en part de la largeur et de la hauteur d'une vidéo
// verticale) : l'interface varie selon le téléphone et les versions.
// ---------------------------------------------------------------------------

const SAFE_ZONES = {
  tiktok: {
    name: "TikTok",
    zones: [
      { x: 0, y: 0, w: 1, h: 0.1, label: tr("Haut de l'écran") },
      { x: 0.84, y: 0.45, w: 0.16, h: 0.39, label: tr("Boutons") },
      { x: 0, y: 0.76, w: 0.84, h: 0.17, label: tr("Nom, légende") },
      { x: 0, y: 0.93, w: 1, h: 0.07, label: tr("Barre de navigation") },
    ],
  },
  instagram: {
    name: "Instagram Reels",
    zones: [
      { x: 0, y: 0, w: 1, h: 0.08, label: tr("Haut de l'écran") },
      { x: 0.85, y: 0.52, w: 0.15, h: 0.36, label: tr("Boutons") },
      { x: 0, y: 0.78, w: 0.85, h: 0.15, label: tr("Nom, légende, audio") },
      { x: 0, y: 0.93, w: 1, h: 0.07, label: tr("Barre de navigation") },
    ],
  },
  facebook: {
    name: "Facebook Reels",
    zones: [
      { x: 0, y: 0, w: 1, h: 0.1, label: tr("Haut de l'écran") },
      { x: 0.85, y: 0.5, w: 0.15, h: 0.38, label: tr("Boutons") },
      { x: 0, y: 0.76, w: 0.85, h: 0.17, label: tr("Nom, légende") },
      { x: 0, y: 0.93, w: 1, h: 0.07, label: tr("Barre de navigation") },
    ],
  },
  youtube: {
    name: "YouTube Shorts",
    zones: [
      { x: 0, y: 0, w: 1, h: 0.09, label: tr("Haut de l'écran") },
      { x: 0.85, y: 0.5, w: 0.15, h: 0.38, label: tr("Boutons") },
      { x: 0, y: 0.79, w: 0.85, h: 0.13, label: tr("Chaîne, titre") },
      { x: 0, y: 0.92, w: 1, h: 0.08, label: tr("Barre de navigation") },
    ],
  },
};

function renderSafeZones() {
  const svg = $("safe-svg");
  const choice = SAFE_ZONES[$("safe-zone").value];
  if (!studio.video || !choice) {
    svg.setAttribute("hidden", ""); // (un élément SVG n'a pas la propriété « hidden »)
    svg.replaceChildren();
    return;
  }
  svg.setAttribute("viewBox", `0 0 ${studio.video.width} ${studio.video.height}`);
  const frame = outputFrame(); // format vertical : les repères suivent la partie gardée
  const W = frame.width;
  const H = frame.height;
  const make = (tag, attrs) => {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const step = W / 36;
  const defs = make("defs", {});
  const pattern = make("pattern", { id: "safe-hatch", patternUnits: "userSpaceOnUse", width: step, height: step,
    patternTransform: "rotate(45)" });
  pattern.append(make("line", { x1: 0, y1: 0, x2: 0, y2: step, stroke: "rgba(255, 110, 110, 0.55)", "stroke-width": W / 540 }));
  defs.append(pattern);
  svg.replaceChildren(defs);
  const fontSize = W * 0.028;
  for (const zone of choice.zones) {
    const x = frame.x + zone.x * W;
    const y = zone.y * H;
    const w = zone.w * W;
    const h = zone.h * H;
    svg.append(make("rect", { class: "zone", x, y, width: w, height: h, "stroke-width": W / 540 }));
    svg.append(make("rect", { x, y, width: w, height: h, fill: "url(#safe-hatch)" }));
    const label = make("text", { x: x + w / 2, y: y + h / 2, "font-size": fontSize, "text-anchor": "middle",
      "dominant-baseline": "middle", "stroke-width": fontSize / 6 });
    if (w < W * 0.3) { // colonne étroite (boutons) : texte vertical
      label.setAttribute("transform", `rotate(-90 ${x + w / 2} ${y + h / 2})`);
    }
    label.textContent = zone.label;
    svg.append(label);
  }
  const title = make("text", { x: frame.x + W / 2, y: H * 0.05, "font-size": fontSize, "text-anchor": "middle",
    "dominant-baseline": "middle", "stroke-width": fontSize / 6 });
  title.textContent = tr("{name} : zones souvent cachées (repères approximatifs)", { name: choice.name });
  svg.append(title);
  svg.removeAttribute("hidden");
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
  style.max_lines = Number(radioValue("vs-lines")) || 2;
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
  setRadio("vs-lines", String(style.max_lines || 2));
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
    const input = el("input", { type: "color", "data-speaker": String(speaker), "aria-label": tr("Couleur de {name}", { name: speakerName(speaker) }) });
    input.value = ((studio.style.speaker_colors || [])[speaker % 8] || "#ffffff").toLowerCase();
    input.addEventListener("input", () => setStyle(readStyleControls()));
    return el("label", { class: "color-chip" }, input, el("span", { class: "vs-speaker-label", "data-speaker": String(speaker) }, speakerName(speaker)));
  }));
  box.hidden = !$("vs-by-speaker").checked;
}

// Les noms des personnes ont changé (app.js) : étiquettes mises à jour sur place.
function speakerNamesChanged() {
  for (const node of document.querySelectorAll(".vs-speaker-label[data-speaker], .cue-who[data-speaker], .tr-name[data-speaker]")) {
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

// Réglages qui changent la largeur du texte (ou le nombre de lignes), donc le découpage.
const WIDTH_FIELDS = ["font", "size", "uppercase", "highlight", "outline", "box", "max_lines"];

function setStyle(style) {
  const previous = studio.style;
  studio.style = style;
  studio.styleVersion += 1;
  updateStyleLabels();
  updatePresetSelection();
  saveVideoPrefs();
  scheduleCueSave(); // le style est aussi gardé avec la transcription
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
  notice.textContent = trn(shrunk, "{n} sous-titre est affiché un peu plus petit pour tenir dans l'image.",
    "{n} sous-titres sont affichés un peu plus petits pour tenir dans l'image.");
  if (shrunk && studio.edited) notice.textContent += " " + tr("Pour les recouper : onglet « Découpage » › « Recréer les sous-titres ».");
}

// Bouton d'un style (prêt à l'emploi ou enregistré) : l'exemple « Le mot » dans ce style.
function presetButton(preset, label, attrs) {
  const first = tr("Le"); // exemple « Le mot », dans le style
  const sample = el("span", { class: "preset-sample" }, preset.uppercase ? first.toUpperCase() : first);
  sample.style.fontFamily = `"AT-${preset.font}", sans-serif`;
  sample.style.color = preset.color;
  if (preset.box) {
    sample.style.background = hexToRgba(preset.box_color, preset.box_opacity);
    sample.style.padding = "0 4px";
  } else {
    sample.style.textShadow = outlineShadow(Math.max(1.5, preset.outline * 18), preset.outline_color);
  }
  const word = tr("mot");
  const accent = el("span", { class: "preset-sample" }, ` ${preset.uppercase ? word.toUpperCase() : word}`);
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
  return el("button", { class: "preset", type: "button", "aria-pressed": "false",
    title: tr("Style « {name} »", { name: label }), ...attrs },
    el("span", { class: "preset-preview" }, el("span", {}, sample, accent)), el("span", {}, label));
}

function applyStyle(fields) {
  const style = { ...studio.style, ...fields };
  writeStyleControls(style);
  setStyle(style);
}

function renderPresets() {
  $("presets").replaceChildren(...Object.entries(studio.presets).map(([id, preset]) => {
    const button = presetButton(preset, tr(preset.name), { "data-preset": id });
    button.addEventListener("click", () => {
      const { name, ...fields } = preset;
      applyStyle(fields);
    });
    return button;
  }));
  updatePresetSelection();
}

// Entoure le style (prêt à l'emploi ou enregistré) qui correspond exactement aux réglages.
function updatePresetSelection() {
  const style = studio.style;
  for (const button of document.querySelectorAll(".preset")) {
    const source = button.dataset.mine
      ? (studio.myStyles.find((saved) => saved.id === button.dataset.mine) || {}).style
      : studio.presets[button.dataset.preset];
    const { name, ...fields } = source || {};
    const same = Boolean(style) && Object.keys(fields).length > 0 && Object.entries(fields).every(([key, value]) =>
      String(style[key]).toLowerCase() === String(value).toLowerCase());
    button.setAttribute("aria-pressed", String(same));
  }
}

// ---------------------------------------------------------------------------
// Mes styles : réglages des sous-titres enregistrés sous un nom (subtitles.py)
// ---------------------------------------------------------------------------

async function loadMyStyles() {
  try {
    studio.myStyles = (await (await api("/api/subtitle-styles")).json()).mine;
  } catch (error) {
    console.error(error);
  }
  renderMyStyles();
}

function renderMyStyles() {
  $("my-presets").replaceChildren(...studio.myStyles.map((saved) => {
    const button = presetButton(saved.style, saved.name, { "data-mine": saved.id });
    button.addEventListener("click", () => applyStyle(saved.style));
    const remove = el("button", { type: "button", class: "icon-btn preset-delete", title: tr("Supprimer ce style"),
      "aria-label": tr("Supprimer le style « {name} »", { name: saved.name }) }, icon("trash"));
    remove.addEventListener("click", () => deleteSubtitleStyle(saved));
    return el("div", { class: "preset-wrap" }, button, remove);
  }));
  $("my-presets-empty").hidden = studio.myStyles.length > 0;
  updatePresetSelection();
}

function openSubtitleStyleDialog() {
  const selected = document.querySelector('#my-presets .preset[aria-pressed="true"]');
  const current = selected ? studio.myStyles.find((s) => s.id === selected.dataset.mine) : null;
  $("vs-style-name").value = current ? current.name : "";
  $("vs-style-error").hidden = true;
  $("vs-style-dialog").showModal();
  $("vs-style-name").focus();
}

async function saveSubtitleStyle() {
  const name = $("vs-style-name").value.trim();
  if (!name) {
    $("vs-style-error").textContent = tr("Donnez un nom au style.");
    $("vs-style-error").hidden = false;
    return;
  }
  $("vs-style-ok").disabled = true;
  try {
    const data = await (await api("/api/subtitle-styles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, style: studio.style }),
    })).json();
    studio.myStyles = data.mine;
    $("vs-style-dialog").close();
    renderMyStyles();
    showToast(tr("Style « {name} » enregistré : il est dans « Mes styles ».", { name: data.style.name }));
  } catch (error) {
    $("vs-style-error").textContent = error.message;
    $("vs-style-error").hidden = false;
  } finally {
    $("vs-style-ok").disabled = false;
  }
}

async function deleteSubtitleStyle(saved) {
  if (!(await askConfirm(tr("Supprimer le style « {name} » ?", { name: saved.name }),
    tr("Les vidéos déjà créées ne changent pas."), tr("Supprimer")))) return;
  try {
    const data = await (await api(`/api/subtitle-styles/${encodeURIComponent(saved.id)}`, { method: "DELETE" })).json();
    studio.myStyles = data.mine;
    renderMyStyles();
  } catch (error) {
    showError(error.message);
  }
}

// ---------------------------------------------------------------------------
// Création de la vidéo : format vertical (recadrage) et coupe des blancs
// ---------------------------------------------------------------------------

// Recadrage envoyé à l'application (null : la vidéo garde son format).
function cropRequest() {
  return studio.crop.enabled && canCrop() ? { position: studio.crop.position, follow: montage.follow } : null;
}

function cropLabel(position) {
  if (position <= 0.02) return tr("À gauche");
  if (position >= 0.98) return tr("À droite");
  if (Math.abs(position - 0.5) <= 0.02) return tr("Au centre");
  return tr("{percent} %", { percent: Math.round(position * 100) });
}

function renderVideoOptions() {
  const possible = canCrop();
  $("vs-crop-wrap").hidden = !possible;
  $("vs-crop").checked = studio.crop.enabled;
  $("vs-crop-pos-wrap").hidden = !(possible && studio.crop.enabled);
  $("vs-crop-pos").value = Math.round(studio.crop.position * 100);
  $("vs-crop-pos-value").textContent = cropLabel(studio.crop.position);
  setRadio("vs-silence", String(studio.cutSettings.silence));
  $("vs-fillers").checked = studio.cutSettings.fillers;
  renderFollowOption(); // « Suivre le visage » (montage.js)
  paintRanges();
}

function cropChanged() {
  studio.crop.enabled = $("vs-crop").checked;
  studio.crop.position = Number($("vs-crop-pos").value) / 100;
  if (state.jobId) {
    studio.cropPositions[state.jobId] = studio.crop.position;
    const ids = Object.keys(studio.cropPositions);
    if (ids.length > 100) delete studio.cropPositions[ids[0]]; // les plus anciens projets sont oubliés
  }
  saveVideoPrefs();
  renderVideoOptions();
  renderCropShade();
  renderSafeZones();
  renderLogo();
  hideExact();
  drawOverlay(true);
  if (montage.follow && studio.crop.enabled && !montage.track.length && montage.trackState !== "loading") loadTrack();
}

function cutsChanged() {
  studio.cutSettings = { silence: Number(radioValue("vs-silence")) || 0, fillers: $("vs-fillers").checked };
  saveVideoPrefs();
  loadCuts();
}

// Passages qui seront retirés (cuts.py), pour la frise et la lecture de l'aperçu.
async function loadCuts() {
  const request = ++studio.cutRequest;
  const { silence, fillers } = studio.cutSettings;
  if (!studio.video || !state.jobId || (!silence && !fillers && !montage.manual.length && !montage.trim)) {
    studio.removed = [];
    renderCuts();
    return;
  }
  try {
    const data = await (await api(`/api/jobs/${state.jobId}/cuts`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cutsRequest()), // avec les coupes à la main et l'extrait gardé (montage.js)
    })).json();
    if (request !== studio.cutRequest) return; // une demande plus récente est en cours
    studio.removed = data.removed;
  } catch (error) {
    if (request !== studio.cutRequest) return;
    console.error(error); // (vidéo sans transcription, fichier disparu…) : rien n'est coupé
    studio.removed = [];
  }
  renderCuts();
}

function renderCuts() {
  const duration = studio.player ? studio.player.duration : 0;
  $("timeline-cuts").replaceChildren(...(duration ? studio.removed : []).map(([start, end]) => {
    const mark = el("span", { title: tr("Passage coupé dans la vidéo créée") });
    mark.style.left = `${(start / duration) * 100}%`;
    mark.style.width = `${((end - start) / duration) * 100}%`;
    return mark;
  }));
  const notice = $("cut-notice");
  const { silence, fillers } = studio.cutSettings;
  notice.hidden = !studio.video || (!silence && !fillers && !studio.removed.length);
  drawOverlay(true); // la barre de progression suit la nouvelle durée
  if (notice.hidden) return;
  if (!studio.removed.length) {
    notice.textContent = tr("Aucun passage à couper avec ces réglages.");
    return;
  }
  const total = studio.removed.reduce((sum, [start, end]) => sum + end - start, 0);
  notice.textContent = `${trn(studio.removed.length, "{n} passage coupé.", "{n} passages coupés.")} ${
    tr("La vidéo créée durera {duration} au lieu de {original}.", {
      duration: formatClock(Math.max(0, duration - total)), original: formatClock(duration) })}`;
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
    if (studio.edited) {
      pushUndo(); // un nouveau découpage remplace des corrections : on pourra revenir
      studio.cuesDirty = true; // plus de corrections : l'application le note
    }
    studio.cues = data.cues;
    studio.cuesVersion += 1;
    studio.edited = false;
    studio.colorsIndex = -1;
    studio.emojiIndex = -1;
    renderCueList();
    drawOverlay(true);
    updateShrinkNotice();
    if (studio.cuesDirty) scheduleCueSave();
  } catch (error) {
    if (request === studio.cueRequest) showError(error.message);
  }
}

function markEdited() {
  studio.cuesVersion += 1;
  montage.zoomSpans = null; // horaires ou zooms ont pu changer : recalculés (montage.js)
  studio.edited = true;
  studio.cuesDirty = true;
  studio.listWord = null; // le texte affiché dans la liste a pu changer
  hideExact();
  renderTimeline();
  drawOverlay(true);
  updateShrinkNotice();
  scheduleCueSave();
}

// ---------------------------------------------------------------------------
// Sous-titres corrigés et style, gardés avec la transcription (serveur et
// historique) : à la réouverture, on retrouve son travail.
// ---------------------------------------------------------------------------

function scheduleCueSave() {
  if (!state.jobId || !studio.video) return;
  studio.saveFor = state.jobId;
  clearTimeout(studio.saveTimer);
  studio.saveTimer = setTimeout(saveCues, 700);
}

async function saveCues() {
  clearTimeout(studio.saveTimer);
  studio.saveTimer = null;
  const jobId = studio.saveFor;
  if (!jobId) return;
  const body = { style: studio.style };
  const wasDirty = studio.cuesDirty;
  if (wasDirty) body.cues = studio.edited ? studio.cues : null; // null : plus de corrections
  studio.cuesDirty = false;
  try {
    await api(`/api/jobs/${jobId}/cues`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (error) {
    showError(tr("Les sous-titres corrigés n'ont pas pu être enregistrés : {message}", { message: error.message }));
    if (wasDirty && jobId === state.jobId) studio.cuesDirty = true; // on réessaiera au prochain changement
  }
}

// ---------------------------------------------------------------------------
// Texte d'un sous-titre corrigé à la main : reporté dans la transcription
// (texte exporté), avec de quoi annuler (review.py : edit, restore).
// ---------------------------------------------------------------------------

// Nouveau texte tapé pour un sous-titre (dans la liste ou directement sur la
// vidéo). Vide : le sous-titre est supprimé (ses mots restent dans le texte).
function applyCueText(index, text) {
  const cue = studio.cues[index];
  if (!cue) return;
  const ids = cueWordIds(cue);
  const entry = pushUndo();
  if (!text.trim()) {
    studio.cues.splice(index, 1);
    studio.colorsIndex = -1;
    studio.emojiIndex = -1;
    reviewCueEdited(ids); // les mots à vérifier de ce sous-titre ont été vus
  } else {
    setCueText(cue, text);
    syncCueText(cue, ids, cue.text, entry);
  }
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  markEdited();
}

async function syncCueText(cue, ids, text, entry) {
  if (!ids.length || !state.jobId) return;
  const jobId = state.jobId;
  const view = state.view;
  try {
    const response = await api(`/api/jobs/${jobId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "edit", ids, text, remove_punctuation: $("vc-punct").checked }),
    });
    const data = await response.json();
    if (!stillShowing(view)) return;
    for (const change of data.changes) {
      const sameIds = change.words.length === cue.words.length && change.words.every((w, i) => w.id === cue.words[i].id);
      if (sameIds) continue; // corrigé mot pour mot : les mots gardent leur numéro
      // Le nombre de mots a changé : les nouveaux mots (et leurs numéros) prennent la place.
      cue.words = change.words.filter((w) => w.text).map((w) => {
        const start = Math.min(Math.max(w.start, cue.start), cue.end);
        return { id: w.id, start, end: Math.min(Math.max(w.end, start), cue.end), text: w.text };
      });
      cue.text = cue.words.map((w) => w.text).join(" ");
      const index = studio.cues.indexOf(cue);
      const item = $("cue-list").children[index];
      if (item) item.replaceWith(cueItem(cue, index));
      studio.cuesDirty = true;
      scheduleCueSave();
    }
    attachTranscriptOps(entry, data.changes);
    setDoubts(data);
  } catch (error) {
    if (!stillShowing(view)) return;
    showError(tr("La correction n'a pas pu être reportée dans le texte : {message}", { message: error.message }));
    loadDoubts();
  }
}

// Un état « annuler » retient aussi comment remettre le texte de la
// transcription comme avant (undo) ou comme après (redo).
function attachTranscriptOps(entry, changes) {
  if (!entry || !changes || !changes.length) return;
  const ops = entry.transcript || { undo: [], redo: [] };
  ops.undo = [...changes].reverse().map((c) => c.undo).concat(ops.undo);
  ops.redo = ops.redo.concat(changes.map((c) => c.redo));
  entry.transcript = ops;
}

async function applyTranscriptOps(items) {
  if (!items || !items.length || !state.jobId) return;
  const view = state.view;
  try {
    const response = await api(`/api/jobs/${state.jobId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "restore", items }),
    });
    const data = await response.json();
    if (stillShowing(view)) setDoubts(data);
  } catch (error) {
    if (!stillShowing(view)) return;
    showError(tr("Le texte n'a pas pu être remis comme avant : {message}", { message: error.message }));
    loadDoubts();
  }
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

// Renvoie l'état enregistré : on peut y attacher ensuite de quoi annuler
// dans la transcription (attachTranscriptOps).
function pushUndo(entry = snapshot()) {
  studio.undo.push(entry);
  if (studio.undo.length > UNDO_LIMIT) studio.undo.shift();
  studio.redo = [];
  updateUndoButtons();
  return entry;
}

function restoreSnapshot(saved) {
  studio.cues = saved.cues;
  studio.cuesVersion += 1;
  studio.edited = saved.edited;
  studio.cuesDirty = true;
  studio.listWord = null;
  studio.colorsIndex = -1;
  studio.emojiIndex = -1;
  closeSubtitleEditor(false);
  hideExact();
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  refreshCueMarks();
  drawOverlay(true);
  updateShrinkNotice();
  updateUndoButtons();
  scheduleCueSave();
}

function undoEdit() {
  if (!studio.undo.length) return;
  const entry = studio.undo.pop();
  studio.redo.push({ ...snapshot(), transcript: entry.transcript });
  restoreSnapshot(entry);
  if (entry.transcript) applyTranscriptOps(entry.transcript.undo);
}

function redoEdit() {
  if (!studio.redo.length) return;
  const entry = studio.redo.pop();
  studio.undo.push({ ...snapshot(), transcript: entry.transcript });
  restoreSnapshot(entry);
  if (entry.transcript) applyTranscriptOps(entry.transcript.redo);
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
  for (const span of $("transcript").querySelectorAll(".w.found")) span.classList.remove("found");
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
    list.replaceChildren(el("li", { class: "search-none" }, tr("Aucun passage ne correspond.")));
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
  if (!studio.video) {
    highlightTranscriptMatch(match.ids); // texte cliquable (transcript.js)
    return;
  }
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
  if (!cue.emoji && next.emoji) cue.emoji = next.emoji;
  if (next.zoom) cue.zoom = true;
  cue.text = cue.words.map((w) => w.text).join(" ");
  studio.cues.splice(index + 1, 1);
}

function formatSeconds(seconds) {
  return `${seconds.toFixed(1).replace(".", DECIMAL)} s`; // virgule en français
}

// Couleur de la personne qui parle (la même que dans l'export), ou null.
function speakerColor(cue) {
  if (!state.result || !state.result.has_speakers || cue.speaker === null || cue.speaker === undefined) return null;
  return SPEAKER_COLORS[cue.speaker % SPEAKER_COLORS.length];
}

function cueItem(cue, index) {
  const actionButton = (action, label, name, extra = "") =>
    el("button", { type: "button", class: `icon-btn ${extra}`, "data-action": action, title: label, "aria-label": label }, icon(name));
  const time = el("button", { class: "cue-time", type: "button", "data-action": "seek", title: tr("Aller à ce moment") },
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
  const text = el("input", { class: "cue-text", type: "text", value: cue.text, "aria-label": tr("Texte du sous-titre {n}", { n: index + 1 }) });
  const start = el("input", { class: "cue-start", type: "number", step: "0.05", min: "0", value: cue.start.toFixed(2), "aria-label": tr("Début (secondes)") });
  const end = el("input", { class: "cue-end", type: "number", step: "0.05", min: "0", value: cue.end.toFixed(2), "aria-label": tr("Fin (secondes)") });
  // « De … à … s » : les deux champs prennent la place de {start} et {end}.
  const [from, to, unit] = tr("De {start} à {end} s").split(/\{start\}|\{end\}/);
  const times = el("div", { class: "cue-times" }, from, start, to, end, unit);
  const emojiButton = cue.emoji
    ? el("button", { type: "button", class: "icon-btn cue-emoji", "data-action": "emoji", title: tr("Changer l'emoji"),
      "aria-label": tr("Changer l'emoji") }, el("img", { src: `/static/emojis/${cue.emoji}.png`, alt: "" }))
    : actionButton("emoji", tr("Ajouter un emoji"), "smile");
  const side = el("div", { class: "cue-side" },
    el("span", { class: "cue-actions" },
      emojiButton,
      actionButton("colors", tr("Mettre un mot en valeur (couleur, taille)"), "brush"),
      actionButton("zoom", cue.zoom ? tr("Retirer le zoom") : tr("Zoomer sur l'image pendant ce sous-titre"), "zoom",
        cue.zoom ? "cue-zoom on" : "cue-zoom"),
      actionButton("cut", cueIsCut(cue) ? tr("Remettre ce passage dans la vidéo") : tr("Retirer ce passage de la vidéo"),
        "cutout", cueIsCut(cue) ? "cue-cut on" : "cue-cut"),
      actionButton("split", tr("Couper en deux sous-titres"), "split"),
      actionButton("merge", tr("Fusionner avec le sous-titre suivant"), "merge"),
      actionButton("delete", tr("Supprimer ce sous-titre"), "trash", "danger")),
    el("span", { class: "cue-dur" }, formatSeconds(cue.end - cue.start)));
  const karaoke = el("div", { class: "cue-karaoke", "aria-hidden": "true" });
  const item = el("li", { class: "cue", "data-index": String(index) },
    time, el("div", { class: "cue-main" }, text, karaoke, times), side);
  const colored = cue.words.some((w) => w.color || w.big);
  if (colored) item.classList.add("colored"); // mots en couleur ou agrandis : montrés ainsi
  if (cue.emoji) item.classList.add("has-emoji"); // le bouton emoji reste visible
  if (cue.zoom) item.classList.add("has-zoom"); // le bouton zoom aussi
  if (cueIsCut(cue)) item.classList.add("cut"); // passage retiré de la vidéo créée (montage.js)
  else if (cueOutsideTrim(cue)) item.classList.add("outside"); // en dehors de l'extrait gardé
  if (cue.words.some((w) => doubtOfWord(w.id) >= 0)) item.classList.add("marked"); // mots à vérifier, soulignés (review.js)
  if (colored || item.classList.contains("marked")) karaoke.replaceChildren(...cueWordSpans(cue, -1));
  if (index === studio.colorsIndex) {
    item.classList.add("coloring");
    item.append(colorPanel(cue));
  } else if (index === studio.emojiIndex) {
    item.classList.add("coloring");
    item.append(emojiPanel(cue));
  }
  return item;
}

// Panneau sous un sous-titre : les emojis proposés (emojis.py), et « Sans emoji ».
function emojiPanel(cue) {
  const grid = el("div", { class: "emoji-grid" }, ...studio.emojis.map((emoji) =>
    el("button", { type: "button", class: "emoji-choice", "data-emoji": emoji.code, title: emoji.char,
      "aria-label": tr("Emoji {emoji}", { emoji: emoji.char }), "aria-pressed": String(cue.emoji === emoji.code) },
    el("img", { src: `/static/emojis/${emoji.code}.png`, alt: "", loading: "lazy" }))));
  const none = el("button", { type: "button", class: "btn quiet small", "data-emoji": "", "aria-pressed": String(!cue.emoji) },
    tr("Sans emoji"));
  return el("div", { class: "cue-colors cue-emojis" }, grid,
    el("div", { class: "cue-colors-row" }, none,
      el("span", { class: "hint" }, tr("L'emoji s'affiche au-dessus du sous-titre, pendant toute sa durée."))));
}

// Emoji choisi pour un sous-titre (vide : aucun).
function setCueEmoji(index, code) {
  const cue = studio.cues[index];
  if (!cue || (cue.emoji || "") === code) return;
  pushUndo();
  if (code) cue.emoji = code;
  else delete cue.emoji;
  studio.emojiIndex = -1;
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  markEdited();
}

// Couleurs proposées pour un mot (celles des styles prêts à l'emploi, et blanc).
const WORD_PALETTE = ["#FFE14D", "#2EE86B", "#39FF14", "#4DE1FF", "#00E5FF", "#FF5E5E", "#FF8AD8", "#8B3DFF", "#FFB347", "#FFFFFF"];

// Panneau sous un sous-titre : une couleur à choisir, puis les mots à cliquer.
function colorPanel(cue) {
  const selected = studio.wordColor;
  const row = el("div", { class: "cue-colors-row" }, el("span", { class: "cue-colors-label" }, tr("Couleur")));
  for (const color of WORD_PALETTE) {
    const swatch = el("button", { type: "button", class: "swatch", "data-swatch": color, title: color,
      "aria-label": tr("Couleur {color}", { color }), "aria-pressed": String(color === selected) });
    swatch.style.setProperty("--swatch", color);
    row.append(swatch);
  }
  const custom = el("label", { class: "swatch custom", title: tr("Autre couleur…"),
    "aria-pressed": String(Boolean(selected) && !WORD_PALETTE.includes(selected)) });
  const input = el("input", { type: "color", "aria-label": tr("Autre couleur") });
  input.value = (selected && !WORD_PALETTE.includes(selected) ? selected : "#ffe14d").toLowerCase();
  input.addEventListener("input", () => {
    studio.wordColor = input.value.toUpperCase();
    saveVideoPrefs();
    for (const node of row.querySelectorAll("[data-swatch]")) node.setAttribute("aria-pressed", "false");
    custom.setAttribute("aria-pressed", "true");
  });
  custom.append(input);
  row.append(custom, el("button", { type: "button", class: "swatch none", "data-swatch": "", title: tr("Retirer la couleur"),
    "aria-label": tr("Retirer la couleur"), "aria-pressed": String(selected === "") }, icon("close")));
  row.append(el("button", { type: "button", class: "chip-toggle", "data-big": "", "aria-pressed": String(studio.wordBig),
    title: tr("Les mots cliqués sont aussi affichés plus gros (mots-clés)") }, tr("Plus gros")));
  const chips = el("div", { class: "word-chips" }, ...cue.words.map((word, i) => {
    const classes = ["word-chip"];
    if (word.color) classes.push("colored");
    if (word.big) classes.push("big");
    const chip = el("button", { type: "button", class: classes.join(" "), "data-chip": String(i),
      title: word.color || word.big
        ? tr("« {word} » est mis en valeur. Cliquez pour changer ou retirer sa mise en valeur.", { word: word.text })
        : tr("Mettre « {word} » en valeur", { word: word.text }) },
      shownText(word.text, studio.style));
    if (word.color) chip.style.setProperty("--chip", word.color);
    return chip;
  }));
  return el("div", { class: "cue-colors" }, row, chips,
    el("span", { class: "hint" }, tr("Choisissez une couleur (et « Plus gros » pour un mot-clé), puis cliquez sur les mots : ils gardent cette mise en valeur dans la vidéo, même pendant qu'ils sont prononcés. Un second clic la retire.")));
}

// Clic sur un mot du panneau : il prend la couleur et la taille choisies ;
// s'il les a déjà, il les perd.
function paintWord(index, wordIndex) {
  const cue = studio.cues[index];
  const word = cue && cue.words[wordIndex];
  if (!word) return;
  const already = (word.color || "") === studio.wordColor && Boolean(word.big) === studio.wordBig;
  const color = already ? "" : studio.wordColor;
  const big = already ? false : studio.wordBig;
  if ((word.color || "") === color && Boolean(word.big) === big) return;
  pushUndo();
  if (color) word.color = color;
  else delete word.color;
  if (big) word.big = true;
  else delete word.big;
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  markEdited();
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
    if (word.big) classes.push("big"); // mot-clé agrandi
    const span = el("span", classes.length ? { class: classes.join(" ") } : {}, word.text);
    if (word.color) span.style.color = word.color; // mot mis en couleur à la main
    parts.push(span);
  });
  return parts;
}

function renderCueList() {
  montage.zoomSpans = null; // les zooms sont recalculés (montage.js)
  const list = $("cue-list");
  list.replaceChildren(...studio.cues.map(cueItem));
  studio.listIndex = -1;
  const n = studio.cues.length;
  $("cue-count").textContent = trn(n, "{n} sous-titre", "{n} sous-titres");
  renderTimeline();
  renderThumbRender(); // « Avec les sous-titres » du module Miniature (thumbnail.js)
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
  bar.replaceChildren(el("span", { class: "label" }, tr("Personnes")), ...speakers.map((speaker) => {
    const dot = el("span", { class: "dot" });
    dot.style.background = SPEAKER_COLORS[speaker % SPEAKER_COLORS.length];
    return el("label", { class: "speaker-chip", title: tr("Le nom sert aussi aux exports du texte") }, dot, nameInput(speaker));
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
      if (oldCue && (old.classList.contains("marked") || old.classList.contains("colored"))) {
        old.querySelector(".cue-karaoke").replaceChildren(...cueWordSpans(oldCue, -1));
      }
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
  const emoji = event.target.closest("[data-emoji]");
  if (emoji) {
    setCueEmoji(Number(emoji.closest(".cue").dataset.index), emoji.dataset.emoji);
    return;
  }
  const bigToggle = event.target.closest("[data-big]");
  if (bigToggle) { // les mots cliqués seront aussi agrandis, ou non
    studio.wordBig = !studio.wordBig;
    bigToggle.setAttribute("aria-pressed", String(studio.wordBig));
    saveVideoPrefs();
    return;
  }
  const swatch = event.target.closest("[data-swatch]");
  if (swatch) { // couleur choisie pour les mots
    studio.wordColor = swatch.dataset.swatch;
    saveVideoPrefs();
    for (const node of swatch.parentElement.querySelectorAll("[aria-pressed]")) {
      node.setAttribute("aria-pressed", String(node === swatch));
    }
    return;
  }
  const chip = event.target.closest("[data-chip]");
  if (chip) {
    paintWord(Number(chip.closest(".cue").dataset.index), Number(chip.dataset.chip));
    return;
  }
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const index = Number(button.closest(".cue").dataset.index);
  const action = button.dataset.action;
  if (action === "seek") {
    videoEl().pause();
    seekTo(studio.cues[index].start + 0.01);
    return;
  }
  if (action === "colors" || action === "emoji") { // ouvre ou ferme le panneau « mots en valeur » ou « emoji »
    const key = action === "colors" ? "colorsIndex" : "emojiIndex";
    const open = studio[key] !== index;
    studio.colorsIndex = -1;
    studio.emojiIndex = -1;
    if (open) studio[key] = index;
    const scroll = $("cue-list").scrollTop;
    renderCueList();
    $("cue-list").scrollTop = scroll;
    return;
  }
  if (action === "cut") { // passage retiré de la vidéo créée, ou remis (montage.js)
    toggleCueCut(index);
    return;
  }
  pushUndo();
  studio.colorsIndex = -1;
  studio.emojiIndex = -1;
  if (action === "zoom") {
    if (studio.cues[index].zoom) delete studio.cues[index].zoom;
    else studio.cues[index].zoom = true;
  } else if (action === "split") splitCue(index);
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
  if (event.target.classList.contains("cue-text")) {
    if (event.target.value.trim() === cue.text) return; // rien n'a changé
    applyCueText(index, event.target.value); // reporté dans le texte exporté
    return;
  }
  // Horaires modifiés : l'état d'avant est gardé seulement s'ils sont acceptés
  const before = snapshot();
  const start = Number(item.querySelector(".cue-start").value);
  const end = Number(item.querySelector(".cue-end").value);
  const accepted = setCueTimes(index, start, end);
  if (!accepted) showError(tr("Horaires impossibles : le sous-titre doit durer au moins 0,1 seconde, sans chevaucher ses voisins."));
  item.querySelector(".cue-start").value = cue.start.toFixed(2);
  item.querySelector(".cue-end").value = cue.end.toFixed(2);
  item.querySelector(".cue-time").textContent = formatCueTime(cue.start);
  item.querySelector(".cue-dur").textContent = formatSeconds(cue.end - cue.start);
  if (!accepted) return;
  pushUndo(before);
  markEdited();
}

function onCueListFocus(event) {
  if (!event.target.classList.contains("cue-text")) return;
  const cue = studio.cues[Number(event.target.closest(".cue").dataset.index)];
  if (cue && videoEl().paused) seekTo(cue.start + 0.01);
  const doubt = cue ? cue.words.map((w) => doubtOfWord(w.id)).find((d) => d >= 0) : undefined;
  if (doubt !== undefined) showDoubt(doubt, false); // la carte « À vérifier » montre ce mot
}

// ---------------------------------------------------------------------------
// Mise en valeur automatique : mots-clés et emojis proposés par l'application
// (keywords.py, emojis.py) ; Annuler permet d'y revenir.
// ---------------------------------------------------------------------------

async function suggestFor(kind) {
  const cues = studio.cues;
  const response = await api(`/api/jobs/${state.jobId}/suggest`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, cues }),
  });
  const data = await response.json();
  return cues === studio.cues ? data[kind] : null; // null : les sous-titres ont changé entre-temps
}

async function autoMark(kind) {
  if (!studio.cues.length || !studio.style) return;
  const button = $(`auto-${kind}-btn`);
  button.disabled = true;
  try {
    const found = await suggestFor(kind);
    if (!found) return;
    const usable = (kind === "zooms" ? found.map((c) => [c, true]) : found)
      .filter(([c, value]) => studio.cues[c] && (kind !== "keywords" || studio.cues[c].words[value]));
    if (!usable.length) {
      showToast({
        keywords: tr("Aucun mot-clé à proposer : les sous-titres ont déjà un mot mis en valeur, ou aucun mot ne se distingue."),
        emojis: tr("Aucun emoji à proposer : aucun mot des sous-titres n'en évoque un."),
        zooms: tr("Aucun zoom à proposer : aucun moment fort ne se distingue, ou ils ont déjà un zoom."),
      }[kind]);
      return;
    }
    pushUndo();
    const color = studio.wordColor || studio.style.highlight_color.toUpperCase();
    for (const [c, value] of usable) {
      if (kind === "emojis") {
        studio.cues[c].emoji = value;
      } else if (kind === "zooms") {
        studio.cues[c].zoom = true;
      } else {
        const word = studio.cues[c].words[value];
        word.color = color;
        word.big = true;
      }
    }
    studio.colorsIndex = -1;
    studio.emojiIndex = -1;
    const scroll = $("cue-list").scrollTop;
    renderCueList();
    $("cue-list").scrollTop = scroll;
    markEdited();
    showToast({
      keywords: trn(usable.length, "{n} mot-clé mis en valeur.", "{n} mots-clés mis en valeur."),
      emojis: trn(usable.length, "{n} emoji ajouté.", "{n} emojis ajoutés."),
      zooms: trn(usable.length, "{n} zoom ajouté.", "{n} zooms ajoutés."),
    }[kind], tr("Annuler"), undoEdit);
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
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
  const name = ($("result-file").textContent.replace(/\.[^.]+$/, "") || tr("sous-titres")) + ".srt";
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

// Boutons « Créer la vidéo » (module Sous-titres) et « Créer la vidéo avec la
// miniature » (module Miniature) : une seule vidéo à la fois, et pas sans le fichier.
function setRenderBusy(busy) {
  const missing = !(state.result && state.result.has_file);
  $("render-btn").disabled = busy || missing;
  $("tb-render-btn").disabled = busy || missing;
}

// `options` (module Miniature) : `cues`, les sous-titres à incruster (aucun
// possible), et `intro`, la miniature au début ; sinon, ceux du module Sous-titres.
async function startRender(options = {}) {
  const intro = options.intro ?? thumbnailIntroWanted(); // miniature au tout début de la vidéo (thumbnail.js)
  const cues = options.cues ?? studio.cues;
  if (!cues.length && !intro) return;
  const jobId = state.jobId; // le projet peut changer pendant la préparation : on s'arrête alors
  const view = state.view;
  videoEl().pause();
  prepareNotifications();
  setRenderBusy(true);
  $("render-notice").hidden = true;
  const hardware = Boolean(studio.hardware && studio.useHardware);
  try {
    // Format vertical et coupes : réglages de l'onglet Style, « Création de la vidéo ».
    const body = { cues, style: studio.style, hardware, ...montageBody() }; // (montage.js)
    if (intro) {
      try {
        const seconds = await prepareIntro(jobId, view); // la miniature, au format de la vidéo, envoyée à l'application
        if (seconds === undefined || !stillShowing(view)) return; // un autre projet a été ouvert
        if (seconds !== null) body.intro = seconds;
      } catch (error) {
        if (!stillShowing(view)) return;
        throw new Error(tr("La miniature du début de la vidéo n'a pas pu être préparée : {message}", { message: error.message }));
      }
    }
    await api(`/api/jobs/${jobId}/render`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!stillShowing(view)) return; // la création continue : on la retrouve en rouvrant le projet
    studio.rendering = true;
    $("render-progress").hidden = false;
    $("render-cancel").disabled = false;
    setRenderProgress(0, hardware ? tr("Création de la vidéo (carte graphique)…") : tr("Création de la vidéo…"));
    pollRender();
  } catch (error) {
    if (!stillShowing(view)) return;
    setRenderBusy(false);
    showRenderNotice(error.message, "error");
  }
}

function setRenderProgress(fraction, stage) {
  const percent = Math.floor(Math.max(0, Math.min(fraction, 1)) * 100);
  $("render-bar").style.width = `${percent}%`;
  $("render-percent").textContent = tr("{percent} %", { percent }); // « 50 % » en français, « 50% » en anglais
  $("render-stage").textContent = stage;
}

async function pollRender() {
  clearTimeout(studio.renderTimer);
  const jobId = state.jobId;
  const view = state.view;
  let render;
  try {
    render = await (await api(`/api/jobs/${jobId}/render`)).json();
  } catch (error) {
    if (stillShowing(view)) studio.renderTimer = setTimeout(pollRender, 1500);
    return;
  }
  if (!stillShowing(view)) return;
  if (render.status === "en_cours" || render.status === "en_attente") {
    setRenderProgress(render.progress, render.eta_seconds
      ? tr("Création de la vidéo · encore {eta}", { eta: formatEta(render.eta_seconds) })
      : trc("progression", "Création de la vidéo")); // (« Création de la vidéo » est aussi un titre de l'onglet Style)
    studio.renderTimer = setTimeout(pollRender, 700);
    return;
  }
  studio.rendering = false;
  $("render-progress").hidden = true;
  setRenderBusy(false);
  showRenderResult(render, jobId, true);
}

// Transcription rouverte : une vidéo encore en cours de création (l'utilisateur
// est revenu à l'accueil entre-temps), ou créée mais pas encore enregistrée,
// est retrouvée.
async function resumeRender() {
  const jobId = state.jobId;
  const view = state.view;
  let render;
  try {
    render = await (await api(`/api/jobs/${jobId}/render`)).json();
  } catch {
    return; // aucune vidéo créée pour cette transcription
  }
  if (!stillShowing(view)) return;
  if (render.status === "en_cours" || render.status === "en_attente") {
    studio.rendering = true;
    setRenderBusy(true);
    $("render-progress").hidden = false;
    $("render-cancel").disabled = false;
    setRenderProgress(render.progress, tr("Création de la vidéo…"));
    pollRender();
  } else if (render.status === "termine" && render.size > 0) {
    showRenderResult(render, jobId, false);
  }
}

// Vidéo terminée (ou en échec) : bouton pour l'enregistrer. `notify` : prévenir
// l'utilisateur (son, notification), sauf pour une vidéo retrouvée en rouvrant.
function showRenderResult(render, jobId, notify) {
  if (render.status === "termine") {
    const save = el("button", { class: "btn primary", type: "button" }, tr("Enregistrer la vidéo ({size})", { size: formatBytes(render.size) }));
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
    const ready = render.hardware_used
      ? tr("Vidéo prête (carte graphique) : « {file} »", { file: render.filename })
      : tr("Vidéo prête : « {file} »", { file: render.filename });
    const parts = [icon("check"), el("span", {}, ready), save];
    if (render.note) parts.push(el("span", { class: "hint" }, tr(render.note))); // message du serveur
    showRenderNotice(parts, "success");
    if (notify) notifyDone(tr("Vidéo prête"), render.filename);
  } else if (render.status === "erreur") {
    showRenderNotice(tr(render.error) || tr("La vidéo n'a pas pu être créée."), "error"); // message du serveur
    if (notify) notifyDone(tr("La vidéo n'a pas pu être créée"), tr(render.error));
  }
}

// Carte graphique utilisable pour créer la vidéo (détectée par l'application).
async function loadEncoders() {
  try {
    const data = await (await api("/api/encoders")).json();
    studio.hardware = data.hardware ? { profile: data.hardware, name: data.name } : null;
  } catch (error) {
    console.error(error);
    studio.hardware = null;
  }
  renderHardwareOption();
}

function renderHardwareOption() {
  const input = $("vs-hardware");
  const hint = $("hw-hint");
  if (studio.hardware === undefined) {
    hint.textContent = tr("Recherche d'une carte graphique compatible…");
    input.disabled = true;
  } else if (!studio.hardware) {
    hint.textContent = tr("Aucune carte graphique compatible : la vidéo est créée par le processeur.");
    input.disabled = true;
    input.checked = false;
  } else {
    hint.textContent = tr("{name} : création bien plus rapide, qualité équivalente.", { name: tr(studio.hardware.name) });
    input.disabled = false;
    input.checked = studio.useHardware;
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
    localStorage.setItem(VIDEO_PREFS_KEY, JSON.stringify({
      style: studio.style, cutting: cuttingOptions(), hardware: studio.useHardware, word_color: studio.wordColor,
      safe_zone: $("safe-zone").value, word_big: studio.wordBig, vertical: studio.crop.enabled,
      crop_positions: studio.cropPositions, cuts: studio.cutSettings,
    }));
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
    studio.emojis = data.emojis || [];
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
  if (prefs.hardware !== undefined) studio.useHardware = Boolean(prefs.hardware);
  if (typeof prefs.word_color === "string" && /^#[0-9A-Fa-f]{6}$|^$/.test(prefs.word_color)) studio.wordColor = prefs.word_color.toUpperCase();
  if (prefs.safe_zone && SAFE_ZONES[prefs.safe_zone]) $("safe-zone").value = prefs.safe_zone;
  if (prefs.word_big !== undefined) studio.wordBig = Boolean(prefs.word_big);
  studio.crop.enabled = Boolean(prefs.vertical);
  if (prefs.crop_positions && typeof prefs.crop_positions === "object") studio.cropPositions = prefs.crop_positions;
  if (prefs.cuts && typeof prefs.cuts === "object") {
    const silence = Number(prefs.cuts.silence);
    studio.cutSettings = { silence: (data.silences || []).includes(silence) ? silence : 0, fillers: prefs.cuts.fillers === true };
  }
  studio.style = style;
  writeStyleControls(style);
  renderPresets();
  loadMyStyles();
  renderVideoOptions();
  renderHardwareOption();
  loadEncoders();
  $("vs-hardware").addEventListener("change", () => {
    studio.useHardware = $("vs-hardware").checked;
    saveVideoPrefs();
  });
  $("vs-crop").addEventListener("change", cropChanged);
  $("vs-crop-pos").addEventListener("input", cropChanged);
  for (const input of document.querySelectorAll('input[name="vs-silence"]')) input.addEventListener("change", cutsChanged);
  $("vs-fillers").addEventListener("change", cutsChanged);
  $("vs-save-style").addEventListener("click", openSubtitleStyleDialog);
  $("vs-style-ok").addEventListener("click", saveSubtitleStyle);
  $("vs-style-cancel").addEventListener("click", () => $("vs-style-dialog").close());
  $("vs-style-close").addEventListener("click", () => $("vs-style-dialog").close());
  $("vs-style-name").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      saveSubtitleStyle();
    }
  });
  $("auto-keywords-btn").addEventListener("click", () => autoMark("keywords"));
  $("auto-emojis-btn").addEventListener("click", () => autoMark("emojis"));
  $("auto-zooms-btn").addEventListener("click", () => autoMark("zooms"));

  for (const button of document.querySelectorAll(".tab-btn")) {
    button.addEventListener("click", () => selectTab(button.dataset.tab));
  }
  const styleInputs = ["vs-font", "vs-size", "vs-pos", "vs-color", "vs-highlight-color",
    "vs-outline-color", "vs-box-color", "vs-outline", "vs-reveal", "vs-upper", "vs-shadow", "vs-box"].map($);
  styleInputs.push(...document.querySelectorAll('input[name="vs-highlight"], input[name="vs-animation"], input[name="vs-lines"]'));
  $("safe-zone").addEventListener("change", () => {
    saveVideoPrefs();
    renderSafeZones();
  });
  for (const input of styleInputs) {
    input.addEventListener("input", () => setStyle(readStyleControls()));
  }
  $("vc-wps-minus").addEventListener("click", () => setWordsPerSubtitle(Number($("vc-wps").value) - 1));
  $("vc-wps-plus").addEventListener("click", () => setWordsPerSubtitle(Number($("vc-wps").value) + 1));
  for (const id of ["vc-punct", "vc-sentences", "vc-pause"]) $(id).addEventListener("change", cuttingChanged);
  $("recut-btn").addEventListener("click", async () => {
    if (studio.edited && !(await askConfirm(tr("Recréer les sous-titres ?"),
      tr("Vos corrections de texte et d'horaires seront remplacées par un nouveau découpage (Annuler permet d'y revenir)."), tr("Recréer")))) return;
    makeCues();
  });
  $("undo-btn").addEventListener("click", undoEdit);
  $("redo-btn").addEventListener("click", redoEdit);
  $("vs-by-speaker").addEventListener("change", () => setStyle(readStyleControls()));
  $("search-btn").addEventListener("click", openSearch);
  $("replace-video-btn").addEventListener("click", chooseReplacementVideo);
  $("replace-video-input").addEventListener("change", (event) => {
    const file = event.target.files[0];
    event.target.value = ""; // la même vidéo pourra être choisie à nouveau
    if (file) replaceVideo({ file });
  });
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
      if (type === "timeupdate" && !v.paused) return; // pendant la lecture, loop() redessine déjà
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
  // Les boutons d'un sous-titre (couper, couleurs, pastilles, mots…) ne prennent
  // pas le focus à la souris : sinon la ligne des horaires apparaît sous le
  // texte, tout se décale entre l'appui et le relâchement, et le clic est perdu.
  list.addEventListener("mousedown", (event) => {
    if (event.target.closest(".cue-actions button, .cue-colors button, .cue-colors label")) event.preventDefault();
  });

  // Après un clic de souris, un bouton, une case à cocher ou le curseur de
  // position ne gardent pas le focus : Espace et les flèches restent à la
  // lecture (sinon Espace recliquerait le bouton). Au clavier (Tab), rien ne change.
  $("result-card").addEventListener("click", (event) => {
    if (event.detail === 0) return; // bouton activé au clavier (Entrée, Espace)
    setTimeout(() => { // après le clic (une étiquette donne le focus à sa case juste après)
      const focused = document.activeElement;
      if (focused && $("result-card").contains(focused)
        && focused.matches('button, summary, input[type="checkbox"], input[type="radio"]')) focused.blur();
    });
  });
  // Le curseur de position (sous la frise) peut être relâché en dehors de lui.
  document.addEventListener("pointerup", () => {
    if (document.activeElement === $("seek")) $("seek").blur();
  });

  $("render-btn").addEventListener("click", () => startRender());
  $("render-cancel").addEventListener("click", cancelRender);
  $("srt-link").addEventListener("click", downloadSrt);
  new ResizeObserver(fitPlayer).observe($("stage-body"));
  new ResizeObserver(drawWave).observe($("timeline"));
  initMontage(); // son, habillage, meilleurs passages, texte de publication (montage.js)
  initThumbnail(); // module Miniature (thumbnail.js) : il utilise les polices chargées ici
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
    } else if (!typing && thumb.active && (key === "z" || key === "y")) { // module Miniature (thumbnail.js)
      event.preventDefault();
      if (key === "y" || event.shiftKey) redoThumb();
      else undoThumb();
    } else if (!typing && studio.video && key === "z") { // annuler, rétablir (Maj+Z)
      event.preventDefault();
      if (event.shiftKey) redoEdit();
      else undoEdit();
    } else if (!typing && studio.video && key === "y") {
      event.preventDefault();
      redoEdit();
    } else if (!typing && !studio.video && (key === "z" || key === "y")) { // texte cliquable (transcript.js)
      event.preventDefault();
      if (key === "y" || event.shiftKey) redoTranscript();
      else undoTranscript();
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

// ---------------------------------------------------------------------------
// Remplacer la vidéo par une nouvelle version du même montage (volume ou
// couleurs corrigés…) : le texte, les sous-titres, le style et la miniature
// sont gardés.
// ---------------------------------------------------------------------------

async function chooseReplacementVideo() {
  const desktop = desktopApi();
  if (!desktop || !desktop.choose_file) {
    $("replace-video-input").click(); // navigateur : fenêtre de choix habituelle
    return;
  }
  try {
    const chosen = await desktop.choose_file();
    if (chosen && chosen.path) replaceVideo({ path: chosen.path });
  } catch (error) {
    showError(tr("Impossible d'ouvrir le fichier : {message}", { message: error.message }));
  }
}

// `choice` : { path } (fichier lu là où il est) ou { file } (envoyé par la page).
async function replaceVideo(choice, force = false) {
  const jobId = state.jobId;
  const button = $("replace-video-btn");
  button.disabled = true;
  try {
    if (studio.saveTimer) await saveCues(); // corrections en attente : enregistrées d'abord
    const params = new URLSearchParams(choice.path ? { path: choice.path } : { name: choice.file.name });
    if (force) params.set("force", "1");
    const response = await fetch(`/api/jobs/${jobId}/replace-video?${params}`, {
      method: "POST", headers: API_HEADERS, body: choice.file || null,
    });
    const data = await response.json().catch(() => ({}));
    if (response.status === 409 && data.mismatch) {
      button.disabled = false;
      const confirmed = await askConfirm(tr("Cette vidéo n'a pas la même durée"),
        tr("L'ancienne vidéo dure {old}, la nouvelle {new}. Si des passages ont été coupés ou déplacés, les sous-titres ne tomberont plus au bon moment.",
          { old: formatSeconds(data.old_duration), new: formatSeconds(data.new_duration) }),
        tr("Remplacer quand même"));
      if (confirmed && jobId === state.jobId) await replaceVideo(choice, true);
      return;
    }
    if (!response.ok) throw new Error(data.error ? tr(data.error) : tr("Erreur {status}", { status: response.status }));
    if (jobId !== state.jobId) return;
    state.openModule = $("result-card").dataset.module; // on reste dans le même module
    await pollJob(jobId);
    showToast(tr("Vidéo remplacée : le texte, les sous-titres et le style sont gardés."));
  } catch (error) {
    showError(tr("La vidéo n'a pas pu être remplacée : {message}", { message: error.message }));
  } finally {
    button.disabled = false;
  }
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
  if (source.playable) v.src = `/api/jobs/${state.jobId}/media?v=${job.result.media_version || ""}`;
  $("play-btn").disabled = !source.playable;
  $("audio-note").hidden = Boolean(info) || source.playable || !job.result.has_file;
  if (info) {
    studio.video = info;
    $("sub-svg").setAttribute("viewBox", `0 0 ${info.width} ${info.height}`);
    $("result-card").classList.toggle("landscape", info.width > info.height);
    studio.crop.position = Number(studio.cropPositions[state.jobId] ?? 0.5); // cadrage choisi pour ce projet
    setupMontage(); // coupes à la main et extrait de ce projet, suivi du visage (montage.js)
    fitPlayer();
    renderVideoOptions();
    renderCropShade();
    renderSafeZones();
    loadCuts();
    $("player-note").hidden = info.playable || !job.result.has_file;
    setRenderBusy(false); // sans le fichier, pas de vidéo à créer
    $("exact-btn").disabled = !job.result.has_file;
    selectTab("texts");
    // Style gardé avec cette transcription (sinon : le dernier style utilisé).
    if (job.result.style && studio.defaultStyle) {
      const style = { ...studio.defaultStyle, ...job.result.style };
      if (!studio.fonts[style.font]) style.font = studio.defaultStyle.font;
      studio.style = style;
      studio.styleVersion += 1;
      writeStyleControls(style);
      updatePresetSelection();
    }
    renderSpeakersBar();
    renderSpeakerColorControls();
    if (Array.isArray(job.result.cues)) { // sous-titres corrigés à la main, gardés avec la transcription
      studio.cues = job.result.cues;
      studio.cuesVersion += 1;
      studio.edited = true;
      renderCueList();
      drawOverlay(true);
      updateShrinkNotice();
    } else {
      makeCues();
    }
    if (job.result.has_file) resumeRender(); // vidéo en cours de création ou à enregistrer
  }
  updateTimeUi();
  renderTimeline();
  drawWave();
  if (job.result.transcribed === false && job.result.has_file && !job.result.peaks.length) loadWave(job.id, state.view);
}

function resetStudio() {
  closeSubtitleEditor(false);
  if (studio.saveTimer) saveCues(); // corrections en attente : enregistrées avant de passer à autre chose
  closeSearch();
  resetThumbnail(); // (thumbnail.js)
  resetMontage(); // (montage.js)
  const v = videoEl();
  v.pause();
  v.removeAttribute("src");
  v.load();
  cancelAnimationFrame(studio.raf);
  clearTimeout(studio.renderTimer);
  clearTimeout(studio.recutTimer);
  clearTimeout(studio.search.timer);
  studio.cueRequest += 1; // un découpage encore en route pour l'ancienne transcription sera ignoré
  studio.video = null;
  studio.player = null;
  studio.cues = [];
  studio.cuesVersion += 1;
  studio.edited = false;
  studio.cuesDirty = false;
  studio.saveFor = null;
  studio.colorsIndex = -1;
  studio.emojiIndex = -1;
  studio.rendering = false;
  studio.removed = [];
  studio.cutRequest += 1; // des passages encore en route pour l'ancienne transcription seront ignorés
  studio.undo = [];
  studio.redo = [];
  // Une recherche encore en route pour l'ancienne transcription sera ignorée.
  studio.search = { query: "", matches: [], current: -1, timer: null, request: studio.search.request + 1 };
  studio.broken = false;
  studio.virtualTime = 0;
  studio.drawnKey = "";
  studio.listIndex = -1;
  studio.timelineIndex = -1;
  $("result-card").classList.remove("landscape");
  $("sub-group").setAttribute("visibility", "hidden");
  $("sub-emoji").setAttribute("visibility", "hidden");
  $("crop-shade").setAttribute("visibility", "hidden");
  $("exact-img").style.left = "";
  $("exact-img").style.width = "";
  $("timeline-cuts").replaceChildren();
  $("cut-notice").hidden = true;
  $("vs-crop-wrap").hidden = true;
  $("safe-svg").setAttribute("hidden", "");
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
  $("tb-render-btn").disabled = false;
  $("exact-btn").disabled = false;
  $("audio-note").hidden = true;
  updateUndoButtons();
  hideExact();
  updateTimeUi();
  drawWave();
}
