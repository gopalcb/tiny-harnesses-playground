export function measurePreview(doc, options = {}) {
  // This function also runs in Playwright. Use the candidate's realm, never the
  // parent viewport. Only seek animations in a disposable candidate document.
  const win = doc.defaultView;
  const width = win.innerWidth, height = win.innerHeight;
  const reducedMotion = !!options.reducedMotion || win.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const elements = [...doc.body.querySelectorAll("*")];
  const robot = doc.querySelector("img#robot");
  const style = el => win.getComputedStyle(el);
  const errors = new Set();
  const warnings = new Set();
  const painted = el => {
    const css = style(el);
    return css.backgroundColor !== "rgba(0, 0, 0, 0)" || css.backgroundImage !== "none";
  };
  const intersects = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 3 &&
    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3;
  const label = el => (el.id ? "#" + el.id : el.localName + (el.classList.length ? "." + el.classList[0] : "")).slice(0, 40);

  function checkText(visible, obstacle) {
    const lines = [];
    const range = doc.createRange();
    const nodes = doc.createTreeWalker(doc.body, win.NodeFilter.SHOW_TEXT);
    while (nodes.nextNode() && lines.length < 500 && errors.size < 4) {
      const node = nodes.currentNode;
      const text = node.data.trim().slice(0, 40);
      if (!text || (node.parentElement !== doc.body && !visible.includes(node.parentElement))) continue;
      range.selectNodeContents(node);
      for (const box of range.getClientRects()) {
        if (box.bottom <= 0 || box.top >= height || box.width < 4) continue;
        const other = lines.find(line => line.node !== node && intersects(box, line.box));
        if (other) errors.add("Separate overlapping text: " + other.text + " and " + text);
        if (obstacle && intersects(box, obstacle)) errors.add("Move #robot away from " + text);
        lines.push({ node, text, box });
        if (lines.length >= 500 || errors.size >= 4) break;
      }
    }
  }

  let samples = 0, visibleCount = 0, contentHeight = 0, overflow = 0, sawRobot = false;
  function inspect() {
    samples++;
    const shown = elements.filter(el => {
      const box = el.getBoundingClientRect();
      return box.width && box.height &&
        el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
    });
    const visible = shown.filter(el => {
      const box = el.getBoundingClientRect();
      return box.right > 0 && box.left < width && box.bottom > 0 && box.top < height;
    });
    visibleCount = Math.max(visibleCount, visible.length);
    contentHeight = Math.max(contentHeight, doc.documentElement.scrollHeight);
    overflow = Math.max(overflow, doc.documentElement.scrollWidth - width);
    let obstacle;
    if (robot && shown.includes(robot)) {
      const box = robot.getBoundingClientRect();
      sawRobot = true;
      if (box.width < 12 || box.height < 12 || box.top < -1 || box.left < -1 ||
          box.right > width + 1 || box.bottom > height + 1) {
        errors.add("Keep #robot fully inside the viewport throughout the motion.");
      }
      // The WebP has a transparent margin around the robot's torso.
      const radius = Math.min(box.width, box.height);
      const x = box.left + box.width / 2, y = box.top + box.height / 2;
      obstacle = { left: x - radius * .09, right: x + radius * .09,
        top: y - radius * .26, bottom: y + radius * .26 };
      if (visible.some(el => {
        if (el === robot || el.childElementCount || el.textContent.trim() ||
            !el.parentElement.innerText.trim()) return false;
        const bounds = el.getBoundingClientRect();
        return bounds.height < height / 2 && bounds.width < width * .95 &&
          painted(el) && intersects(bounds, obstacle);
      })) errors.add("The robot overlaps a graphic. Omit the robot for a standalone design or move it.");
    }
    checkText(visible, obstacle);
    const clipped = shown.find(el => !el.childElementCount && el.textContent.trim() &&
      ((el.clientWidth && el.scrollWidth > el.clientWidth + 2 && style(el).overflowX === "hidden") ||
       (el.clientHeight && el.scrollHeight > el.clientHeight + 2 && style(el).overflowY === "hidden")));
    if (clipped) errors.add("Text clipped in " + label(clipped));
  }

  // Computed animation names can be present even when the rule was misspelled
  // and the browser never created an Animation object.
  if (!reducedMotion) {
    const names = new Set();
    function collect(rules) {
      for (const rule of rules) {
        if (rule.type === win.CSSRule.KEYFRAMES_RULE) names.add(rule.name);
        else if (rule.cssRules) collect(rule.cssRules);
      }
    }
    for (const sheet of doc.styleSheets) collect(sheet.cssRules);
    for (const el of [doc.body, ...elements]) {
      const css = style(el);
      if (css.animationName === "none" || css.display === "none") continue;
      for (const raw of css.animationName.split(", ")) {
        const name = raw.replace(/^["']|["']$/g, "");
        if (name !== "none" && !names.has(name)) errors.add("Missing @keyframes for " + name.slice(0, 40));
      }
    }
  }
  const active = doc.getAnimations().filter(a => a.effect?.target && a.animationName);
  if (reducedMotion) active.forEach(a => a.cancel());
  inspect();
  const initialRobot = robot?.getBoundingClientRect().toJSON();
  const animations = [];
  if (!reducedMotion && active.length) {
    // Seek within an iteration rather than waiting on timers or background rAF.
    // Include keyframe offsets to catch even brief excursions outside the stage.
    const steps = new Set([0, .25, .5, .75, .9999]);
    const tracks = active.slice(0, 80).map(animation => {
      const target = animation.effect.target;
      const timing = animation.effect.getComputedTiming();
      const pseudo = animation.effect.pseudoElement || "";
      if (animation.playState === "paused") warnings.add("Paused animation on " + label(target));
      animation.pause();
      const frames = animation.effect.getKeyframes();
      for (const frame of frames) {
        if (steps.size < 10 && frame.computedOffset < 1) steps.add(frame.computedOffset);
      }
      const properties = [...new Set(frames.flatMap(frame => Object.keys(frame)))]
        .filter(key => !["offset", "computedOffset", "easing", "composite"].includes(key));
      const record = { name: animation.animationName.slice(0, 40), target: label(target) + pseudo,
        duration: timing.duration, iterations: Number.isFinite(timing.iterations) ? timing.iterations : null,
        changed: false };
      if (animations.length < 6) animations.push(record);
      if (!timing.duration || !timing.iterations) warnings.add("Inactive animation: " + record.name);
      return { animation, timing, record, properties, target, pseudo };
    });
    if (active.length > tracks.length) warnings.add("Only the first 80 animations were sampled.");
    for (const fraction of steps) {
      for (const { animation, timing } of tracks) {
        animation.currentTime = timing.delay + timing.duration * fraction;
      }
      inspect();
      for (const track of tracks.slice(0, 6)) {
        const css = win.getComputedStyle(track.target, track.pseudo || null);
        const state = track.properties.map(key => css[key] ?? css.getPropertyValue(key)).join("|");
        if (track.first === undefined) track.first = state;
        if (track.first !== state) track.record.changed = true;
      }
    }
    for (const { name, changed } of animations) {
      if (!changed) warnings.add("No measured change during " + name);
    }
  }
  if (robot && (!robot.naturalWidth || !sawRobot)) errors.add("Keep #robot loaded and visible.");
  if (overflow > 2) errors.add("Reduce horizontal overflow by " + overflow + "px.");
  if (!visibleCount && !doc.body.innerText.trim() && !painted(doc.body)) errors.add("The preview is empty.");
  return {
    width, height, contentHeight, visible: visibleCount, robot: initialRobot,
    text: doc.body.innerText.slice(0, 240), reducedMotion, animations, samples,
    errors: [...errors].slice(0, 4), warnings: [...warnings].slice(0, 3),
  };
}
