"use strict";

// ---------------------------------------------------------------------------
// Texte cliquable (fichiers audio) : le texte complet, mot par mot, qui suit
// la lecture. Un clic sur un mot va à ce moment ; un double-clic ouvre un
// petit champ pour corriger ce mot ; une sélection de plusieurs mots, puis
// Entrée ou le bouton « Corriger la sélection », corrige tout le passage.
// Les corrections sont reportées dans le texte exporté (review.py : edit),
// avec annuler et rétablir (review.py : restore). Les mots à vérifier sont
// soulignés, comme dans la liste des sous-titres d'une vidéo.
// ---------------------------------------------------------------------------

const transcript = {
  words: [], // [{ id, start, end, text, speaker, checked, index }] dans l'ordre du texte
  paragraphs: [], // [{ speaker, from, to }] : positions dans words
  spans: [], // l'élément de chaque mot (même ordre que words)
  byId: new Map(), // numéro d'un mot (Word.id) → position dans words
  current: -1, // mot prononcé (surligné)
  editing: null, // { from, to, input } pendant une correction
  deferred: null, // texte rechargé pendant une correction : affiché quand le champ se ferme
  selection: null, // { from, to } : mots sélectionnés à la souris
  undo: [], // corrections du texte, pour annuler : [{ undo: [...], redo: [...] }] (review.py : restore)
  redo: [],
  request: 0,
  busy: 0, // corrections envoyées au serveur et pas encore terminées
  queue: Promise.resolve(), // les corrections partent l'une après l'autre, dans l'ordre
};

const TRANSCRIPT_UNDO_LIMIT = 100;

// Le texte cliquable est affiché pour un fichier audio (une vidéo a l'éditeur de sous-titres).
function transcriptShown() {
  return Boolean(state.result) && !state.result.video;
}

// ---------------------------------------------------------------------------
// Chargement et affichage
// ---------------------------------------------------------------------------

async function loadTranscript(keepScroll = true) {
  const jobId = state.jobId;
  if (!jobId || !transcriptShown()) return;
  const request = ++transcript.request;
  try {
    const data = await (await api(`/api/jobs/${jobId}/text`)).json();
    if (request !== transcript.request || jobId !== state.jobId) return; // une demande plus récente est en cours
    setTranscript(data, keepScroll);
  } catch (error) {
    showError(error.message);
  }
}

function setTranscript(data, keepScroll) {
  if (transcript.editing) { // ne pas fermer le champ que l'utilisateur est en train de remplir
    transcript.deferred = { data, keepScroll };
    return;
  }
  transcript.deferred = null;
  const box = $("transcript");
  const scroll = keepScroll ? box.scrollTop : 0;
  transcript.words = data.words.map(([id, start, end, text, speaker, checked], index) =>
    ({ id, start, end, text, speaker, checked, index }));
  transcript.paragraphs = data.paragraphs;
  transcript.byId = new Map(transcript.words.map((w) => [w.id, w.index]));
  transcript.current = -1;
  clearTranscriptSelection();
  renderTranscript(Boolean(data.has_speakers));
  box.scrollTop = scroll;
  refreshTranscriptMarks();
  syncTranscript(currentTime(), true);
  updateTranscriptButtons();
}

function renderTranscript(hasSpeakers) {
  const spans = [];
  const nodes = [];
  let previousSpeaker;
  for (const paragraph of transcript.paragraphs) {
    const words = transcript.words.slice(paragraph.from, paragraph.to);
    if (!words.length) continue;
    const block = el("div", { class: "tr-para" });
    const speaker = paragraph.speaker;
    if (hasSpeakers && speaker !== null && speaker !== undefined && speaker !== previousSpeaker) {
      const dot = el("span", { class: "dot" });
      dot.style.setProperty("--speaker", SPEAKER_COLORS[speaker % SPEAKER_COLORS.length]);
      block.append(el("div", { class: "tr-speaker" }, dot,
        el("span", { class: "tr-name", "data-speaker": String(speaker) }, speakerName(speaker))));
    }
    previousSpeaker = speaker;
    block.append(el("button", { class: "tr-time", type: "button", "data-time": String(words[0].start),
      title: tr("Aller à ce moment") }, formatCueTime(words[0].start)));
    const text = el("p", { class: "tr-text" });
    words.forEach((word, i) => {
      if (i) text.append(" ");
      const span = el("span", { class: "w", "data-i": String(word.index) }, word.text);
      spans[word.index] = span;
      text.append(span);
    });
    block.append(text);
    nodes.push(block);
  }
  transcript.spans = spans;
  $("transcript").replaceChildren(...nodes);
  const n = transcript.words.length;
  $("tr-count").textContent = n ? trn(n, "{n} mot", "{n} mots") : "";
  $("tr-empty").hidden = n > 0;
}

// ---------------------------------------------------------------------------
// Suivi de la lecture
// ---------------------------------------------------------------------------

// Mot prononcé au temps t (-1 = aucun) : le dernier mot commencé, tant que le
// suivant n'a pas commencé (sauf après un long silence).
function wordAt(t) {
  const words = transcript.words;
  let low = 0;
  let high = words.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (words[mid].start <= t) low = mid + 1;
    else high = mid - 1;
  }
  const i = high;
  if (i < 0) return -1;
  const word = words[i];
  const next = words[i + 1];
  if (t < word.end + 0.05) return i;
  if (next && t < next.start && next.start - word.end < 2) return i;
  return -1;
}

function syncTranscript(t, force = false) {
  if (!transcript.words.length || !transcriptShown()) return;
  const index = wordAt(t);
  if (index === transcript.current && !force) return;
  const old = transcript.spans[transcript.current];
  if (old) old.classList.remove("now");
  transcript.current = index;
  const span = transcript.spans[index];
  if (!span) return;
  span.classList.add("now");
  // Pendant la lecture, le texte suit (sauf si l'utilisateur sélectionne ou corrige).
  if (!videoEl().paused && !transcript.editing && !transcript.selection) scrollWordIntoView(span);
}

function scrollWordIntoView(span, always = false) {
  const box = $("transcript");
  const top = span.offsetTop - box.offsetTop;
  const visible = top >= box.scrollTop + 8 && top + span.offsetHeight <= box.scrollTop + box.clientHeight - 8;
  if (always || !visible) box.scrollTop = Math.max(0, top - box.clientHeight / 3);
}

function scrollTranscriptToWordId(id) {
  const index = transcript.byId.get(id);
  if (index !== undefined && transcript.spans[index]) scrollWordIntoView(transcript.spans[index], true);
}

// Mots à vérifier (review.js) : soulignés, et le mot affiché dans la carte surligné.
function refreshTranscriptMarks() {
  if (!transcript.spans.length) return;
  transcript.spans.forEach((span, i) => {
    const doubt = doubtOfWord(transcript.words[i].id);
    span.classList.toggle("doubt", doubt >= 0);
    span.classList.toggle("current", doubt >= 0 && doubt === review.current);
  });
}

// Passage trouvé par la recherche (studio.js) : mis en évidence et affiché.
function highlightTranscriptMatch(ids) {
  for (const span of $("transcript").querySelectorAll(".w.found")) span.classList.remove("found");
  const first = transcript.byId.get(ids[0]);
  if (first === undefined) return;
  for (const id of ids) {
    const index = transcript.byId.get(id);
    if (index !== undefined) transcript.spans[index].classList.add("found");
  }
  scrollWordIntoView(transcript.spans[first], true);
}

// ---------------------------------------------------------------------------
// Clics et sélection
// ---------------------------------------------------------------------------

function onTranscriptClick(event) {
  const time = event.target.closest(".tr-time");
  if (time) {
    seekTo(Number(time.dataset.time) + 0.01);
    return;
  }
  const span = event.target.closest(".w");
  if (!span || transcript.editing) return;
  const selection = window.getSelection();
  if (selection && !selection.isCollapsed) return; // le clic qui termine une sélection ne déplace pas la lecture
  const word = transcript.words[Number(span.dataset.i)];
  if (!word) return;
  const doubt = doubtOfWord(word.id);
  if (doubt >= 0) showDoubt(doubt, false); // la carte « À vérifier » montre ce mot
  seekTo(word.start + 0.01);
}

function onTranscriptDoubleClick(event) {
  const span = event.target.closest(".w");
  if (!span) return;
  event.preventDefault();
  const index = Number(span.dataset.i);
  openWordEditor(index, index + 1);
}

// Mots couverts par la sélection de la souris (null si elle ne couvre pas au
// moins deux mots du texte).
function selectedWords() {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0 || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const box = $("transcript");
  if (!box.contains(range.startContainer) || !box.contains(range.endContainer)) return null;
  const spans = transcript.spans.filter((span) => span && range.intersectsNode(span));
  if (spans.length < 2) return null;
  const from = Number(spans[0].dataset.i);
  const to = Number(spans[spans.length - 1].dataset.i) + 1;
  return { from, to, range };
}

function onTranscriptSelection() {
  if (!transcriptShown() || transcript.editing) return;
  const selected = selectedWords();
  const button = $("tr-fix");
  if (!selected) {
    transcript.selection = null;
    button.hidden = true;
    return;
  }
  transcript.selection = { from: selected.from, to: selected.to };
  // Le bouton se place sous la fin de la sélection.
  const view = $("transcript-view").getBoundingClientRect();
  const rects = selected.range.getClientRects();
  const last = rects[rects.length - 1] || selected.range.getBoundingClientRect();
  button.hidden = false;
  const left = Math.max(8, Math.min(last.right - view.left - button.offsetWidth / 2, view.width - button.offsetWidth - 8));
  button.style.left = `${left.toFixed(0)}px`;
  button.style.top = `${(last.bottom - view.top + 6).toFixed(0)}px`;
}

function clearTranscriptSelection() {
  transcript.selection = null;
  $("tr-fix").hidden = true;
}

function fixSelection() {
  const selected = transcript.selection;
  if (!selected) return;
  const selection = window.getSelection();
  if (selection) selection.removeAllRanges();
  clearTranscriptSelection();
  openWordEditor(selected.from, selected.to);
}

// ---------------------------------------------------------------------------
// Correction d'un passage : un champ à la place des mots
// ---------------------------------------------------------------------------

function openWordEditor(from, to) {
  if (!transcript.words.length || from < 0 || to > transcript.words.length || from >= to) return;
  if (transcript.editing) {
    // Fermer l'autre champ peut afficher un texte rechargé entre-temps : les
    // mots sont retrouvés par leur numéro, leur place a pu changer.
    const first = transcript.words[from].id;
    const last = transcript.words[to - 1].id;
    closeWordEditor(false);
    from = transcript.byId.get(first);
    to = transcript.byId.get(last) + 1;
    if (from === undefined || !(to > from)) return;
  }
  clearTranscriptSelection();
  const selection = window.getSelection();
  if (selection) selection.removeAllRanges();
  videoEl().pause();
  const value = transcript.words.slice(from, to).map((w) => w.text).join(" ");
  const input = el("input", { type: "text", class: "tr-editor", "aria-label": tr("Texte corrigé"),
    spellcheck: "false", autocomplete: "off" });
  input.value = value;
  input.style.width = `${Math.min(60, Math.max(6, value.length + 3))}ch`;
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === "Escape") {
      event.preventDefault();
      closeWordEditor(event.key === "Enter");
    }
  });
  input.addEventListener("input", () => {
    input.style.width = `${Math.min(60, Math.max(6, input.value.length + 3))}ch`;
  });
  input.addEventListener("blur", () => closeWordEditor(true));
  const first = transcript.spans[from];
  first.before(input);
  for (let i = from; i < to; i++) transcript.spans[i].hidden = true;
  transcript.editing = { from, to, input };
  input.focus();
  input.select();
}

function closeWordEditor(save) {
  const editing = transcript.editing;
  if (!editing) return;
  transcript.editing = null; // d'abord : le champ perd le focus en disparaissant, ce qui rappelle cette fonction
  const text = editing.input.value;
  editing.input.remove();
  for (let i = editing.from; i < editing.to; i++) {
    if (transcript.spans[i]) transcript.spans[i].hidden = false;
  }
  const words = transcript.words.slice(editing.from, editing.to);
  const before = words.map((w) => w.text).join(" ");
  const deferred = transcript.deferred;
  transcript.deferred = null;
  if (save && text.replace(/\s+/g, " ").trim() !== before) {
    showPendingEdit(editing.from, editing.to, text);
    sendTranscriptEdit(words.map((w) => w.id), text); // le texte est rechargé ensuite
  } else if (deferred) {
    setTranscript(deferred.data, deferred.keepScroll); // texte rechargé pendant la correction
  }
}

// La correction s'affiche tout de suite, en attendant la réponse du serveur.
function showPendingEdit(from, to, text) {
  const spans = transcript.spans.slice(from, to).filter(Boolean);
  if (!spans.length) return;
  spans[0].textContent = text.replace(/\s+/g, " ").trim();
  spans.forEach((span, i) => {
    span.classList.add("pending");
    if (i || !span.textContent) span.hidden = true;
  });
}

// Envoie une correction. Plusieurs corrections faites coup sur coup partent
// l'une après l'autre (aucune n'est perdue) ; le texte est rechargé après la
// dernière. Si l'utilisateur a quitté la transcription entre-temps, la
// correction est quand même enregistrée, sans toucher à l'écran.
function sendTranscriptEdit(ids, text) {
  const jobId = state.jobId;
  if (!jobId) return;
  const view = state.view;
  transcript.busy += 1;
  updateTranscriptButtons();
  transcript.queue = transcript.queue.then(async () => {
    try {
      const response = await api(`/api/jobs/${jobId}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "edit", ids, text }),
      });
      const data = await response.json();
      if (!stillShowing(view)) return;
      pushTranscriptHistory(data.changes);
      setDoubts(data); // la liste des mots à vérifier a pu changer (review.js)
      if (transcript.busy === 1) await loadTranscript(); // dernière correction en attente
      schedulePreview(); // l'aperçu de l'export suit
    } catch (error) {
      if (!stillShowing(view)) return;
      showError(tr("La correction n'a pas pu être enregistrée : {message}", { message: error.message }));
      await loadTranscript();
      loadDoubts();
    } finally {
      transcript.busy -= 1;
      updateTranscriptButtons();
    }
  });
}

// ---------------------------------------------------------------------------
// Annuler / rétablir : chaque correction retient de quoi remettre le texte
// comme avant (undo) ou comme après (redo), dans la transcription.
// ---------------------------------------------------------------------------

function pushTranscriptHistory(changes) {
  if (!changes || !changes.length) return;
  transcript.undo.push({ undo: [...changes].reverse().map((c) => c.undo), redo: changes.map((c) => c.redo) });
  if (transcript.undo.length > TRANSCRIPT_UNDO_LIMIT) transcript.undo.shift();
  transcript.redo = [];
  updateTranscriptButtons();
}

async function restoreTranscript(items) {
  await applyTranscriptOps(items); // studio.js : review.py « restore », puis la liste des mots à vérifier
  await loadTranscript();
  schedulePreview();
}

async function undoTranscript() {
  if (transcript.busy || !transcript.undo.length) return;
  const entry = transcript.undo.pop();
  transcript.redo.push(entry);
  updateTranscriptButtons();
  await restoreTranscript(entry.undo);
}

async function redoTranscript() {
  if (transcript.busy || !transcript.redo.length) return;
  const entry = transcript.redo.pop();
  transcript.undo.push(entry);
  updateTranscriptButtons();
  await restoreTranscript(entry.redo);
}

function updateTranscriptButtons() {
  // Pas d'annulation pendant qu'une correction est en route : elle n'est pas encore dans la liste.
  $("tr-undo").disabled = !transcript.undo.length || transcript.busy > 0;
  $("tr-redo").disabled = !transcript.redo.length || transcript.busy > 0;
}

// ---------------------------------------------------------------------------
// Mise en place
// ---------------------------------------------------------------------------

function setupTranscript() {
  resetTranscript();
  if (transcriptShown()) loadTranscript(false);
}

function resetTranscript() {
  transcript.deferred = null;
  closeWordEditor(false);
  transcript.words = [];
  transcript.paragraphs = [];
  transcript.spans = [];
  transcript.byId = new Map();
  transcript.current = -1;
  transcript.undo = [];
  transcript.redo = [];
  transcript.request += 1; // une réponse en route pour l'ancienne transcription sera ignorée
  clearTranscriptSelection();
  $("transcript").replaceChildren();
  $("tr-count").textContent = "";
  $("tr-empty").hidden = true;
  updateTranscriptButtons();
}

function onTranscriptKey(event) {
  if (!transcriptShown() || transcript.editing || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.target.closest("input, textarea, select, [contenteditable], dialog")) return;
  if (event.key === "Enter" && transcript.selection) {
    event.preventDefault();
    fixSelection();
  } else if (event.key === "Escape" && transcript.selection) {
    const selection = window.getSelection();
    if (selection) selection.removeAllRanges();
    clearTranscriptSelection();
  }
}

function initTranscript() {
  const box = $("transcript");
  box.addEventListener("click", onTranscriptClick);
  box.addEventListener("dblclick", onTranscriptDoubleClick);
  document.addEventListener("selectionchange", onTranscriptSelection);
  document.addEventListener("keydown", onTranscriptKey);
  $("tr-fix").addEventListener("mousedown", (event) => event.preventDefault()); // garde la sélection
  $("tr-fix").addEventListener("click", fixSelection);
  $("tr-undo").addEventListener("click", undoTranscript);
  $("tr-redo").addEventListener("click", redoTranscript);
}

initTranscript();
