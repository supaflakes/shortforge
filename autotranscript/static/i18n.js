"use strict";

// ---------------------------------------------------------------------------
// Langue de l'interface : français ou anglais.
//
// Le texte français reste écrit tel quel dans le code et dans index.html ; il
// sert de clé dans le dictionnaire anglais (fichiers i18n-en*.js) :
//   tr("Lancer la transcription")             → « Start transcription »
//   tr("Calcul par {device}.", { device })     → valeurs glissées à la place de {…}
//   trn(n, "{n} mot", "{n} mots")              → singulier ou pluriel selon n
// Un message du serveur, déjà rempli (« Le modèle Whisper Base n'est pas
// téléchargé. »), est reconnu grâce aux modèles du dictionnaire qui
// contiennent des {…}. Un texte absent du dictionnaire reste en français.
// ---------------------------------------------------------------------------

const LANG_KEY = "auto-transcript-lang";
const LANGS = ["fr", "en"];

function detectLang() {
  try {
    const stored = localStorage.getItem(LANG_KEY);
    if (LANGS.includes(stored)) return stored;
  } catch {
    /* stockage indisponible */
  }
  // Première fois : la langue de l'ordinateur (français, sinon anglais).
  const system = String((navigator.languages && navigator.languages[0]) || navigator.language || "fr");
  return system.toLowerCase().startsWith("fr") ? "fr" : "en";
}

const LANG = detectLang();
const LOCALE = LANG === "en" ? "en-US" : "fr-FR"; // nombres et dates
const I18N = { en: {} }; // rempli par les fichiers i18n-en*.js

const normalizeText = (text) => String(text).replace(/\s+/g, " ").trim();

let lookup = null; // texte français normalisé → texte anglais
let patterns = null; // modèles avec des {…}, pour les messages déjà remplis

function dictionary() {
  if (lookup) return lookup;
  lookup = new Map();
  patterns = [];
  for (const [french, english] of Object.entries(I18N[LANG] || {})) {
    const key = normalizeText(french);
    lookup.set(key, english);
    const names = [...key.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
    if (!names.length) continue;
    const source = key.split(/\{\w+\}/).map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("(.+?)");
    patterns.push({ regex: new RegExp(`^${source}$`, "s"), names, english, weight: key.replace(/\{\w+\}/g, "").length });
  }
  patterns.sort((a, b) => b.weight - a.weight); // les modèles les plus précis d'abord
  return lookup;
}

function fill(template, vars) {
  return template.replace(/\{(\w+)\}/g, (whole, name) => (name in vars ? String(vars[name]) : whole));
}

// Traduit un texte français (voir plus haut). `vars` : valeurs des {…}.
function tr(text, vars = {}) {
  if (text === null || text === undefined) return "";
  text = String(text);
  if (LANG === "fr" || !text) return fill(text, vars);
  const key = normalizeText(text);
  const known = dictionary().get(key);
  if (known !== undefined) return fill(known, vars);
  // Message déjà rempli : on retrouve le modèle, et on traduit aussi les morceaux connus.
  for (const pattern of patterns) {
    const match = pattern.regex.exec(key);
    if (!match) continue;
    const values = {};
    pattern.names.forEach((name, i) => {
      const value = match[i + 1];
      values[name] = lookup.has(value) ? lookup.get(value) : value;
    });
    return fill(pattern.english, values);
  }
  return fill(text, vars);
}

// Même texte français, sens différent selon l'endroit (« Lecture » : l'étape
// où le fichier est lu, ou le bouton qui lance la lecture) : le dictionnaire
// peut avoir une entrée « contexte|texte », sinon c'est l'entrée « texte ».
function trc(context, text, vars = {}) {
  if (LANG !== "fr" && dictionary().has(`${context}|${normalizeText(text)}`)) {
    return fill(lookup.get(`${context}|${normalizeText(text)}`), vars);
  }
  return tr(text, vars);
}

// Singulier ou pluriel : en français, 0 et 1 sont au singulier ; en anglais, seul 1 l'est.
function trn(n, one, many, vars = {}) {
  const plural = LANG === "en" ? n !== 1 : n > 1;
  return tr(plural ? many : one, { n: Number(n).toLocaleString(LOCALE), ...vars });
}

// Traduit le texte écrit dans index.html (textes et bulles d'aide), au démarrage.
function translateDocument(root = document.body) {
  document.documentElement.lang = LANG;
  if (LANG === "fr") return;
  document.title = tr(document.title);
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const parent = node.parentElement;
    if (!parent || parent.closest("script, style")) continue;
    const key = normalizeText(node.nodeValue);
    if (!key || !dictionary().has(key)) continue;
    const lead = /^\s/.test(node.nodeValue) ? " " : "";
    const trail = /\s$/.test(node.nodeValue) ? " " : "";
    node.nodeValue = lead + lookup.get(key) + trail;
  }
  for (const attribute of ["title", "aria-label", "placeholder", "alt"]) {
    for (const element of root.querySelectorAll(`[${attribute}]`)) {
      const key = normalizeText(element.getAttribute(attribute));
      if (key && dictionary().has(key)) element.setAttribute(attribute, lookup.get(key));
    }
  }
}

function setLang(lang) {
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {
    /* stockage indisponible : le choix vaut pour cette fois */
  }
}
