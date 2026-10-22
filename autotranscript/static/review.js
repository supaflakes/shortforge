"use strict";

// ---------------------------------------------------------------------------
// Relecture : mots à vérifier et lexique.
//
// Le serveur repère les mots douteux (review.py) : mots dont Whisper n'est pas
// sûr, noms propres, mots répétés, passages qui ressemblent à un mot du
// lexique. La carte « À vérifier » les montre un par un ; l'utilisateur dit
// s'ils sont justes ou les corrige. Une correction change la transcription
// (texte exporté, sous-titres recréés) et les sous-titres affichés, même
// corrigés à la main.
// ---------------------------------------------------------------------------

const review = {
  doubts: [], // [{ ids, text, start, end, reason, suggestion, count, before, after }]
  current: -1, // mot affiché dans la carte
  byWord: new Map(), // numéro d'un mot (Word.id) → indice dans doubts
  lexicon: [],
  handled: 0, // mots vérifiés pendant cette transcription
  busy: false,
  listening: null, // passage en cours d'écoute : { start, end } en secondes
};

const REASONS = {
  lexique: (d) => tr("Ressemble à « {word} », un mot de votre lexique.", { word: bareText(d.suggestion) }),
  repetition: () => tr("Mot répété : est-ce voulu ?"),
  nom: () => tr("Nom propre : Whisper n'est pas sûr de l'avoir bien entendu."),
  incertain: () => tr("Whisper n'est pas sûr d'avoir bien entendu."),
};

// Texte sans la ponctuation autour (« « Hotuarii, » → « Hotuarii »).
function bareText(text) {
  return text.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
}

function sameText(a, b) {
  return a.replace(/\s+/g, " ").trim() === b.replace(/\s+/g, " ").trim();
}

function inLexicon(text) {
  const word = bareText(text).toLocaleLowerCase("fr");
  return review.lexicon.some((w) => w.toLocaleLowerCase("fr") === word);
}

// Indice du mot à vérifier qui contient ce mot (-1 = aucun).
function doubtOfWord(id) {
  const index = id === undefined ? undefined : review.byWord.get(id);
  return index === undefined ? -1 : index;
}

// ---------------------------------------------------------------------------
// Liste des mots à vérifier
// ---------------------------------------------------------------------------

async function loadDoubts() {
  const jobId = state.jobId;
  if (!jobId) return;
  const view = state.view;
  try {
    const data = await (await api(`/api/jobs/${jobId}/review`)).json();
    if (stillShowing(view)) setDoubts(data);
  } catch (error) {
    console.error(error);
  }
}

// Nouvelle liste : on reste au même endroit du texte (le mot qui vient d'être
// vérifié n'y est plus, on passe donc au suivant).
function setDoubts(data) {
  const shown = review.doubts[review.current];
  review.doubts = data.doubts;
  review.lexicon = data.lexicon;
  updateLexiconCount();
  review.byWord = new Map();
  review.doubts.forEach((doubt, i) => doubt.ids.forEach((id) => review.byWord.set(id, i)));
  let next = shown ? review.doubts.findIndex((d) => d.start >= shown.start - 1e-6) : 0;
  if (next < 0) next = 0; // fin du texte : on reprend au début
  review.current = review.doubts.length ? next : -1;
  renderReview();
  refreshCueMarks();
  refreshTranscriptMarks(); // texte cliquable (fichiers audio : transcript.js)
  renderDoubtMarks();
}

function renderReview() {
  const card = $("review-card");
  card.hidden = !state.result;
  const doubt = review.doubts[review.current];
  const n = review.doubts.length;
  card.classList.toggle("done", !doubt);
  $("review-body").hidden = !doubt;
  $("review-position").hidden = !doubt;
  $("review-prev").hidden = n < 2;
  $("review-next").hidden = n < 2;
  $("review-done").hidden = Boolean(doubt);
  if (!doubt) {
    $("review-done-text").textContent = review.handled
      ? tr("Tous les mots à vérifier ont été vus.")
      : tr("Aucun mot à vérifier : le texte semble sûr.");
    return;
  }
  $("review-position").textContent = `${review.current + 1} / ${n}`;
  $("review-context").replaceChildren(
    doubt.before ? `… ${doubt.before} ` : "",
    el("mark", {}, doubt.text),
    doubt.after ? ` ${doubt.after} …` : "",
  );
  $("review-reason").textContent = REASONS[doubt.reason](doubt);
  $("review-input").value = doubt.suggestion;
  // « Partout » : coché d'office pour un nom (il revient souvent, toujours mal
  // écrit), pas pour un mot courant (« et » ne doit pas devenir « est » partout).
  $("review-everywhere-wrap").hidden = doubt.count < 2;
  $("review-everywhere-label").textContent = tr("Partout ({n} fois)", { n: doubt.count }); // affiché à partir de 2 fois
  $("review-everywhere").checked = doubt.reason === "lexique" || doubt.reason === "nom";
  $("review-remember").checked = doubt.reason === "nom";
  $("review-listen").hidden = !studio.player || studio.broken;
  updateReviewButtons();

}

// Le bouton mis en avant (et la touche Entrée) : « Corriger » si le texte a
// été modifié, sinon « C'est juste ».
function updateReviewButtons() {
  const doubt = review.doubts[review.current];
  if (!doubt) return;
  const value = $("review-input").value;
  const changed = !sameText(value, doubt.text);
  const fix = $("review-fix");
  fix.disabled = !changed || review.busy;
  fix.textContent = value.trim() ? tr("Corriger") : tr("Supprimer");
  fix.classList.toggle("primary", changed);
  fix.classList.toggle("raised", !changed);
  $("review-ok").classList.toggle("primary", !changed);
  $("review-ok").classList.toggle("raised", changed);
  $("review-ok").disabled = review.busy;
  const word = changed ? value : doubt.text;
  $("review-remember-wrap").hidden = doubt.reason === "repetition" || !bareText(word) || inLexicon(word);
}

function showDoubt(index, seek = true) {
  const n = review.doubts.length;
  if (!n) return;
  review.current = ((index % n) + n) % n;
  renderReview();
  refreshCueMarks();
  refreshTranscriptMarks();
  if (seek && studio.player) {
    const doubt = review.doubts[review.current];
    const found = findDoubtInCues(doubt);

    review.listening = null;
    videoEl().pause();
    seekTo((found ? found.word.start : doubt.start) + 0.01);
    if (found) scrollCueIntoView(found.index);
    else if (!studio.video) scrollTranscriptToWordId(doubt.ids[0]); // texte cliquable (transcript.js)
  }
}

// Sous-titre (et mot) où se trouve le début d'un mot à vérifier.
function findDoubtInCues(doubt) {
  for (let index = 0; index < studio.cues.length; index++) {
    const word = studio.cues[index].words.find((w) => w.id === doubt.ids[0]);
    if (word) return { index, word };
  }
  return null;
}

function scrollCueIntoView(index) {
  const list = $("cue-list");
  const item = list.children[index];
  if (!item) return;
  const top = item.offsetTop;
  if (top < list.scrollTop || top + item.offsetHeight > list.scrollTop + list.clientHeight) {
    list.scrollTop = top - list.clientHeight / 3;
  }
}

// Soulignement des mots à vérifier dans la liste des sous-titres.
function refreshCueMarks() {
  const list = $("cue-list");
  studio.cues.forEach((cue, i) => {
    const item = list.children[i];
    if (!item) return;
    const marked = cue.words.some((w) => doubtOfWord(w.id) >= 0);
    item.classList.toggle("marked", marked);
    if (marked || item.classList.contains("karaoke")) {
      const active = i === studio.listIndex ? (studio.listWord ?? -1) : -1;
      item.querySelector(".cue-karaoke").replaceChildren(...cueWordSpans(cue, active));
    }
  });
}

// Petits points orange sur la frise, sous la vidéo.
function renderDoubtMarks() {
  const duration = studio.player ? studio.player.duration : 0;

  $("timeline-doubts").replaceChildren(...(duration ? review.doubts.map((doubt) => {
    const mark = el("span");
    mark.style.left = `${Math.min(100, (doubt.start / duration) * 100)}%`;
    return mark;
  }) : []));
}

// ---------------------------------------------------------------------------
// Juste ou corrigé
// ---------------------------------------------------------------------------

async function sendReview(action) {
  const doubt = review.doubts[review.current];
  if (!doubt || review.busy) return;
  const text = $("review-input").value;
  const remember = !$("review-remember-wrap").hidden && $("review-remember").checked;
  const body = {
    action,
    ids: doubt.ids,
    text,
    everywhere: !$("review-everywhere-wrap").hidden && $("review-everywhere").checked,
    remember: remember ? (action === "fix" ? text : doubt.text) : "",
    remove_punctuation: $("vc-punct").checked, // les nouveaux mots, tels qu'affichés dans les sous-titres
  };
  setReviewBusy(true);
  const view = state.view;
  try {
    const response = await api(`/api/jobs/${state.jobId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!stillShowing(view)) return; // l'utilisateur a quitté cette transcription
    if (data.changes.length) await applyChanges(data.changes);
    review.handled += 1;
    setDoubts(data);
    showDoubt(review.current); // la vidéo se place sur le mot suivant
  } catch (error) {
    if (!stillShowing(view)) return;
    showError(error.message);
    loadDoubts();
  } finally {
    setReviewBusy(false);
  }
}

function setReviewBusy(busy) {
  review.busy = busy;
  for (const id of ["review-prev", "review-next", "review-ok", "review-fix"]) $(id).disabled = busy;
  if (!busy) updateReviewButtons();
}

// Le texte a changé : sous-titres recréés (ou corrigés sur place s'ils ont
// été modifiés à la main), aperçu de l'export mis à jour.
async function applyChanges(changes) {
  if (!studio.video) { // fichier audio : le texte cliquable est rechargé (transcript.js)
    pushTranscriptHistory(changes); // Ctrl+Z annule aussi une correction faite depuis la carte
    loadTranscript();
    schedulePreview();
    return;
  }
  if (!studio.edited) {
    await makeCues();
    return;
  }
  const entry = pushUndo(); // les sous-titres corrigés à la main changent : on pourra revenir en arrière
  attachTranscriptOps(entry, changes); // et le texte aussi : Ctrl+Z annule la correction partout
  for (const change of changes) {

    const old = new Set(change.ids);
    let placed = false;
    for (const cue of studio.cues) {
      if (!cue.words.some((w) => old.has(w.id))) continue;
      const words = [];
      for (const word of cue.words) {
        if (!old.has(word.id)) {
          words.push(word);
        } else if (!placed) { // les nouveaux mots prennent la place du premier
          placed = true;
          for (const w of change.words.filter((n) => n.text)) {
            const start = Math.min(Math.max(w.start, cue.start), cue.end);
            words.push({ id: w.id, start, end: Math.min(Math.max(w.end, start), cue.end), text: w.text });
          }
        }
      }
      cue.words = words;
      cue.text = words.map((w) => w.text).join(" ");
    }
  }
  studio.cues = studio.cues.filter((cue) => cue.words.length);
  const scroll = $("cue-list").scrollTop;
  renderCueList();
  $("cue-list").scrollTop = scroll;
  markEdited();
}

// Un sous-titre a été corrigé ou supprimé à la main : ses mots à vérifier ont
// été vus, ils ne sont plus signalés.
function reviewCueEdited(ids) {
  const seen = review.doubts.filter((d) => d.ids.some((id) => ids.includes(id))).flatMap((d) => d.ids);
  if (!seen.length || !state.jobId) return;
  for (const id of seen) review.byWord.delete(id);
  refreshCueMarks();
  const view = state.view;
  api(`/api/jobs/${state.jobId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action: "check", ids: seen }),
  })
    .then((response) => response.json())
    .then((data) => {
      if (!stillShowing(view)) return;
      review.handled += 1;
      setDoubts(data);
    })
    .catch(() => {
      if (stillShowing(view)) loadDoubts();
    });
}

// Réécoute le passage, avec une seconde avant pour comprendre la phrase.
function listen() {
  const doubt = review.doubts[review.current];
  if (!doubt || !studio.player || studio.broken) return;

  const start = Math.max(0, doubt.start - 1);
  seekTo(start);
  review.listening = { start, end: doubt.end + 0.5 };
  videoEl().play().catch(() => {});
}

function stopListening() {
  const passage = review.listening;
  if (!passage) return;
  const t = currentTime();
  if (t < passage.start - 0.3 || t > passage.end + 1) review.listening = null; // déplacé ailleurs
  else if (t >= passage.end) {
    review.listening = null;
    videoEl().pause();
  }
}

// ---------------------------------------------------------------------------
// Lexique
// ---------------------------------------------------------------------------

async function loadLexicon() {
  try {
    review.lexicon = (await (await api("/api/lexicon")).json()).words;
  } catch (error) {
    console.error(error);
    return;
  }
  updateLexiconCount();
}

function updateLexiconCount() {
  const n = review.lexicon.length;
  $("lexicon-count").textContent = n ? trn(n, "{n} mot", "{n} mots") : tr("vide");
}

function openLexicon() {
  $("lexicon-text").value = review.lexicon.join("\n");
  $("lexicon-error").hidden = true;
  $("lexicon-dialog").showModal();
  $("lexicon-text").focus();
}

async function saveLexicon() {
  const button = $("lexicon-save");
  button.disabled = true;
  try {
    const response = await api("/api/lexicon", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ words: $("lexicon-text").value.split("\n") }),
    });
    review.lexicon = (await response.json()).words;
    updateLexiconCount();
    $("lexicon-dialog").close();
    if (state.result) loadDoubts(); // de nouveaux passages ressemblent peut-être au lexique
  } catch (error) {
    $("lexicon-error").textContent = error.message;
    $("lexicon-error").hidden = false;
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Mise en place
// ---------------------------------------------------------------------------

function resetReview() {
  review.doubts = [];
  review.current = -1;
  review.byWord = new Map();
  review.handled = 0;
  review.listening = null;
  $("review-card").hidden = true;
  $("timeline-doubts").replaceChildren();
}

function setupReview() {
  resetReview();
  loadDoubts();
}

function initReview() {
  $("lexicon-btn").addEventListener("click", openLexicon);
  $("review-lexicon").addEventListener("click", openLexicon);
  $("lexicon-close").addEventListener("click", () => $("lexicon-dialog").close());
  $("lexicon-cancel").addEventListener("click", () => $("lexicon-dialog").close());
  $("lexicon-save").addEventListener("click", saveLexicon);

  $("review-prev").addEventListener("click", () => showDoubt(review.current - 1));
  $("review-next").addEventListener("click", () => showDoubt(review.current + 1));
  $("review-fix").addEventListener("click", () => sendReview("fix"));
  $("review-ok").addEventListener("click", () => sendReview("check"));
  $("review-listen").addEventListener("click", listen);
  const input = $("review-input");
  input.addEventListener("input", updateReviewButtons);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const doubt = review.doubts[review.current];
    if (doubt) sendReview(sameText(input.value, doubt.text) ? "check" : "fix");
  });
  videoEl().addEventListener("timeupdate", stopListening);
  videoEl().addEventListener("error", () => {
    if (studio.player) $("review-listen").hidden = true; // fichier illisible dans la page
  });

  loadLexicon();
}

initReview();
