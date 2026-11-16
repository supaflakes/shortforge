"use strict";

// ---------------------------------------------------------------------------
// Miniature de la vidéo : une image de la vidéo, un style posé dessus (dégradé,
// bandeau, cadre, textes) et des retouches, dessinés sur un « canvas » (une
// zone de dessin de la page).
//
// Le même dessin sert pour l'aperçu, les vignettes des styles, le fichier
// enregistré et la miniature posée au début de la vidéo : ce que l'on voit est
// exactement ce qui est enregistré. Les réglages (vérifiés par thumbnail.py :
// clean_design) sont gardés avec le projet.
//
// Positions : parts de la largeur et de la hauteur de l'image ; tailles de
// texte : parts de son petit côté. Chaque calque peut avoir des valeurs à part
// pour le format horizontal (« wide »).
//
// « Ma miniature » : une image déjà prête, faite dans un autre logiciel, prend
// la place de l'image de la vidéo ; elle est posée telle quelle (sans style ni
// retouche), seulement cadrée au format.
// ---------------------------------------------------------------------------

const THUMB_SIZES = { "9:16": [1080, 1920], "16:9": [1920, 1080] }; // taille du fichier enregistré
const THUMB_ROLES = ["title", "subtitle", "tag"];
const ROLE_LABELS = { title: "Titre", subtitle: "Texte secondaire", tag: "Étiquette" };
const LIVE_MAX = 1280; // images prises dans le lecteur pendant qu'on parcourt la frise : réduites à cette taille
const MINI_MAX = 360; // image réduite pour les vignettes des styles
const OWN_MAX = 3840; // miniature importée : réduite à cette taille au plus (celle d'une vidéo 4K)
const OWN_TYPES = ["image/jpeg", "image/png", "image/webp"];
const PLAIN_FILTERS = { brightness: 1, contrast: 1, saturation: 1, vignette: 0 };
const UNDO_PAUSE_MS = 900; // modifications rapprochées (curseur, frappe) : un seul « Annuler »

const thumb = {
  ready: false, // styles reçus de l'application
  builtin: [], // styles prêts à l'emploi
  mine: [], // styles enregistrés par l'utilisateur
  defaultStyle: "",
  layerDefaults: {},
  filterDefaults: {},
  jobId: null,
  hasFile: false, // le fichier vidéo est-il encore là ?
  design: null, // réglages de la miniature du projet affiché (null : pas encore commencée)
  autoTime: false, // moment pas encore choisi par l'utilisateur : la meilleure image proposée sera prise
  active: false, // module Miniature affiché
  base: null, // image de la vidéo : { canvas, width, height, time, exact, key, cache, mini }
  hasOwn: false, // une miniature importée est gardée avec le projet
  own: null, // cette miniature, chargée : { canvas, width, height, cache, mini }
  ownLoad: null, // son chargement en cours (promesse)
  frameTimer: null,
  frameRequest: 0,
  proposals: null, // images proposées : [{ time, score, best }]
  titles: null, // titres proposés (phrases de la transcription)
  titleIndex: 0,
  selected: "title", // texte choisi (entouré sur l'aperçu)
  showSelection: false,
  boxes: [], // textes dessinés sur l'aperçu, pour les glisser : { role, cx, cy, w, h, angle }
  drag: null,
  undo: [],
  redo: [],
  lastChange: { kind: "", at: 0 },
  saveTimer: null,
  saveFor: null,
  drawQueued: false,
  cardsTimer: null,
  view: 0, // state.view quand le projet a été ouvert
  liveCanvas: null, // image du lecteur pendant la lecture (réutilisée à chaque image)
  liveFiltered: null, // la même, retouchée par le navigateur
};

const thumbCanvas = () => $("thumb-canvas");

function thumbSize(design = thumb.design) {
  return THUMB_SIZES[design && design.format] || THUMB_SIZES["9:16"];
}

// ---------------------------------------------------------------------------
// Réglages : création, styles appliqués
// ---------------------------------------------------------------------------

function fillLayer(layer) {
  return { ...(thumb.layerDefaults[layer.type] || {}), ...layer, wide: { ...(layer.wide || {}) } };
}

// Réglages gardés avec le projet (déjà vérifiés par l'application), complétés si besoin.
function normalizeDesign(data) {
  if (!data || typeof data !== "object") return null;
  return {
    time: 0, format: "9:16", subtitles: false, own_image: false, fit: "fill", zoom: 1, pan_x: 0.5, pan_y: 0.5, style: "",
    intro: false, intro_seconds: 0, image_format: "jpg",
    ...data,
    filters: { ...thumb.filterDefaults, ...(data.filters || {}) },
    layers: (data.layers || []).map(fillLayer),
    texts: { ...(data.texts || {}) },
  };
}

function findStyle(id) {
  return thumb.builtin.find((s) => s.id === id) || thumb.mine.find((s) => s.id === id) || null;
}

// Pose un style : ses calques et ses retouches. Les textes déjà écrits restent ;
// un texte encore vide prend celui que le style propose (« Partie 1 »…).
function applyStyleTo(design, style) {
  design.style = style.id;
  design.filters = { ...thumb.filterDefaults, ...(style.filters || {}) };
  design.layers = structuredClone(style.layers || []).map(fillLayer);
  for (const layer of design.layers) {
    if (layer.type === "text" && layer.role !== "title" && !design.texts[layer.role] && layer.default) {
      design.texts[layer.role] = tr(layer.default);
    }
  }
}

function newDesign() {
  const video = studio.video;
  const t = currentTime();
  const design = normalizeDesign({
    time: t > 0.05 ? t : 0,
    format: video && video.width > video.height ? "16:9" : "9:16",
  });
  const style = findStyle(thumb.defaultStyle) || thumb.builtin[0];
  if (style) applyStyleTo(design, style);
  thumb.autoTime = !(t > 0.05); // la meilleure image proposée sera prise
  return design;
}

// Le projet n'a pas encore de miniature : elle est commencée maintenant.
function ensureDesign() {
  if (!thumb.design && thumb.ready && studio.video) {
    thumb.design = newDesign();
    scheduleThumbSave();
  }
  return thumb.design;
}

// Valeurs d'un calque pour ce format (le format horizontal peut avoir les siennes).
function geometry(layer, landscape) {
  return landscape ? { ...layer, ...layer.wide } : layer;
}

function textLayers(design, role) {
  return design.layers.filter((l) => l.type === "text" && (!role || l.role === role));
}

// ---------------------------------------------------------------------------
// Textes : mots entre *étoiles* mis en valeur, retours à la ligne, coupure
// ---------------------------------------------------------------------------

// « Comment *doubler* ses ventes » → lignes tapées → mots → morceaux { text, accent }.
function parseRich(text, uppercase) {
  const paragraphs = [];
  let accent = false;
  for (const line of text.split("\n")) {
    const words = [];
    let parts = [];
    let current = "";
    const flushPart = () => {
      if (current) parts.push({ text: uppercase ? current.toLocaleUpperCase(LOCALE) : current, accent });
      current = "";
    };
    const flushWord = () => {
      flushPart();
      if (parts.length) words.push({ parts });
      parts = [];
    };
    for (const ch of line) {
      if (ch === "*") {
        flushPart();
        accent = !accent;
      } else if (ch === " " || ch === "\t") {
        flushWord();
      } else {
        current += ch;
      }
    }
    flushWord();
    paragraphs.push(words);
  }
  return paragraphs;
}

function quoted(text) {
  const clean = text.trim();
  if (!clean) return clean;
  return LANG === "fr" ? `« ${clean} »` : `“${clean}”`; // espaces insécables : les guillemets restent collés
}

function fontSpec(fontId, px) {
  return `${px.toFixed(2)}px "AT-${fontId}", sans-serif`;
}

// Coupe un paragraphe en lignes de largeur `limit` au plus (en multiples de la
// taille des lettres), aux largeurs les plus égales possible (pas de mot seul
// sur la dernière ligne).
function wrapParagraph(words, limit, space) {
  if (!words.length) return [[]];
  const greedy = (width) => {
    const lines = [];
    let line = [];
    let used = 0;
    for (const word of words) {
      const add = line.length ? space + word.width : word.width;
      if (line.length && used + add > width + 1e-6) {
        lines.push(line);
        line = [word];
        used = word.width;
      } else {
        line.push(word);
        used += add;
      }
    }
    lines.push(line);
    return lines;
  };
  const target = greedy(limit).length;
  if (target === 1) return [words];
  let low = Math.max(...words.map((w) => w.width));
  let high = limit;
  for (let i = 0; i < 18; i++) { // la plus petite largeur qui garde le même nombre de lignes
    const middle = (low + high) / 2;
    if (greedy(middle).length <= target) high = middle;
    else low = middle;
  }
  return greedy(high);
}

function lineWidthEm(line, space) {
  return line.reduce((sum, word, i) => sum + word.width + (i ? space : 0), 0);
}

// Mise en page d'un texte : taille des lettres, lignes, position du bloc (en
// pixels de l'image). null si le texte est vide.
function layoutText(ctx, layer, text, W, H) {
  const g = geometry(layer, W > H);
  const raw = layer.quotes ? quoted(text) : text;
  const paragraphs = parseRich(raw, layer.uppercase);
  if (!paragraphs.some((p) => p.length)) return null;
  ctx.font = fontSpec(layer.font, 100);
  const em = (s) => ctx.measureText(s).width / 100;
  const space = em(" ");
  for (const words of paragraphs) {
    for (const word of words) {
      for (const part of word.parts) part.width = em(part.text);
      word.width = word.parts.reduce((sum, p) => sum + p.width, 0);
    }
  }
  const padX = layer.box !== "none" ? 0.3 : 0; // marge du fond, en multiples de la taille des lettres
  const maxWidth = g.max_width * W;
  let size = g.size * layer.scale * Math.min(W, H);
  const widest = Math.max(...paragraphs.flat().map((w) => w.width), 0.01);
  if ((widest + 2 * padX) * size > maxWidth) size = maxWidth / (widest + 2 * padX); // un mot trop long : texte réduit
  const limit = maxWidth / size - 2 * padX;
  let lines = paragraphs.flatMap((words) => wrapParagraph(words, limit, space));
  const lineHeight = () => size * layer.line_height;
  if (lines.length * lineHeight() > 0.92 * H) size = (0.92 * H) / (lines.length * layer.line_height); // trop haut : réduit
  lines = lines.map((words) => ({ words, width: lineWidthEm(words, space) * size }));
  ctx.font = fontSpec(layer.font, size);
  const caps = ctx.measureText("H").actualBoundingBoxAscent || size * 0.7;
  const descent = layer.uppercase ? size * 0.04 : (ctx.measureText("gjpqy").actualBoundingBoxDescent || size * 0.2);
  const blockWidth = Math.max(...lines.map((l) => l.width));
  const blockHeight = lines.length * lineHeight();
  const anchorY = g.y * H;
  const top = g.anchor === "top" ? anchorY : g.anchor === "bottom" ? anchorY - blockHeight : anchorY - blockHeight / 2;
  const cx = g.x * W;
  const left = cx - blockWidth / 2;
  lines.forEach((line, i) => {
    // Lettres centrées dans la hauteur de leur ligne.
    line.baseline = top + i * lineHeight() + (lineHeight() + caps - descent) / 2;
    line.left = g.align === "left" ? left : g.align === "right" ? left + blockWidth - line.width : cx - line.width / 2;
  });
  return {
    size, lines, space: space * size, caps, descent, cx, cy: top + blockHeight / 2,
    width: blockWidth, height: blockHeight, angle: ((g.rotate || 0) * Math.PI) / 180, padX: padX * size,
  };
}

// ---------------------------------------------------------------------------
// Dessin
// ---------------------------------------------------------------------------

function rgba(hex, opacity) {
  return hexToRgba(hex, Math.max(0, Math.min(1, opacity))); // (studio.js)
}

function roundedRect(ctx, x, y, w, h, r) {
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

const neutralFilters = (f) => f.brightness === 1 && f.contrast === 1 && f.saturation === 1;

// Retouches (luminosité, contraste, couleurs), point par point : les mêmes
// partout, quel que soit le navigateur de l'ordinateur. Sans retouche, l'image
// est renvoyée telle quelle (elle n'est jamais modifiée ensuite).
function applyFilters(source, filters) {
  if (neutralFilters(filters)) return source;
  const canvas = document.createElement("canvas");
  canvas.width = source.width;
  canvas.height = source.height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(source, 0, 0);
  const { brightness: b, contrast: c, saturation: s } = filters;
  const image = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const data = image.data;
  const curve = new Float32Array(256);
  for (let i = 0; i < 256; i++) curve[i] = (i * b - 128) * c + 128;
  for (let i = 0; i < data.length; i += 4) {
    let r = curve[data[i]];
    let g = curve[data[i + 1]];
    let bl = curve[data[i + 2]];
    if (s !== 1) {
      const gray = 0.2126 * r + 0.7152 * g + 0.0722 * bl;
      r = gray + (r - gray) * s;
      g = gray + (g - gray) * s;
      bl = gray + (bl - gray) * s;
    }
    data[i] = r; // (le tableau ramène lui-même entre 0 et 255)
    data[i + 1] = g;
    data[i + 2] = bl;
  }
  ctx.putImageData(image, 0, 0);
  return canvas;
}

// Images retouchées gardées pour être redessinées vite : peu pour une image en
// pleine taille (plusieurs Mo chacune), davantage pour l'image réduite des vignettes.
function cached(base, key, make) {
  if (!base.cache.has(key)) {
    const limit = base.width * base.height > 500000 ? 3 : 16;
    if (base.cache.size >= limit) base.cache.delete(base.cache.keys().next().value);
    base.cache.set(key, make());
  }
  return base.cache.get(key);
}

const filterKey = (f) => `${f.brightness}|${f.contrast}|${f.saturation}`;

// Pendant la lecture, l'image change environ 60 fois par seconde : les
// retouches sont faites par le navigateur (rapide, presque identique), dans
// une seule image réutilisée. À l'arrêt, elles sont faites point par point.
function quickFilters(source, filters) {
  if (neutralFilters(filters) || !("filter" in CanvasRenderingContext2D.prototype)) return source;
  if (!thumb.liveFiltered) thumb.liveFiltered = document.createElement("canvas");
  const canvas = thumb.liveFiltered;
  if (canvas.width !== source.width || canvas.height !== source.height) {
    canvas.width = source.width;
    canvas.height = source.height;
  }
  const ctx = canvas.getContext("2d");
  ctx.filter = `brightness(${filters.brightness}) contrast(${filters.contrast}) saturate(${filters.saturation})`;
  ctx.drawImage(source, 0, 0);
  ctx.filter = "none";
  return canvas;
}

function filteredSource(base, filters) {
  if (base.live && !videoEl().paused) {
    return cached(base, `quick|${filterKey(filters)}`, () => quickFilters(base.canvas, filters));
  }
  return cached(base, filterKey(filters), () => applyFilters(base.canvas, filters));
}

// Version floue de l'image (fond du cadrage « Image entière, fond flou »).
function blurredSource(base, filters) {
  return cached(base, `blur|${filterKey(filters)}`, () => {
    const source = filteredSource(base, filters);
    const width = 240;
    const height = Math.max(1, Math.round((width * base.height) / base.width));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if ("filter" in CanvasRenderingContext2D.prototype) {
      ctx.filter = "blur(6px)";
      ctx.drawImage(source, -12, -12, width + 24, height + 24); // un peu plus grand : pas de bords clairs
    } else { // sans flou du navigateur : image très réduite puis agrandie
      const tiny = document.createElement("canvas");
      tiny.width = Math.max(1, Math.round(width / 12));
      tiny.height = Math.max(1, Math.round(height / 12));
      tiny.getContext("2d").drawImage(source, 0, 0, tiny.width, tiny.height);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(tiny, 0, 0, width, height);
    }
    return canvas;
  });
}

// Taille et place de l'image de la vidéo dans la miniature.
function pictureRect(design, base, W, H) {
  const ratio = base.width / base.height;
  const blur = design.fit === "blur" && Math.abs(ratio - W / H) > 0.02;
  const scale = (blur ? Math.min(W / base.width, H / base.height) : Math.max(W / base.width, H / base.height)) * design.zoom;
  const w = base.width * scale;
  const h = base.height * scale;
  return { x: (W - w) * design.pan_x, y: (H - h) * design.pan_y, w, h, blur };
}

function drawPicture(ctx, design, base, W, H) {
  const rect = pictureRect(design, base, W, H);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  if (rect.blur) {
    const scale = Math.max(W / base.width, H / base.height);
    const w = base.width * scale;
    const h = base.height * scale;
    ctx.drawImage(blurredSource(base, design.filters), (W - w) / 2, (H - h) / 2, w, h);
    ctx.fillStyle = "rgba(0, 0, 0, 0.25)";
    ctx.fillRect(0, 0, W, H);
  }
  ctx.drawImage(filteredSource(base, design.filters), rect.x, rect.y, rect.w, rect.h);
}

function drawVignette(ctx, strength, W, H) {
  if (!(strength > 0)) return;
  ctx.save();
  ctx.translate(W / 2, H / 2);
  ctx.scale(W / 2, H / 2); // cercle de rayon 1 : une ellipse qui suit l'image
  const gradient = ctx.createRadialGradient(0, 0, 0.45, 0, 0, 1.45);
  gradient.addColorStop(0, "rgba(0, 0, 0, 0)");
  gradient.addColorStop(1, `rgba(0, 0, 0, ${(0.9 * strength).toFixed(3)})`);
  ctx.fillStyle = gradient;
  ctx.fillRect(-1, -1, 2, 2);
  ctx.restore();
}

function drawGradient(ctx, layer, W, H) {
  const g = geometry(layer, W > H);
  const vertical = g.edge === "top" || g.edge === "bottom";
  const length = (vertical ? H : W) * g.size;
  const [x0, y0, x1, y1] = {
    bottom: [0, H, 0, H - length], top: [0, 0, 0, length], left: [0, 0, length, 0], right: [W, 0, W - length, 0],
  }[g.edge];
  const gradient = ctx.createLinearGradient(x0, y0, x1, y1);
  for (const t of [0, 0.25, 0.5, 0.75, 1]) gradient.addColorStop(t, rgba(layer.color, layer.opacity * (1 - t) ** 1.6));
  ctx.fillStyle = gradient;
  const box = { bottom: [0, H - length, W, length], top: [0, 0, W, length], left: [0, 0, length, H], right: [W - length, 0, length, H] }[g.edge];
  ctx.fillRect(...box);
}

function drawRect(ctx, layer, W, H) {
  const g = geometry(layer, W > H);
  const [x, y, w, h] = [g.x * W, g.y * H, g.w * W, g.h * H];
  ctx.save();
  ctx.translate(x + w / 2, y + h / 2);
  ctx.rotate(((g.rotate || 0) * Math.PI) / 180);
  ctx.fillStyle = rgba(layer.color, layer.opacity);
  roundedRect(ctx, -w / 2, -h / 2, w, h, g.radius * Math.min(W, H));
  ctx.fill();
  ctx.restore();
}

function drawFrame(ctx, layer, W, H) {
  const g = geometry(layer, W > H);
  const unit = Math.min(W, H);
  const width = g.width * unit;
  if (width <= 0) return;
  const inset = g.inset * unit + width / 2;
  ctx.strokeStyle = rgba(layer.color, layer.opacity);
  ctx.lineWidth = width;
  roundedRect(ctx, inset, inset, W - 2 * inset, H - 2 * inset, layer.radius * unit);
  ctx.stroke();
}

// Chaque morceau de texte d'une ligne, avec sa position : { part, x, word, boxed }.
function placedParts(layout, layer) {
  const placed = [];
  for (const line of layout.lines) {
    let x = line.left;
    line.words.forEach((word, w) => {
      if (w) x += layout.space;
      for (const part of word.parts) {
        placed.push({ part, x, line, boxed: layer.accent_mode === "box" && part.accent });
        x += part.width * layout.size;
      }
    });
  }
  return placed;
}

// Fonds de couleur derrière les mots en valeur (mode « surligneur ») : un par
// suite de mots en valeur sur une même ligne.
function accentBoxes(layout, placed) {
  const boxes = [];
  let current = null;
  for (const item of placed) {
    const end = item.x + item.part.width * layout.size;
    if (item.boxed && current && current.line === item.line) {
      current.right = end;
    } else if (item.boxed) {
      current = { line: item.line, left: item.x, right: end };
      boxes.push(current);
    } else {
      current = null;
    }
  }
  return boxes;
}

function drawText(ctx, layer, text, W, H, scale) {
  const layout = layoutText(ctx, layer, text, W, H);
  if (!layout) return null;
  const { size } = layout;
  ctx.save();
  ctx.translate(layout.cx, layout.cy);
  ctx.rotate(layout.angle);
  ctx.translate(-layout.cx, -layout.cy);
  ctx.font = fontSpec(layer.font, size);
  ctx.textBaseline = "alphabetic";
  ctx.textAlign = "left";
  ctx.lineJoin = "round";
  ctx.miterLimit = 2;

  // Fond derrière chaque ligne, ou derrière tout le texte.
  if (layer.box !== "none" && layer.box_opacity > 0) {
    const padY = 0.16 * size;
    ctx.fillStyle = rgba(layer.box_color, layer.box_opacity);
    if (layer.box === "block") {
      const first = layout.lines[0];
      const last = layout.lines[layout.lines.length - 1];
      const top = first.baseline - layout.caps - padY;
      roundedRect(ctx, layout.cx - layout.width / 2 - layout.padX, top, layout.width + 2 * layout.padX,
        last.baseline + layout.descent + padY - top, 0.18 * size);
      ctx.fill();
    } else {
      for (const line of layout.lines) {
        if (!line.words.length) continue;
        roundedRect(ctx, line.left - layout.padX, line.baseline - layout.caps - padY, line.width + 2 * layout.padX,
          layout.caps + layout.descent + 2 * padY, 0.12 * size);
        ctx.fill();
      }
    }
  }
  const placed = placedParts(layout, layer);
  ctx.fillStyle = layer.accent;
  for (const box of accentBoxes(layout, placed)) {
    const pad = 0.12 * size;
    roundedRect(ctx, box.left - pad, box.line.baseline - layout.caps - pad, box.right - box.left + 2 * pad,
      layout.caps + layout.descent + 2 * pad, 0.16 * size);
    ctx.fill();
  }
  const plain = placed.filter((p) => !p.boxed);
  const fillColor = (item) => (item.boxed ? layer.accent_text : item.part.accent ? layer.accent : layer.color);
  const outline = layer.outline * size;

  // Halo de couleur (« Néon »).
  if (layer.glow) {
    ctx.shadowColor = layer.glow;
    ctx.shadowBlur = 0.35 * size * scale;
    ctx.fillStyle = layer.glow;
    for (let pass = 0; pass < 2; pass++) for (const item of plain) ctx.fillText(item.part.text, item.x, item.line.baseline);
    ctx.shadowBlur = 0;
    ctx.shadowColor = "transparent";
  }
  // Ombre portée : dessinée une seule fois, sous le contour (ou sous les lettres).
  if (layer.shadow > 0) {
    ctx.shadowColor = `rgba(0, 0, 0, ${(0.35 + 0.45 * layer.shadow).toFixed(3)})`;
    ctx.shadowBlur = (0.03 + 0.12 * layer.shadow) * size * scale;
    ctx.shadowOffsetX = ctx.shadowOffsetY = (0.02 + 0.05 * layer.shadow) * size * scale;
    for (const item of plain) {
      if (outline > 0) {
        ctx.lineWidth = 2 * outline;
        ctx.strokeStyle = layer.outline_color;
        ctx.strokeText(item.part.text, item.x, item.line.baseline);
      } else {
        ctx.fillStyle = fillColor(item);
        ctx.fillText(item.part.text, item.x, item.line.baseline);
      }
    }
    ctx.shadowColor = "transparent";
    ctx.shadowBlur = ctx.shadowOffsetX = ctx.shadowOffsetY = 0;
  }
  if (outline > 0) {
    ctx.lineWidth = 2 * outline; // la moitié du trait est sous les lettres
    ctx.strokeStyle = layer.outline_color;
    for (const item of plain) ctx.strokeText(item.part.text, item.x, item.line.baseline);
  }
  for (const item of placed) {
    ctx.fillStyle = fillColor(item);
    ctx.fillText(item.part.text, item.x, item.line.baseline);
  }
  ctx.restore();
  return { role: layer.role, cx: layout.cx, cy: layout.cy, w: layout.width + 2 * layout.padX,
    h: layout.height, angle: layout.angle };
}

// Repères (aperçu seulement) : en vertical, ce qui dépasse de la grille du profil
// (TikTok et Instagram la montrent en 3:4) ; en horizontal, la durée affichée par YouTube.
function drawGuides(ctx, W, H, scale) {
  const unit = Math.min(W, H);
  ctx.save();
  ctx.font = `600 ${(0.026 * unit).toFixed(1)}px ${getComputedStyle(document.body).fontFamily}`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineWidth = 1.5 / scale;
  ctx.setLineDash([8 / scale, 6 / scale]);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.85)";
  const label = (text, x, y) => {
    ctx.fillStyle = "rgba(0, 0, 0, 0.65)";
    const width = ctx.measureText(text).width + 0.03 * unit;
    x = Math.min(Math.max(x, width / 2 + 0.01 * W), W - width / 2 - 0.01 * W); // toujours dans l'image
    roundedRect(ctx, x - width / 2, y - 0.024 * unit, width, 0.048 * unit, 0.012 * unit);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.fillText(text, x, y);
  };
  if (H > W) {
    const band = (H - (W * 4) / 3) / 2;
    if (band > 0) {
      ctx.fillStyle = "rgba(0, 0, 0, 0.42)";
      ctx.fillRect(0, 0, W, band);
      ctx.fillRect(0, H - band, W, band);
      for (const y of [band, H - band]) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      label(tr("Hors de la grille du profil"), W / 2, band / 2);
      label(tr("Hors de la grille du profil"), W / 2, H - band / 2);
    }
  } else {
    const w = 0.085 * W;
    const h = 0.07 * H;
    const x = W - w - 0.02 * W;
    const y = H - h - 0.035 * H;
    ctx.fillStyle = "rgba(0, 0, 0, 0.8)";
    roundedRect(ctx, x, y, w, h, 0.012 * unit);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#ffffff";
    ctx.fillText("12:34", x + w / 2, y + h / 2);
    label(tr("Durée (YouTube)"), x + w / 2, y - 0.04 * unit);
  }
  ctx.restore();
}

function drawSelection(ctx, box, scale) {
  ctx.save();
  ctx.translate(box.cx, box.cy);
  ctx.rotate(box.angle);
  const pad = 12 / scale;
  ctx.lineWidth = 2 / scale;
  ctx.setLineDash([7 / scale, 5 / scale]);
  ctx.strokeStyle = "rgba(198, 240, 61, 0.95)";
  roundedRect(ctx, -box.w / 2 - pad, -box.h / 2 - pad, box.w + 2 * pad, box.h + 2 * pad, 8 / scale);
  ctx.stroke();
  ctx.restore();
}

// Texte d'un calque : celui écrit par l'utilisateur, ou celui que le style propose.
// `placeholder` (vignettes des styles) : un exemple quand il n'y a rien.
function layerText(design, layer, placeholder) {
  let text = design.texts[layer.role];
  if (text === undefined) text = layer.role === "title" ? "" : tr(layer.default || "");
  if (placeholder && !text) text = layer.role === "title" ? tr("Votre *titre* ici") : tr(layer.default || "");
  return text;
}

// Dessine la miniature. W × H : sa taille réelle (en pixels de l'image enregistrée) ;
// `scale` : pixels du canvas par pixel de l'image (aperçu plus petit).
function renderThumbnail(canvas, design, base, { width: W, height: H, scale = 1, guides = false, selected = null,
  placeholder = false } = {}) {
  const pixelWidth = Math.max(1, Math.round(W * scale));
  const pixelHeight = Math.max(1, Math.round(H * scale));
  if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
  if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(scale, 0, 0, scale, 0, 0);
  ctx.globalAlpha = 1;
  ctx.fillStyle = "#000000";
  ctx.fillRect(0, 0, W, H);
  const own = design.own_image; // sa propre miniature : telle quelle, sans style ni retouche
  if (base) drawPicture(ctx, own ? { ...design, filters: PLAIN_FILTERS } : design, base, W, H);
  const boxes = [];
  if (!own) {
    drawVignette(ctx, design.filters.vignette, W, H);
    for (const layer of design.layers) {
      if (layer.type === "gradient") drawGradient(ctx, layer, W, H);
      else if (layer.type === "rect") drawRect(ctx, layer, W, H);
      else if (layer.type === "frame") drawFrame(ctx, layer, W, H);
      else if (layer.type === "text") {
        const box = drawText(ctx, layer, layerText(design, layer, placeholder), W, H, scale);
        if (box) boxes.push(box);
      }
    }
  }
  if (guides) drawGuides(ctx, W, H, scale);
  const box = selected && boxes.find((b) => b.role === selected);
  if (box) drawSelection(ctx, box, scale);
  return boxes;
}

// ---------------------------------------------------------------------------
// Image de la vidéo : prise dans le lecteur (immédiat), puis demandée à
// l'application en pleine qualité (avec les sous-titres si demandé).
// ---------------------------------------------------------------------------

function makeBase(source, width, height, extra = {}) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  canvas.getContext("2d").drawImage(source, 0, 0, width, height);
  return { canvas, width, height, cache: new Map(), mini: null, ...extra };
}

// Image réduite, pour dessiner vite les vignettes des styles.
function miniOf(base) {
  if (!base) return null;
  if (!base.mini) {
    const ratio = Math.min(1, MINI_MAX / Math.max(base.width, base.height));
    base.mini = makeBase(base.canvas, Math.max(1, Math.round(base.width * ratio)), Math.max(1, Math.round(base.height * ratio)));
  }
  return base.mini;
}

function frameKey(design) {
  return `${design.time.toFixed(3)}|${design.subtitles ? `s${studio.styleVersion}|c${studio.cuesVersion}` : ""}`;
}

// Image du lecteur, au moment affiché : pendant qu'on parcourt la frise ou pendant la lecture.
function captureLive() {
  const v = videoEl();
  if (studio.broken || v.seeking || v.readyState < 2 || !v.videoWidth) return false;
  const ratio = Math.min(1, LIVE_MAX / Math.max(v.videoWidth, v.videoHeight));
  const width = Math.round(v.videoWidth * ratio);
  const height = Math.round(v.videoHeight * ratio);
  const extra = { time: v.currentTime, exact: false, key: "" };
  if (v.paused) {
    thumb.base = makeBase(v, width, height, extra);
  } else { // pendant la lecture : une seule image, réutilisée à chaque fois
    if (!thumb.liveCanvas) thumb.liveCanvas = document.createElement("canvas");
    const canvas = thumb.liveCanvas;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    canvas.getContext("2d").drawImage(v, 0, 0, width, height);
    thumb.base = { canvas, width, height, cache: new Map(), mini: null, live: true, ...extra };
  }
  scheduleThumbDraw();
  return true;
}

function loadImage(blob, failure = "L'image de la vidéo n'a pas pu être lue.") {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      resolve(image);
    };
    image.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error(tr(failure)));
    };
    image.src = url;
  });
}

// Image en pleine qualité, calculée par l'application.
async function fetchFrame(design) {
  const body = { time: design.time, subtitles: design.subtitles };
  if (design.subtitles) Object.assign(body, { cues: studio.cues, style: studio.style });
  const response = await api(`/api/jobs/${thumb.jobId}/thumbnail/frame`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const image = await loadImage(await response.blob());
  return makeBase(image, image.naturalWidth, image.naturalHeight, { time: design.time, exact: true, key: frameKey(design) });
}

function setThumbLoading(loading) {
  $("thumb-loading").hidden = !loading;
}

function scheduleExactFrame(delay = 250) {
  clearTimeout(thumb.frameTimer);
  thumb.frameTimer = setTimeout(requestExactFrame, delay);
}

async function requestExactFrame() {
  const design = thumb.design;
  if (!design || design.own_image || !thumb.active || !thumb.hasFile) return;
  if (!videoEl().paused) return; // pendant la lecture, les images du lecteur suffisent
  if (thumb.base && thumb.base.exact && thumb.base.key === frameKey(design)) return;
  const request = ++thumb.frameRequest;
  const view = state.view;
  setThumbLoading(true);
  try {
    const base = await fetchFrame(design);
    if (!stillShowing(view) || request !== thumb.frameRequest) return;
    thumb.base = base;
    scheduleThumbDraw();
    scheduleCardsDraw();
  } catch (error) {
    if (stillShowing(view) && request === thumb.frameRequest) showError(error.message);
  } finally {
    if (request === thumb.frameRequest) setThumbLoading(false);
  }
}

// Image en pleine qualité pour enregistrer (attend qu'elle soit prête).
async function exactBase() {
  const design = thumb.design;
  if (thumb.base && thumb.base.exact && thumb.base.key === frameKey(design)) return thumb.base;
  const request = ++thumb.frameRequest;
  const base = await fetchFrame(design);
  if (request === thumb.frameRequest && thumb.design === design) {
    thumb.base = base;
    scheduleThumbDraw();
  }
  return base;
}

// ---------------------------------------------------------------------------
// Ma miniature : une image faite dans un autre logiciel, gardée avec le projet
// ---------------------------------------------------------------------------

// L'image posée sous la miniature : la miniature importée, ou l'image de la vidéo.
function pictureOf(design) {
  return design && design.own_image ? thumb.own : thumb.base;
}

function ownBase(image) {
  const ratio = Math.min(1, OWN_MAX / Math.max(image.naturalWidth, image.naturalHeight));
  return makeBase(image, Math.max(1, Math.round(image.naturalWidth * ratio)),
    Math.max(1, Math.round(image.naturalHeight * ratio)));
}

// La miniature importée, demandée à l'application (une seule fois).
function loadOwnImage() {
  if (thumb.own || !thumb.hasOwn || !thumb.jobId) return Promise.resolve(thumb.own);
  if (!thumb.ownLoad) {
    const jobId = thumb.jobId;
    thumb.ownLoad = api(`/api/jobs/${jobId}/thumbnail/own`)
      .then(async (response) => loadImage(await response.blob(), "Votre miniature n'a pas pu être lue."))
      .then((image) => {
        if (thumb.jobId !== jobId) return null;
        if (!thumb.own) thumb.own = ownBase(image); // (une image importée entre-temps reste)
        scheduleThumbDraw();
        return thumb.own;
      })
      .finally(() => {
        if (thumb.jobId === jobId) thumb.ownLoad = null;
      });
  }
  return thumb.ownLoad;
}

// La miniature importée, prête à être enregistrée ou posée au début de la vidéo.
async function ownPicture() {
  const own = await loadOwnImage();
  if (!own) throw new Error(tr("Choisissez d'abord votre miniature (module Miniature, « Ma miniature »)."));
  return own;
}

function chooseOwnImage() {
  $("tb-own-input").value = "";
  $("tb-own-input").click();
}

// Une image choisie sur l'ordinateur : vérifiée (lisible), envoyée à
// l'application qui la garde avec le projet, puis utilisée comme miniature.
async function importOwnImage(file) {
  if (!file || !thumb.design) return;
  if (!OWN_TYPES.includes(file.type)) {
    showError(tr("Choisissez une image JPG, PNG ou WebP."));
    return;
  }
  const jobId = thumb.jobId;
  const view = state.view;
  $("tb-own-choose").disabled = $("thumb-empty").disabled = true;
  try {
    const image = await loadImage(file, "Cette image n'a pas pu être lue.");
    await api(`/api/jobs/${jobId}/thumbnail/own`, { method: "PUT", headers: { "Content-Type": file.type }, body: file });
    if (!stillShowing(view) || thumb.jobId !== jobId) return;
    thumb.own = ownBase(image);
    thumb.hasOwn = true;
    beginThumbChange(`own-${Date.now()}`);
    Object.assign(thumb.design, { own_image: true, zoom: 1, pan_x: 0.5, pan_y: 0.5 }); // nouvelle image : recentrée
    writeThumbControls();
    thumbChanged();
  } catch (error) {
    if (stillShowing(view)) showError(error.message);
  } finally {
    $("tb-own-choose").disabled = $("thumb-empty").disabled = false;
  }
}

// Image de la vidéo ou « Ma miniature » : le panneau ne montre que ce qui sert.
function renderPictureChoice() {
  const own = thumb.design.own_image;
  setRadio("tb-picture", own ? "own" : "video");
  $("thumb-panel").classList.toggle("own-picture", own);
  $("tb-own-choose-text").textContent = thumb.hasOwn ? tr("Remplacer mon image…") : tr("Choisir mon image…");
  if (own) loadOwnImage().catch((error) => showError(error.message));
}

async function fontsReady(design) {
  const fonts = new Set(textLayers(design).map((l) => l.font));
  await Promise.all([...fonts].map((font) => document.fonts.load(`64px "AT-${font}"`).catch(() => {})));
}

// ---------------------------------------------------------------------------
// Aperçu (dans la colonne de la vidéo) et vignettes des styles
// ---------------------------------------------------------------------------

function thumbScale() {
  const [W] = thumbSize();
  return (thumbCanvas().clientWidth * (window.devicePixelRatio || 1)) / W || 0.25;
}

function scheduleThumbDraw() {
  if (thumb.drawQueued) return;
  thumb.drawQueued = true;
  requestAnimationFrame(() => {
    thumb.drawQueued = false;
    drawThumbPreview();
  });
}

function drawThumbPreview() {
  if (!thumb.active || !thumb.design) return;
  const [W, H] = thumbSize();
  $("thumb-empty").hidden = !(thumb.design.own_image && !thumb.hasOwn);
  thumb.boxes = renderThumbnail(thumbCanvas(), thumb.design, pictureOf(thumb.design), {
    width: W, height: H, scale: thumbScale(), guides: $("tb-guides").checked,
    selected: thumb.showSelection ? thumb.selected : null,
  });
}

// L'aperçu occupe toute la place disponible, à la forme du format choisi.
function fitThumbCanvas() {
  if (!thumb.design) return;
  const view = $("thumb-view");
  const style = getComputedStyle(view);
  const width = view.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  const height = view.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
  if (width <= 0 || height <= 0) return;
  const [W, H] = thumbSize();
  const ratio = W / H;
  const fitted = width / height > ratio ? [height * ratio, height] : [width, width / ratio];
  $("thumb-frame").style.width = `${Math.floor(fitted[0])}px`;
  $("thumb-frame").style.height = `${Math.floor(fitted[1])}px`;
  drawThumbPreview();
}

function scheduleCardsDraw(delay = 120) {
  clearTimeout(thumb.cardsTimer);
  thumb.cardsTimer = setTimeout(drawStyleCards, delay);
}

function styleCard(style, mine) {
  const canvas = el("canvas", { "aria-hidden": "true" });
  const button = el("button", { type: "button", class: "tb-style-btn", "data-style": style.id, "aria-pressed": "false",
    title: tr("Style « {name} »", { name: mine ? style.name : tr(style.name) }) },
  canvas, el("span", {}, mine ? style.name : tr(style.name)));
  button.addEventListener("click", () => chooseStyle(style));
  const card = el("div", { class: "tb-style" }, button);
  if (mine) {
    const remove = el("button", { type: "button", class: "icon-btn", title: tr("Supprimer ce style"),
      "aria-label": tr("Supprimer le style « {name} »", { name: style.name }) }, icon("trash"));
    remove.addEventListener("click", () => deleteStyle(style));
    card.append(remove);
  }
  return card;
}

function renderStyleCards() {
  $("tb-styles").replaceChildren(...thumb.builtin.map((s) => styleCard(s, false)));
  $("tb-mystyles").replaceChildren(...thumb.mine.map((s) => styleCard(s, true)));
  $("tb-mystyles-empty").hidden = thumb.mine.length > 0;
  drawStyleCards();
}

// Chaque vignette : le style posé sur l'image choisie, avec le titre écrit.
function drawStyleCards() {
  const design = thumb.design;
  if (!design || design.own_image || !thumb.active) return; // (styles cachés avec « Ma miniature »)
  const [W, H] = thumbSize();
  const base = miniOf(thumb.base);
  for (const button of document.querySelectorAll(".tb-style-btn")) {
    const style = findStyle(button.dataset.style);
    if (!style) continue;
    button.setAttribute("aria-pressed", String(design.style === style.id));
    const preview = { ...design, texts: { ...design.texts }, layers: [], filters: {} };
    applyStyleTo(preview, style);
    const canvas = button.querySelector("canvas");
    const width = Math.max(60, button.clientWidth || 100);
    renderThumbnail(canvas, preview, base, { width: W, height: H, scale: (width * (window.devicePixelRatio || 1)) / W,
      placeholder: true });
  }
}

// ---------------------------------------------------------------------------
// Réglages du panneau
// ---------------------------------------------------------------------------

function percent(value) {
  return Math.round(value * 100);
}

// Met les commandes du panneau dans l'état des réglages.
function writeThumbControls() {
  const design = thumb.design;
  if (!design) return;
  renderPictureChoice();
  setRadio("tb-format", design.format);
  setRadio("tb-fit", design.fit);
  setRadio("tb-type", design.image_format);
  setRadio("tb-intro-seconds", String(design.intro_seconds));
  $("tb-subtitles").checked = design.subtitles;
  $("tb-zoom").value = percent(design.zoom);
  $("tb-zoom-value").textContent = percent(design.zoom);
  for (const name of ["brightness", "contrast", "saturation", "vignette"]) {
    $(`tb-${name}`).value = percent(design.filters[name]);
    $(`tb-${name}-value`).textContent = percent(design.filters[name]);
  }
  $("tb-intro").checked = design.intro;
  $("vs-intro").checked = design.intro;
  $("tb-intro-options").hidden = !design.intro;
  renderThumbRender();
  $("tb-format-hint").textContent = design.format === "16:9"
    ? tr("YouTube, et les vidéos horizontales.") : tr("TikTok, Instagram Reels, YouTube Shorts.");
  $("result-card").classList.toggle("thumb-wide", design.format === "16:9");
  paintRanges();
  renderTextControls();
}

// Les textes du style : un champ chacun, avec sa police, sa taille et ses couleurs.
function renderTextControls() {
  const design = thumb.design;
  const box = $("tb-texts");
  if (!design) {
    box.replaceChildren();
    return;
  }
  const roles = THUMB_ROLES.filter((role) => textLayers(design, role).length);
  box.replaceChildren(...roles.map((role) => {
    const layer = textLayers(design, role)[0];
    const input = el("textarea", { rows: role === "title" ? "2" : "1", "data-role": role, spellcheck: "true",
      placeholder: role === "title" ? tr("Écrivez votre titre") : tr("Facultatif"), "aria-label": tr(ROLE_LABELS[role]) });
    input.value = design.texts[role] ?? (role === "title" ? "" : tr(layer.default || ""));
    input.addEventListener("input", () => {
      beginThumbChange(`text-${role}`);
      design.texts[role] = input.value;
      thumbChanged({ cards: true });
    });
    input.addEventListener("focus", () => selectRole(role, true));
    const head = el("div", { class: "tb-text-head" }, el("span", { class: "field-label" }, tr(ROLE_LABELS[role])),
      el("span", { class: "spacer" }));
    if (role === "title") {
      const suggest = el("button", { type: "button", class: "btn quiet small", title: tr("Une autre phrase de la transcription") },
        tr("Proposer un titre"));
      suggest.addEventListener("click", suggestTitle);
      head.append(suggest);
    }
    const font = el("select", { "aria-label": tr("Police") });
    for (const f of Object.values(studio.fonts)) font.append(el("option", { value: f.id }, f.name));
    font.value = layer.font;
    font.style.fontFamily = `"AT-${layer.font}", var(--font)`;
    font.addEventListener("change", () => {
      font.style.fontFamily = `"AT-${font.value}", var(--font)`;
      setLayerProp(role, "font", font.value);
    });
    const size = el("input", { type: "range", class: "rng", min: "40", max: "200", step: "5", value: String(percent(layer.scale)),
      "aria-label": tr("Taille du texte") });
    size.addEventListener("input", () => setLayerProp(role, "scale", Number(size.value) / 100, "size"));
    const color = (prop, label) => {
      const picker = el("input", { type: "color", "aria-label": tr(label) });
      picker.value = layer[prop].toLowerCase();
      picker.addEventListener("input", () => setLayerProp(role, prop, picker.value.toUpperCase(), prop));
      return el("label", { class: "color-chip" }, picker, el("span", {}, tr(label)));
    };
    const upper = el("input", { type: "checkbox" });
    upper.checked = layer.uppercase;
    upper.addEventListener("change", () => setLayerProp(role, "uppercase", upper.checked));
    const row = el("div", { class: "tb-text-row" },
      el("span", { class: "select small" }, font),
      el("label", { class: "tb-size", title: tr("Taille du texte") }, el("span", {}, tr("Taille")), size),
      color("color", "Texte"), color("accent", "Mots en valeur"));
    if (layer.box !== "none") row.append(color("box_color", "Fond"));
    if (layer.outline > 0) row.append(color("outline_color", "Contour"));
    row.append(el("label", { class: "chip-check", title: tr("Tout en majuscules") }, upper,
      el("span", {}, icon("check"), tr("MAJUSCULES"))));
    return el("div", { class: `tb-text${role === thumb.selected && thumb.showSelection ? " selected" : ""}`, "data-role": role },
      head, input, row);
  }));
  paintRanges();
}

function setLayerProp(role, prop, value, kind = prop) {
  beginThumbChange(`${role}-${kind}`);
  for (const layer of textLayers(thumb.design, role)) layer[prop] = value;
  thumbChanged({ cards: false });
}

function selectRole(role, show) {
  thumb.selected = role;
  thumb.showSelection = show;
  for (const block of document.querySelectorAll(".tb-text")) {
    block.classList.toggle("selected", show && block.dataset.role === role);
  }
  scheduleThumbDraw();
}

// Après chaque modification : aperçu redessiné, réglages enregistrés.
function thumbChanged({ cards = false, frame = false } = {}) {
  scheduleThumbDraw();
  if (cards) scheduleCardsDraw(250);
  if (frame) scheduleExactFrame(0);
  scheduleThumbSave();
}

function chooseStyle(style) {
  beginThumbChange(`style-${Date.now()}`);
  applyStyleTo(thumb.design, style);
  writeThumbControls();
  thumbChanged();
  for (const button of document.querySelectorAll(".tb-style-btn")) {
    button.setAttribute("aria-pressed", String(button.dataset.style === style.id));
  }
}

// ---------------------------------------------------------------------------
// Titres proposés (phrases de la transcription)
// ---------------------------------------------------------------------------

// Petits mots jamais mis en valeur (questions, liaisons).
const PLAIN_WORDS = new Set(["comment", "pourquoi", "quand", "quoi", "quel", "quelle", "quels", "quelles", "combien",
  "parce", "pendant", "toujours", "vraiment", "because", "should", "would", "could", "about", "there", "their",
  "which", "where", "while", "these", "those", "really"]);

// Le mot le plus long est mis en valeur (*mot*), comme sur TikTok.
function accentuate(text) {
  const words = text.split(" ");
  let best = -1;
  let length = 3;
  words.forEach((word, i) => {
    const core = word.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
    if (core.length > length && !PLAIN_WORDS.has(core.toLocaleLowerCase(LOCALE)) && !core.includes("'")) {
      best = i;
      length = core.length;
    }
  });
  if (best < 0) return text;
  const core = words[best].replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
  words[best] = words[best].replace(core, `*${core}*`);
  return words.join(" ");
}

async function loadTitles() {
  if (thumb.titles || !thumb.jobId) return;
  const view = state.view;
  try {
    const data = await (await api(`/api/jobs/${thumb.jobId}/thumbnail/titles?time=${thumb.design.time.toFixed(2)}`)).json();
    if (!stillShowing(view)) return;
    thumb.titles = data.titles;
    thumb.titleIndex = 0;
    if (thumb.design && thumb.design.texts.title === undefined) { // pas encore de titre : la meilleure phrase
      thumb.design.texts.title = thumb.titles.length ? accentuate(thumb.titles[0]) : "";
      renderTextControls();
      thumbChanged({ cards: true });
    }
  } catch (error) {
    console.error(error);
  }
}

function suggestTitle() {
  if (state.result && state.result.transcribed === false) { // les titres viennent de ce qui est dit
    showToast(tr("Les titres proposés viennent de ce qui est dit : transcrivez d'abord la vidéo."), tr("Transcrire la vidéo"),
      () => ($("transcribe-btn").disabled ? selectModule("subtitles") : transcribeProject()));
    return;
  }
  if (!thumb.titles || !thumb.titles.length) {
    showToast(tr("Aucune phrase de la transcription ne convient : écrivez votre titre."));
    return;
  }
  thumb.titleIndex = (thumb.titleIndex + 1) % thumb.titles.length;
  beginThumbChange(`suggest-${Date.now()}`);
  thumb.design.texts.title = accentuate(thumb.titles[thumb.titleIndex]);
  const input = document.querySelector('#tb-texts textarea[data-role="title"]');
  if (input) input.value = thumb.design.texts.title;
  thumbChanged({ cards: true });
}

// ---------------------------------------------------------------------------
// Images proposées
// ---------------------------------------------------------------------------

async function loadProposals() {
  if (thumb.proposals || !thumb.hasFile) return;
  const strip = $("tb-strip");
  strip.replaceChildren(el("span", { class: "tb-strip-note" }, tr("Recherche des meilleures images…")));
  const view = state.view;
  try {
    const data = await (await api(`/api/jobs/${thumb.jobId}/thumbnail/proposals`)).json();
    if (!stillShowing(view)) return;
    thumb.proposals = data.frames;
  } catch (error) {
    if (!stillShowing(view)) return;
    thumb.proposals = [];
    console.error(error);
  }
  renderStrip();
  const best = thumb.proposals.find((p) => p.best);
  if (best && thumb.autoTime && thumb.active) setCaptureTime(best.time);
  thumb.autoTime = false;
}

function renderStrip() {
  const strip = $("tb-strip");
  if (!thumb.proposals || !thumb.proposals.length) {
    strip.replaceChildren(thumb.proposals ? el("span", { class: "tb-strip-note" }, tr("Aucune image proposée pour cette vidéo.")) : "");
    return;
  }
  strip.replaceChildren(...thumb.proposals.map((proposal) => {
    const image = el("img", { alt: "", loading: "lazy", draggable: "false",
      src: `/api/jobs/${thumb.jobId}/thumbnail/frame?time=${proposal.time}&height=192&v=${thumb.mediaVersion}` });
    const button = el("button", { type: "button", class: "tb-shot", "data-time": String(proposal.time), "aria-pressed": "false",
      title: tr("Prendre l'image de {time}", { time: formatCueTime(proposal.time) }) },
    image, el("span", { class: "tb-shot-time" }, formatClock(proposal.time)));
    if (proposal.best) button.append(el("span", { class: "tb-best" }, tr("Conseillée")));
    button.addEventListener("click", () => setCaptureTime(proposal.time));
    return button;
  }));
  updateStripSelection();
}

function updateStripSelection() {
  const time = thumb.design ? thumb.design.time : -1;
  for (const button of document.querySelectorAll(".tb-shot")) {
    button.setAttribute("aria-pressed", String(Math.abs(Number(button.dataset.time) - time) < 0.05));
  }
}

function setCaptureTime(time) {
  videoEl().pause();
  seekTo(time); // (studio.js) : la frise et le lecteur suivent, puis thumbTimeChanged
}

// Le moment affiché a changé (frise, flèches, lecture) : appelé par studio.js.
function thumbTimeChanged(t) {
  if (!thumb.active || !thumb.design) return;
  if (Math.abs(t - thumb.design.time) < 0.0005) return;
  thumb.design.time = t;
  thumb.autoTime = false;
  updateStripSelection();
  scheduleThumbSave();
  captureLive();
  scheduleExactFrame();
}

function stepFrame(direction) {
  const fps = studio.video && studio.video.fps > 0 ? studio.video.fps : 30;
  videoEl().pause();
  seekTo(currentTime() + direction / fps);
}

// ---------------------------------------------------------------------------
// Sur l'aperçu : glisser un texte pour le déplacer, glisser l'image pour
// choisir la partie visible.
// ---------------------------------------------------------------------------

function canvasPoint(event) {
  const rect = thumbCanvas().getBoundingClientRect();
  const [W, H] = thumbSize();
  return { x: ((event.clientX - rect.left) / rect.width) * W, y: ((event.clientY - rect.top) / rect.height) * H };
}

function textAt(point) {
  const margin = 0.02 * Math.min(...thumbSize());
  for (const box of [...thumb.boxes].reverse()) {
    const dx = point.x - box.cx;
    const dy = point.y - box.cy;
    const cos = Math.cos(-box.angle);
    const sin = Math.sin(-box.angle);
    const x = dx * cos - dy * sin;
    const y = dx * sin + dy * cos;
    if (Math.abs(x) <= box.w / 2 + margin && Math.abs(y) <= box.h / 2 + margin) return box;
  }
  return null;
}

function canPan() {
  const base = pictureOf(thumb.design);
  if (!base) return false;
  const [W, H] = thumbSize();
  const rect = pictureRect(thumb.design, base, W, H);
  return Math.abs(rect.w - W) > 1 || Math.abs(rect.h - H) > 1;
}

function onThumbPointerDown(event) {
  if (event.button !== 0 || !thumb.design) return;
  const point = canvasPoint(event);
  const box = textAt(point);
  const landscape = thumbSize()[0] > thumbSize()[1];
  if (box) {
    selectRole(box.role, true);
    const origins = textLayers(thumb.design, box.role).map((layer) => {
      const g = geometry(layer, landscape);
      return { layer, x: g.x, y: g.y };
    });
    thumb.drag = { kind: "text", start: point, origins, landscape, moved: false };
  } else {
    if (thumb.showSelection) selectRole(thumb.selected, false);
    thumb.drag = { kind: "image", start: point, pan: [thumb.design.pan_x, thumb.design.pan_y], moved: false };
  }
  thumbCanvas().setPointerCapture(event.pointerId);
}

function onThumbPointerMove(event) {
  const canvas = thumbCanvas();
  const drag = thumb.drag;
  const point = canvasPoint(event);
  if (!drag) {
    const onText = Boolean(textAt(point));
    canvas.classList.toggle("on-text", onText);
    canvas.classList.toggle("on-image", !onText && canPan());
    return;
  }
  const [W, H] = thumbSize();
  const dx = point.x - drag.start.x;
  const dy = point.y - drag.start.y;
  if (!drag.moved && Math.hypot(dx, dy) < 0.006 * Math.min(W, H)) return; // simple clic
  if (!drag.moved) {
    beginThumbChange(`drag-${Date.now()}`);
    drag.moved = true;
    canvas.classList.add("dragging");
  }
  if (drag.kind === "text") {
    for (const origin of drag.origins) {
      let x = Math.min(1, Math.max(0, origin.x + dx / W));
      const y = Math.min(1, Math.max(0, origin.y + dy / H));
      if (Math.abs(x - 0.5) < 0.012) x = 0.5; // aimanté au milieu
      const target = drag.landscape ? origin.layer.wide : origin.layer;
      target.x = Math.round(x * 1000) / 1000;
      target.y = Math.round(y * 1000) / 1000;
    }
  } else if (pictureOf(thumb.design)) {
    const rect = pictureRect({ ...thumb.design, pan_x: 0.5, pan_y: 0.5 }, pictureOf(thumb.design), W, H);
    const pan = (start, delta, free) => (Math.abs(free) > 1 ? Math.min(1, Math.max(0, start + delta / free)) : start);
    thumb.design.pan_x = Math.round(pan(drag.pan[0], dx, W - rect.w) * 1000) / 1000;
    thumb.design.pan_y = Math.round(pan(drag.pan[1], dy, H - rect.h) * 1000) / 1000;
  }
  scheduleThumbDraw();
}

function onThumbPointerUp() {
  const drag = thumb.drag;
  if (!drag) return;
  thumb.drag = null;
  thumbCanvas().classList.remove("dragging");
  if (drag.moved) thumbChanged();
}

function onThumbDoubleClick(event) {
  const box = textAt(canvasPoint(event));
  if (!box) return;
  const input = document.querySelector(`#tb-texts textarea[data-role="${box.role}"]`);
  if (input) {
    input.scrollIntoView({ block: "center", behavior: "smooth" });
    input.focus();
    input.select();
  }
}

// ---------------------------------------------------------------------------
// Annuler / rétablir (les modifications rapprochées comptent pour une)
// ---------------------------------------------------------------------------

function beginThumbChange(kind) {
  const now = Date.now();
  const same = thumb.lastChange.kind === kind && now - thumb.lastChange.at < UNDO_PAUSE_MS;
  thumb.lastChange = { kind, at: now };
  if (same || !thumb.design) return;
  thumb.undo.push(structuredClone(thumb.design));
  if (thumb.undo.length > 100) thumb.undo.shift();
  thumb.redo = [];
  updateThumbUndoButtons();
}

function restoreThumb(saved) {
  saved.time = thumb.design.time; // le moment choisi ne fait pas partie des modifications annulées
  thumb.design = saved;
  thumb.lastChange = { kind: "", at: 0 };
  writeThumbControls();
  thumbChanged({ cards: true, frame: true });
  updateThumbUndoButtons();
}

function undoThumb() {
  if (!thumb.undo.length) return;
  thumb.redo.push(structuredClone(thumb.design));
  restoreThumb(thumb.undo.pop());
}

function redoThumb() {
  if (!thumb.redo.length) return;
  thumb.undo.push(structuredClone(thumb.design));
  restoreThumb(thumb.redo.pop());
}

function updateThumbUndoButtons() {
  $("tb-undo").disabled = !thumb.undo.length;
  $("tb-redo").disabled = !thumb.redo.length;
}

// ---------------------------------------------------------------------------
// Enregistrement : réglages gardés avec le projet, image sur l'ordinateur
// ---------------------------------------------------------------------------

function scheduleThumbSave() {
  if (!thumb.jobId || !thumb.design) return;
  thumb.saveFor = thumb.jobId;
  clearTimeout(thumb.saveTimer);
  thumb.saveTimer = setTimeout(saveThumbDesign, 700);
}

async function saveThumbDesign() {
  clearTimeout(thumb.saveTimer);
  thumb.saveTimer = null;
  const jobId = thumb.saveFor;
  const design = thumb.design;
  if (!jobId || !design) return;
  try {
    await api(`/api/jobs/${jobId}/thumbnail`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ design }),
    });
  } catch (error) {
    showError(tr("Les réglages de la miniature n'ont pas pu être enregistrés : {message}", { message: error.message }));
  }
}

// La miniature à sa taille réelle, en fichier JPG ou PNG.
async function thumbnailBlob(design, base, width, height, type) {
  await fontsReady(design);
  const canvas = document.createElement("canvas");
  renderThumbnail(canvas, design, base, { width, height, scale: 1 });
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error(tr("L'image n'a pas pu être créée.")))), type, 0.92);
  });
}

async function saveThumbnailImage() {
  const design = thumb.design;
  if (!design || !thumb.hasFile) return;
  const button = $("tb-save-btn");
  button.disabled = true;
  const jobId = thumb.jobId;
  try {
    const base = design.own_image ? await ownPicture() : await exactBase();
    const [W, H] = THUMB_SIZES[design.format];
    const type = design.image_format === "png" ? "image/png" : "image/jpeg";
    const blob = await thumbnailBlob(design, base, W, H, type);
    const query = `kind=export&format=${design.image_format}&size=${encodeURIComponent(design.format)}`;
    const data = await (await api(`/api/jobs/${jobId}/thumbnail/image?${query}`, {
      method: "PUT", headers: { "Content-Type": type }, body: blob,
    })).json();
    await saveFile({ name: data.filename, url: `/api/jobs/${jobId}/thumbnail/image` });
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = !thumb.hasFile;
  }
}

// Appelé par startRender (studio.js) : la miniature, au format de la vidéo
// créée (format vertical compris), est envoyée à l'application juste avant la
// création de la vidéo. Renvoie sa durée à l'écran (en secondes, 0 pour une
// seule image), null sans miniature, ou undefined si un autre projet a été
// ouvert entre-temps (rien n'est envoyé).
async function prepareIntro(jobId, view) {
  const design = thumb.design;
  if (!design || !design.intro || !studio.video || !thumb.ready) return null;
  // Taille de la vidéo créée (nombres pairs, comme vertical_crop de video.py) :
  // la mise en page (large ou haute) est celle de la vidéo finale.
  const frame = outputFrame(); // (studio.js)
  const width = Math.max(2, Math.floor(frame.width / 2) * 2);
  const height = Math.max(2, Math.floor(frame.height / 2) * 2);
  const base = design.own_image ? await ownPicture() : await exactBase();
  if (!stillShowing(view) || thumb.jobId !== jobId) return undefined;
  const blob = await thumbnailBlob(design, base, width, height, "image/png");
  if (!stillShowing(view) || thumb.jobId !== jobId) return undefined;
  await api(`/api/jobs/${jobId}/thumbnail/image?kind=intro&format=png`, {
    method: "PUT", headers: { "Content-Type": "image/png" }, body: blob,
  });
  if (!stillShowing(view)) return undefined;
  return design.intro_seconds;
}

function thumbnailIntroWanted() {
  return Boolean(thumb.design && thumb.design.intro);
}

// La vidéo avec la miniature au début, créée depuis ce module : avec ses
// sous-titres si elle en a (vidéo transcrite), au choix.
function renderThumbRender() {
  const on = Boolean(thumb.design && thumb.design.intro);
  $("tb-render").hidden = !on;
  if (!on) return;
  const transcribed = !(state.result && state.result.transcribed === false);
  const withCues = transcribed && studio.cues.length > 0;
  $("tb-render-subtitles-row").hidden = !withCues;
  let hint = "";
  if (!thumb.hasFile) hint = tr("La vidéo n'est plus disponible : elle a été déplacée ou supprimée.");
  else if (!transcribed) hint = tr("La vidéo n'est pas encore transcrite : elle est créée sans sous-titres.");
  else if (!withCues) hint = tr("Aucune parole dans cette vidéo : elle est créée avec la miniature seule.");
  $("tb-render-hint").textContent = hint;
  $("tb-render-hint").hidden = !hint;
}

function renderWithThumbnail() {
  const withCues = !$("tb-render-subtitles-row").hidden && $("tb-render-subtitles").checked;
  startRender({ intro: true, cues: withCues ? studio.cues : [] }); // studio.js
}

// ---------------------------------------------------------------------------
// Mes styles
// ---------------------------------------------------------------------------

function openStyleDialog() {
  if (!thumb.design) return;
  const current = findStyle(thumb.design.style);
  $("tb-style-name").value = current && thumb.mine.includes(current) ? current.name : "";
  $("tb-style-error").hidden = true;
  $("tb-style-dialog").showModal();
  $("tb-style-name").focus();
}

async function saveStyle() {
  const name = $("tb-style-name").value.trim();
  if (!name) {
    $("tb-style-error").textContent = tr("Donnez un nom au style.");
    $("tb-style-error").hidden = false;
    return;
  }
  const design = thumb.design;
  // Le texte secondaire et l'étiquette sont gardés (ils servent souvent d'une vidéo à l'autre), pas le titre.
  const layers = design.layers.map((layer) => (layer.type === "text"
    ? { ...layer, default: layer.role === "title" ? "" : (design.texts[layer.role] ?? layer.default) }
    : layer));
  $("tb-style-ok").disabled = true;
  try {
    const data = await (await api("/api/thumbnail/styles", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, filters: design.filters, layers }),
    })).json();
    thumb.mine = data.mine;
    design.style = data.style.id;
    $("tb-style-dialog").close();
    renderStyleCards();
    scheduleThumbSave();
    showToast(tr("Style « {name} » enregistré : il est dans « Mes styles ».", { name: data.style.name }));
  } catch (error) {
    $("tb-style-error").textContent = error.message;
    $("tb-style-error").hidden = false;
  } finally {
    $("tb-style-ok").disabled = false;
  }
}

async function deleteStyle(style) {
  if (!(await askConfirm(tr("Supprimer le style « {name} » ?", { name: style.name }),
    tr("Les miniatures déjà enregistrées ne changent pas."), tr("Supprimer")))) return;
  try {
    const data = await (await api(`/api/thumbnail/styles/${encodeURIComponent(style.id)}`, { method: "DELETE" })).json();
    thumb.mine = data.mine;
    renderStyleCards();
  } catch (error) {
    showError(error.message);
  }
}

// ---------------------------------------------------------------------------
// Mise en place
// ---------------------------------------------------------------------------

// Le module Miniature est affiché (ou quitté) : appelé par selectModule (app.js).
function thumbnailModuleChanged(shown) {
  if (!shown) {
    if (thumb.active && thumb.saveTimer) saveThumbDesign();
    thumb.active = false;
    $("result-card").classList.remove("thumb-wide");
    return;
  }
  if (!studio.video) return;
  thumb.active = true;
  const design = ensureDesign();
  if (!design) return;
  writeThumbControls(); // et la création de la vidéo avec la miniature (renderThumbRender)
  renderStyleCards();
  updateThumbUndoButtons();
  fitThumbCanvas();
  videoEl().pause();
  if (Math.abs(currentTime() - design.time) > 0.0005) seekTo(design.time);
  const ready = thumb.base && thumb.base.exact && thumb.base.key === frameKey(design);
  if (!ready) captureLive(); // l'image du lecteur, en attendant celle en pleine qualité
  drawThumbPreview();
  scheduleExactFrame(0);
  loadProposals();
  loadTitles();
}

// Un projet est ouvert (app.js : showResult).
function setupThumbnail(job) {
  resetThumbnail();
  thumb.view = state.view;
  thumb.jobId = state.jobId;
  thumb.mediaVersion = job.result.media_version || ""; // nouvelle version de la vidéo : pas d'ancienne image
  thumb.hasFile = Boolean(job.result.video && job.result.has_file);
  thumb.hasOwn = Boolean(job.result.own_thumbnail);
  thumb.design = job.result.video ? normalizeDesign(job.result.thumbnail) : null;
  $("tb-notice").hidden = thumb.hasFile;
  $("tb-notice").textContent = tr("La vidéo n'est plus disponible : la miniature ne peut pas être créée. Relancez la transcription du fichier.");
  $("tb-save-btn").disabled = !thumb.hasFile;
  $("vs-intro").checked = Boolean(thumb.design && thumb.design.intro);
  $("vs-intro").disabled = !thumb.hasFile;
}

function resetThumbnail() {
  if (thumb.saveTimer) saveThumbDesign(); // réglages en attente : enregistrés avant de passer à autre chose
  clearTimeout(thumb.frameTimer);
  clearTimeout(thumb.cardsTimer);
  thumb.frameRequest += 1;
  Object.assign(thumb, {
    jobId: null, hasFile: false, design: null, autoTime: false, active: false, base: null, hasOwn: false, own: null,
    ownLoad: null, proposals: null,
    titles: null, titleIndex: 0, selected: "title", showSelection: false, boxes: [], drag: null, undo: [], redo: [],
    lastChange: { kind: "", at: 0 }, saveFor: null,
  });
  $("tb-strip").replaceChildren();
  $("tb-texts").replaceChildren();
  $("result-card").classList.remove("thumb-wide");
  $("thumb-empty").hidden = true;
  setThumbLoading(false);
  updateThumbUndoButtons();
}

// Commandes du panneau : chacune modifie les réglages, puis l'aperçu est redessiné.
function bindThumbControls() {
  const design = () => thumb.design;
  for (const radio of document.querySelectorAll('input[name="tb-picture"]')) {
    radio.addEventListener("change", () => {
      const own = radio.value === "own";
      beginThumbChange(`picture-${Date.now()}`);
      design().own_image = own;
      writeThumbControls();
      thumbChanged({ cards: !own, frame: !own });
      if (own && !thumb.hasOwn) chooseOwnImage(); // pas encore d'image : la fenêtre de choix s'ouvre
    });
  }
  $("tb-own-choose").addEventListener("click", chooseOwnImage);
  $("thumb-empty").addEventListener("click", chooseOwnImage);
  $("tb-own-input").addEventListener("change", () => importOwnImage($("tb-own-input").files[0]));
  for (const radio of document.querySelectorAll('input[name="tb-format"]')) {
    radio.addEventListener("change", () => {
      beginThumbChange(`format-${Date.now()}`);
      design().format = radio.value;
      writeThumbControls();
      fitThumbCanvas();
      renderStyleCards();
      thumbChanged();
    });
  }
  for (const radio of document.querySelectorAll('input[name="tb-fit"]')) {
    radio.addEventListener("change", () => {
      beginThumbChange(`fit-${Date.now()}`);
      design().fit = radio.value;
      thumbChanged({ cards: true });
    });
  }
  $("tb-zoom").addEventListener("input", () => {
    beginThumbChange("zoom");
    design().zoom = Number($("tb-zoom").value) / 100;
    $("tb-zoom-value").textContent = $("tb-zoom").value;
    thumbChanged({ cards: true });
  });
  $("tb-recenter").addEventListener("click", () => {
    beginThumbChange(`recenter-${Date.now()}`);
    Object.assign(design(), { zoom: 1, pan_x: 0.5, pan_y: 0.5 });
    writeThumbControls();
    thumbChanged({ cards: true });
  });
  $("tb-subtitles").addEventListener("change", () => {
    beginThumbChange(`subtitles-${Date.now()}`);
    design().subtitles = $("tb-subtitles").checked;
    thumbChanged({ frame: true });
  });
  for (const name of ["brightness", "contrast", "saturation", "vignette"]) {
    $(`tb-${name}`).addEventListener("input", () => {
      beginThumbChange(name);
      design().filters[name] = Number($(`tb-${name}`).value) / 100;
      $(`tb-${name}-value`).textContent = $(`tb-${name}`).value;
      thumbChanged();
    });
  }
  $("tb-filters-reset").addEventListener("click", () => {
    const style = findStyle(design().style);
    beginThumbChange(`filters-${Date.now()}`);
    design().filters = { ...thumb.filterDefaults, ...(style ? style.filters : {}) };
    writeThumbControls();
    thumbChanged();
  });
  for (const radio of document.querySelectorAll('input[name="tb-type"]')) {
    radio.addEventListener("change", () => {
      design().image_format = radio.value;
      scheduleThumbSave();
    });
  }
  const setIntro = (on) => {
    const d = ensureDesign();
    if (!d) { // styles pas encore reçus de l'application : rien n'est changé
      $("vs-intro").checked = false;
      $("tb-intro").checked = false;
      return;
    }
    d.intro = on;
    $("tb-intro").checked = on;
    $("vs-intro").checked = on;
    $("tb-intro-options").hidden = !on;
    renderThumbRender();
    scheduleThumbSave();
  };
  $("tb-render-btn").addEventListener("click", renderWithThumbnail);
  $("tb-intro").addEventListener("change", () => setIntro($("tb-intro").checked));
  $("vs-intro").addEventListener("change", () => setIntro($("vs-intro").checked));
  for (const radio of document.querySelectorAll('input[name="tb-intro-seconds"]')) {
    radio.addEventListener("change", () => {
      design().intro_seconds = Number(radio.value);
      scheduleThumbSave();
    });
  }
  $("tb-guides").addEventListener("change", () => {
    try {
      localStorage.setItem("auto-transcript-thumb-guides", $("tb-guides").checked ? "1" : "0");
    } catch {
      /* stockage indisponible : sans importance */
    }
    scheduleThumbDraw();
  });
  try {
    $("tb-guides").checked = localStorage.getItem("auto-transcript-thumb-guides") !== "0";
  } catch {
    /* stockage indisponible */
  }
  $("tb-save-btn").addEventListener("click", saveThumbnailImage);
  $("tb-save-style").addEventListener("click", openStyleDialog);
  $("tb-style-ok").addEventListener("click", saveStyle);
  $("tb-style-cancel").addEventListener("click", () => $("tb-style-dialog").close());
  $("tb-style-close").addEventListener("click", () => $("tb-style-dialog").close());
  $("tb-style-name").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      saveStyle();
    }
  });
  $("tb-undo").addEventListener("click", undoThumb);
  $("tb-redo").addEventListener("click", redoThumb);
  $("tb-prev-frame").addEventListener("click", () => stepFrame(-1));
  $("tb-next-frame").addEventListener("click", () => stepFrame(1));
}

// Appelé à la fin de initStudio (studio.js), quand les polices sont connues.
async function initThumbnail() {
  bindThumbControls();
  const canvas = thumbCanvas();
  canvas.addEventListener("pointerdown", onThumbPointerDown);
  canvas.addEventListener("pointermove", onThumbPointerMove);
  canvas.addEventListener("pointerup", onThumbPointerUp);
  canvas.addEventListener("pointercancel", onThumbPointerUp);
  canvas.addEventListener("dblclick", onThumbDoubleClick);
  new ResizeObserver(() => {
    if (thumb.active) fitThumbCanvas();
  }).observe($("thumb-view"));
  const v = videoEl();
  v.addEventListener("seeked", () => {
    if (!thumb.active || !thumb.design) return;
    const shown = thumb.base && thumb.base.exact && thumb.base.key === frameKey(thumb.design);
    if (!shown) captureLive();
  });
  v.addEventListener("pause", () => {
    if (thumb.active) scheduleExactFrame();
  });
  document.fonts.addEventListener("loadingdone", () => {
    if (!thumb.active) return;
    scheduleThumbDraw();
    scheduleCardsDraw();
  });
  // Image par image : touches « , » et « . » (comme dans les logiciels de montage).
  document.addEventListener("keydown", (event) => {
    if (!thumb.active || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target.closest("input, textarea, select, button, [contenteditable], dialog")) return;
    if (event.key === "," || event.key === ".") {
      event.preventDefault();
      stepFrame(event.key === "," ? -1 : 1);
    }
  });
  try {
    const data = await (await api("/api/thumbnail/styles")).json();
    thumb.builtin = data.builtin;
    thumb.mine = data.mine;
    thumb.defaultStyle = data.default_style;
    thumb.layerDefaults = data.layer_defaults;
    thumb.filterDefaults = data.filter_defaults;
    thumb.ready = true;
  } catch (error) {
    console.error(error);
    return;
  }
  // Un projet déjà ouvert pendant le chargement (page rechargée) : réglages complétés.
  if (thumb.design) thumb.design = normalizeDesign(thumb.design);
  if ($("result-card").dataset.module === "thumbnail" && !$("result-card").hidden) thumbnailModuleChanged(true);
}
