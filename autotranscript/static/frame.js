"use strict";

// ---------------------------------------------------------------------------
// Fenêtre sans bordure (application de bureau sous Windows) : la page
// dessine les boutons réduire / agrandir / fermer, déplace la fenêtre quand on
// tire un bandeau du haut et la redimensionne par ses bords. Les ordres sont
// exécutés par desktop.py (fonctions window_…). Dans un navigateur, rien de
// tout cela n'apparaît.
// ---------------------------------------------------------------------------

const frame = {
  api: null,
  ready: false,
  maximized: false,
  minWidth: 900,
  minHeight: 640,
  busy: false,
  pending: null,
};

// Éléments sur lesquels un clic ne déplace pas la fenêtre.
const NO_DRAG = "button, a, input, select, textarea, label, summary, [role='tab']";

// Déplacer ou redimensionner envoie beaucoup d'ordres : on n'en garde qu'un
// en attente (le plus récent), pour que la fenêtre suive la souris sans retard.
function sendLatest(name, args) {
  frame.pending = [name, args];
  if (frame.busy) return;
  const next = () => {
    if (!frame.pending) {
      frame.busy = false;
      return;
    }
    const [method, values] = frame.pending;
    frame.pending = null;
    frame.busy = true;
    Promise.resolve(frame.api[method](...values)).catch(() => {}).finally(next);
  };
  next();
}

function setMaximized(maximized) {
  frame.maximized = Boolean(maximized);
  document.documentElement.classList.toggle("maximized", frame.maximized);
  const button = document.querySelector('[data-win="maximize"]');
  const label = frame.maximized ? tr("Restaurer") : tr("Agrandir");
  button.setAttribute("aria-label", label);
  button.title = label;
  $("win-max-icon").innerHTML = frame.maximized
    ? '<path d="M4 4V2.5A.5.5 0 0 1 4.5 2h5a.5.5 0 0 1 .5.5v5a.5.5 0 0 1-.5.5H8"/><rect x="2" y="4" width="6" height="6" rx="1"/>'
    : '<rect x="2" y="2" width="8" height="8" rx="1"/>';
}

// Renvoie l'état après le changement : { maximized, width } (largeur en pixels).
async function toggleMaximize() {
  const result = await frame.api.window_toggle_maximize();
  setMaximized(result && result.maximized);
  return result || {};
}

function isDragZone(target) {
  return Boolean(target.closest(".drag")) && !target.closest(NO_DRAG);
}

function startDrag(event) {
  if (event.button !== 0 || !isDragZone(event.target)) return;
  event.preventDefault(); // pas de sélection de texte pendant le déplacement
  const zone = event.target;
  zone.setPointerCapture(event.pointerId);
  const startX = event.screenX;
  const startY = event.screenY;
  let offsetX = event.clientX;
  const offsetY = event.clientY;
  let lastX = startX;
  let lastY = startY;
  let moved = false;
  let restoring = false;

  const onMove = (e) => {
    lastX = e.screenX;
    lastY = e.screenY;
    if (restoring) return;
    if (!moved) {
      if (Math.abs(lastX - startX) + Math.abs(lastY - startY) < 4) return;
      moved = true;
      if (frame.maximized) {
        // Fenêtre agrandie : elle reprend sa taille, sous la souris.
        restoring = true;
        const ratio = offsetX / window.innerWidth;
        toggleMaximize().then((result) => {
          offsetX = Math.round(ratio * (result.width || window.innerWidth));
          restoring = false;
          sendLatest("window_move", [lastX - offsetX, lastY - offsetY]);
        });
        return;
      }
    }
    sendLatest("window_move", [lastX - offsetX, lastY - offsetY]);
  };
  const onUp = (e) => {
    zone.removeEventListener("pointermove", onMove);
    zone.removeEventListener("pointerup", onUp);
    zone.removeEventListener("pointercancel", onUp);
    // Lâchée tout en haut de l'écran : la fenêtre s'agrandit, comme sous Windows.
    if (moved && !frame.maximized && e.type === "pointerup" && e.screenY <= (window.screen.availTop || 0) + 1) {
      setTimeout(toggleMaximize, 100);
    }
  };
  zone.addEventListener("pointermove", onMove);
  zone.addEventListener("pointerup", onUp);
  zone.addEventListener("pointercancel", onUp);
}

function startResize(event) {
  if (event.button !== 0) return;
  const handle = event.target;
  const edge = handle.dataset.edge;
  event.preventDefault();
  handle.setPointerCapture(event.pointerId);
  const startX = event.screenX;
  const startY = event.screenY;
  const startWidth = window.innerWidth;
  const startHeight = window.innerHeight;

  const onMove = (e) => {
    const dx = e.screenX - startX;
    const dy = e.screenY - startY;
    let width = startWidth;
    let height = startHeight;
    if (edge.includes("e")) width += dx;
    if (edge.includes("w")) width -= dx;
    if (edge.includes("s")) height += dy;
    if (edge.includes("n")) height -= dy;
    width = Math.max(frame.minWidth, Math.round(width));
    height = Math.max(frame.minHeight, Math.round(height));
    sendLatest("window_resize", [width, height, edge]);
  };
  const onUp = () => {
    handle.removeEventListener("pointermove", onMove);
    handle.removeEventListener("pointerup", onUp);
    handle.removeEventListener("pointercancel", onUp);
  };
  handle.addEventListener("pointermove", onMove);
  handle.addEventListener("pointerup", onUp);
  handle.addEventListener("pointercancel", onUp);
}

async function initFrame() {
  const desktop = window.pywebview && window.pywebview.api;
  if (frame.ready || !desktop || !desktop.window_info) return;
  frame.ready = true;
  frame.api = desktop;
  let info;
  try {
    info = await desktop.window_info();
  } catch {
    return;
  }
  if (!info || !info.frameless) return;
  frame.minWidth = info.min_width || frame.minWidth;
  frame.minHeight = info.min_height || frame.minHeight;

  document.documentElement.classList.add("frameless");
  $("win-controls").hidden = false;
  $("resize-edges").hidden = false;
  setMaximized(info.maximized);

  for (const button of document.querySelectorAll("[data-win]")) {
    button.addEventListener("click", () => {
      const action = button.dataset.win;
      if (action === "minimize") desktop.window_minimize();
      else if (action === "maximize") toggleMaximize();
      else if (action === "close") desktop.window_close();
    });
  }
  document.addEventListener("pointerdown", startDrag);
  document.addEventListener("dblclick", (event) => {
    if (isDragZone(event.target)) toggleMaximize();
  });
  for (const handle of document.querySelectorAll("[data-edge]")) {
    handle.addEventListener("pointerdown", startResize);
  }
}

window.addEventListener("pywebviewready", initFrame);
initFrame();
