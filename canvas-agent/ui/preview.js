import { sendFeedback } from "./browser-feedback.js";

// The frame cannot run scripts. Only the host updates the trusted robot image.
export function setupPreview(robot) {
  const scene = robot.closest(".scene");
  const stage = robot.closest("#stage");
  const frame = document.getElementById("preview");
  const source = document.getElementById("source");
  const toggle = document.getElementById("view-source");
  const clear = document.getElementById("reset-canvas");
  let current = null;
  let paused = false;
  let stopped = false;
  let previousBox = null;

  let route;
  function updateRoute() {
    const image = !frame.hidden && frame.contentDocument?.querySelector("img#robot");
    const viewport = image ? {left: 0, right: frame.clientWidth} : scene.getBoundingClientRect();
    route?.(image || robot, viewport);
  }
  function syncRobot() {
    const image = frame.contentDocument?.querySelector("img#robot");
    if (image && robot.src) {
      image.alt = robot.alt;
      image.src = robot.src;
    }
  }
  function setPaused(value) {
    paused = value;
    const doc = frame.contentDocument;
    if (!current || !doc?.head) return;
    // Use a host stylesheet so animations created after a resize also stay paused.
    doc.querySelector("style[data-paused]")?.remove();
    if (paused || stopped) {
      const style = doc.createElement("style");
      style.dataset.paused = "";
      style.textContent = "*,*::before,*::after{animation-play-state:paused!important;transition:none!important}";
      doc.head.append(style);
    }
  }
  frame.addEventListener("load", () => {
    setPaused(paused);
    stage.classList.toggle("animated", !!current && !stopped &&
      !!frame.contentDocument?.getAnimations().length);
    syncRobot();
    updateRoute();
  });
  const resize = new ResizeObserver(updateRoute);
  resize.observe(scene);

  function state() {
    const doc = current && frame.contentDocument;
    const image = doc ? doc.querySelector("img#robot") : robot;
    const box = image?.getBoundingClientRect();
    if (box?.width && box.height) {
      const origin = doc ? { x: 0, y: 0 } : scene.getBoundingClientRect();
      previousBox = {
        x: Math.round(box.x - origin.x), y: Math.round(box.y - origin.y),
        width: Math.round(box.width), height: Math.round(box.height),
      };
    }
    const defaults = getComputedStyle(stage);
    const style = doc?.body ? getComputedStyle(doc.body) : defaults;
    return {
      character: robot.dataset.character ?? "figure",
      action: robot.dataset.action ?? "idle",
      loop: robot.dataset.loop === "true",
      facing: robot.dataset.facing ?? "right",
      robot: image ? previousBox : null,
      color: style.color,
      background: style.backgroundColor === "rgba(0, 0, 0, 0)" ? defaults.backgroundColor : style.backgroundColor,
    };
  }

  function view(code) {
    toggle.textContent = code ? "Preview" : "Code";
    toggle.setAttribute("aria-pressed", String(code));
    source.hidden = !code;
    frame.hidden = !current || code;
    robot.hidden = !!current;
    updateRoute();
  }

  function show(result) {
    current = result?.source ?? null;
    stopped = false;
    stage.classList.remove("animated");
    previousBox = null;
    toggle.hidden = clear.hidden = !current;
    if (current) {
      source.textContent = result.document;
      frame.srcdoc = result.document;
    } else {
      source.textContent = "";
      frame.removeAttribute("srcdoc");
    }
    view(false);
  }

  clear.onclick = () => show(null);
  toggle.onclick = () => {
    if (source.hidden) state();
    view(source.hidden);
  };
  return {
    show,
    destroy() { resize.disconnect(); route = null; },
    syncRobot,
    onRobotChange(callback) { route = callback; },
    updateRoute,
    setPaused,
    inspect(probe, signal) { return sendFeedback(scene, probe, paused, signal); },
    gesture(active) {
      if (!current || !source.hidden) return;
      // A standalone chart yields to explicit movement requests until the clip ends.
      frame.hidden = active && !current.robot;
      robot.hidden = !frame.hidden;
    },
    stop() {
      stopped = true;
      stage.classList.remove("animated");
      setPaused(paused);
    },
    setBusy(busy) {
      clear.disabled = busy;
      stage.classList.toggle("checking", busy);
      document.getElementById("character").disabled = busy;
    },
    context() {
      const size = value => Math.max(1, Math.min(4096, value));
      return {
        canvas: current,
        state: state(),
        reduced_motion: paused,
        browser_feedback: true,
        viewport: { width: size(scene.clientWidth), height: size(scene.clientHeight) },
      };
    },
  };
}
