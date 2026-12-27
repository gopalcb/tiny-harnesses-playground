import { figureSVG } from "./figure.js";
import { customPose, travel } from "./kinematics.js";
import { durations } from "./motions/durations.js";
import { profile } from "./profile.js";
import { danceDuration } from "./afterglow.js";
import { createDanceAudio } from "./dance-audio.js";

// The local movement picker uses the same defaults as the model tools. A
// requested count or one-shot sequence always takes precedence over defaults.
const activities = new Set([
  "walk", "run", "pushup", "squat", "lunge", "kick", "plank", "kneel", "situp",
  "march", "jog", "jump", "dance", "clap", "stretch", "sleep", "custom",
]);

// Both preview and playback use the same trusted frame renderer. All poses
// face right here. The route handles orientation, including stationary poses.
export function frameURL(name, t, plan, character = "figure", still = false) {
  if (character === "robot" && name !== "custom") {
    return "/canvas-agent/motions/" + (still ? "posters/" : "") + name + ".webp";
  }
  const svg = character === "robot" ? profile(customPose(plan, t)) : figureSVG(name, t, plan);
  return URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
}

// Advance at the support foot's ground speed independently of the gait cycle.
// A complete pass ends just beyond the stage edge and wraps to the opposite
// side. Start at the image's layout position, even on an asymmetric stage.
export function track(image, name, facing, still, viewport) {
  const sign = facing === "left" ? -1 : 1;
  const scale = sign + " 1";
  const box = image.getBoundingClientRect();
  const unit = Math.min(box.width / 620, box.height / 640);
  const stride = !still && travel[name] * unit;
  if (!stride) {
    if (sign === 1) return null;
    return image.animate([{scale}, {scale}], { duration: 1, fill: "both", composite: "add" });
  }
  // Exclude transparent padding around the silhouette from the wrap distance.
  const margin = (name === "run" ? 156 : 116) * unit;
  const center = (box.left + box.right) / 2;
  const left = viewport.left - margin - center;
  const right = viewport.right + margin - center;
  const [from, to] = sign === 1 ? [left, right] : [right, left];
  // A previous CSS animation (e.g. a floating character) must not cancel
  // locomotion or pull the walker backwards. Hold those properties during
  // the route. Canceling the route automatically reveals the scene CSS again.
  const held = {};
  const style = getComputedStyle(image);
  for (const animation of image.getAnimations()) {
    for (const frame of animation.effect?.getKeyframes() ?? []) {
      for (const key of ["transform", "left", "right", "offsetDistance"]) {
        if (key in frame) held[key] = style[key];
      }
    }
  }
  const origin = style.translate === "none" ? ["0px"] : style.translate.match(/calc\([^)]*\)|\S+/g);
  const steps = [from, to].map(x => ({
    ...held, scale,
    translate: ["calc(" + origin[0] + " + " + x + "px)", ...origin.slice(1)].join(" "),
  }));
  return image.animate(steps, {
    duration: (right - left) / stride * durations[name],
    iterationStart: Math.max(0, -from / (to - from)),
    iterations: Infinity,
  });
}

export function createPlayer(robot, preview, announce) {
  const music = createDanceAudio();
  let serial = 0;
  let timeout, frame, currentURL, route, moving;
  let session;
  function updateRoute(image, viewport) {
    route?.cancel();
    route = null;
    if (!moving) return;
    const { name, started } = moving;
    route = track(image, name, session.plan?.facing, session.still, viewport);
    if (route) route.currentTime = performance.now() - started;
  }
  preview.onRobotChange(updateRoute);

  function play(actions, reveal, plan, still) {
    music.stop();
    const names = plan?.frames?.length
      ? ["custom"]
      : actions.filter(name => Object.hasOwn(durations, name));
    const idle = !names.length || names.every(name => name === "idle");

    const reps = still ? 1 : Math.max(1, Math.min(20, Math.floor(plan?.reps || 1)));
    const loop = !idle && !still &&
      (plan?.loop ?? (reps === 1 && names.length === 1 && activities.has(names[0])));
    const timeline = [];
    let period = 0;
    for (const name of idle ? ["idle"] : names) {
      const duration = still ? 1400 : name === "dance" && plan?.dance
        ? danceDuration(plan.dance) : name === "custom"
        ? Math.max(800, Math.min(8000, plan.duration || 2000)) : durations[name];
      timeline.push({ name, start: period, end: period + duration, duration });
      period += duration;
    }
    robot.dataset.loop = String(loop);
    robot.dataset.facing = plan?.facing ?? "right";
    session = { timeline, period, loop, idle, reps, reveal, plan, still, start: performance.now() };
    moving = null;
    route?.cancel();
    render();
  }

  function render() {
    clearTimeout(timeout);
    cancelAnimationFrame(frame);
    const id = ++serial;
    const { timeline, period, loop, idle, reps, reveal, plan, still, start } = session;
    const character = robot.dataset.character;
    const frameTime = idle ? 100 : 1000 / 30;
    let last = -Infinity;
    let announced;
    let lastClip, lastCycle;
    async function draw() {
      if (id !== serial) return;
      const now = performance.now();
      const elapsed = now - start;
      const cycle = Math.floor(elapsed / period);
      if (!idle && !loop && cycle >= reps) return play([], false, null, still);
      if (now - last < frameTime - 1) {
        frame = requestAnimationFrame(draw);
        return;
      }
      last = now;
      const local = elapsed % period;
      const clip = timeline.find(item => local < item.end);
      const { name } = clip;
      const t = still ? (idle ? 0 : .45) : (local - clip.start) / clip.duration;
      let url;
      try {
        url = frameURL(name, t, plan, character, still);
        const blob = url.startsWith("blob:");
        // Fragment changes restart one-shot animated WebPs on each repetition.
        if (!blob) url += "#" + id + "-" + cycle + "-" + clip.start;
        const image = new Image();
        image.src = url;
        await image.decode();
        if (id !== serial) {
          if (blob) URL.revokeObjectURL(url);
          return;
        }
        if (plan?.dance && !still && (lastClip !== clip || lastCycle !== cycle)) {
          const repeat = loop && timeline.length === 1;
          if (!repeat || !lastClip) {
            const remix = character === "figure" && name === "dance" ? plan.dance : null;
            music.start(remix, start + cycle * period + clip.start, repeat);
          }
          lastClip = clip;
          lastCycle = cycle;
        }
        if (announced !== name) {
          announce(name);
          announced = name;
        }
        robot.src = url;
        preview.syncRobot();
        if (currentURL) URL.revokeObjectURL(currentURL);
        currentURL = blob ? url : null;
        if (moving?.name !== name) {
          moving = { name, started: start + cycle * period + clip.start };
          preview.gesture(reveal && !["idle", "talk"].includes(name));
          preview.updateRoute();
        }
        if (idle && blob && !still) {
          // Breathing moves only a few pixels. Sample at the same 10 fps as
          // the idle robot and let the browser sleep between samples.
          timeout = setTimeout(() => { frame = requestAnimationFrame(draw); }, frameTime - 8);
        } else if (blob && !still) frame = requestAnimationFrame(draw);
        else if (!idle) timeout = setTimeout(draw, Math.max(1, Math.ceil(clip.end - local + now - performance.now())));
      } catch {
        if (url?.startsWith("blob:")) URL.revokeObjectURL(url);
        if (id !== serial) return;
        moving = null;
        route?.cancel();
        session.loop = false;
        music.stop();
        robot.src = "/canvas-agent/motions/still.webp";
        preview.syncRobot();
        announce("unavailable");
      }
    }
    draw();
  }

  return {
    play,
    unlockAudio: music.unlock,
    isLooping: () => session?.loop ?? false,
    destroy() {
      music.destroy();
      serial++;
      clearTimeout(timeout);
      cancelAnimationFrame(frame);
      route?.cancel();
      if (currentURL) URL.revokeObjectURL(currentURL);
    },
    setCharacter(character) {
      music.stop();
      robot.dataset.character = character;
      if (session) render();
    },
  };
}
