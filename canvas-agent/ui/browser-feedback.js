import { api } from "./api.js";
import { measurePreview } from "./measure.js";
import { durations } from "./motions/durations.js";
import { profiles, pose } from "./front-pose.js";
import { inspectMotion } from "./kinematics.js";
import { frameURL, track } from "./motion-player.js";
import { danceDuration, sections } from "./afterglow.js";
import { soundtrack } from "./dance-audio.js";

// This frame occupies the real stage, but cannot run scripts or replace the
// accepted document. Seeking animations here never advances the final scene.
async function inspect(scene, probe, reducedMotion, signal) {
  const candidate = document.createElement("iframe");
  const start = performance.now();
  candidate.className = "probe";
  candidate.sandbox = "allow-same-origin";
  candidate.referrerPolicy = "no-referrer";
  candidate.inert = true;
  candidate.setAttribute("aria-hidden", "true");
  const deadline = AbortSignal.any([signal, AbortSignal.timeout(8000)]);
  const cancelled = new Promise((_, reject) => {
    deadline.addEventListener("abort", () => reject(deadline.reason), { once: true });
  });
  const wait = ms => Promise.race([new Promise(resolve => setTimeout(resolve, ms)), cancelled]);
  const urls = [];
  try {
    const loaded = new Promise(resolve => candidate.onload = resolve);
    candidate.srcdoc = probe.document;
    scene.append(candidate);
    await Promise.race([loaded, cancelled]);
    const doc = candidate.contentDocument;
    const image = doc.querySelector("img#robot");
    const character = scene.querySelector("#robot").dataset.character ?? "figure";
    const plan = probe.motion;
    const custom = plan?.frames?.length && inspectMotion(plan);
    const actions = probe.actions ?? [];
    const sequence = custom ? ["custom"] : actions.length ? actions : ["idle"];
    const logs = [], errors = [], decoded = [];
    if (reducedMotion) {
      const style = doc.createElement("style");
      style.textContent = "*,*::before,*::after{animation:none!important;transition:none!important}";
      doc.head.append(style);
    }
    if (!image) {
      if (actions.length || custom) errors.push("The character slot is missing.");
      candidate.classList.add("ready");
      await wait(450);
    } else {
      for (const name of sequence) {
        if (name !== "custom" && !Object.hasOwn(durations, name)) {
          errors.push("Unknown motion.");
          continue;
        }
        const still = reducedMotion || (!actions.length && !custom);
        const dance = name === "dance" && plan?.dance;
        const period = dance ? danceDuration(dance) : durations[name] ?? plan.duration;
        const samples = still ? 1 : dance ? sections.length * 3 : 10;
        let path, startX, distance = 0;
        try {
          for (let i = 0; i < samples; i++) {
            const phase = still ? .5 : i / samples;
            // The robot's WebP plays by itself. Line and custom poses use the
            // same sampled SVG frames and facing as the final player.
            if (!i || character === "figure" || custom) {
              const url = frameURL(name, phase, plan, character, still);
              if (url.startsWith("blob:")) urls.push(url);
              image.src = url;
              await Promise.race([image.decode(), cancelled]);
            }
            if (!i) {
              startX = image.getBoundingClientRect().x;
              path = track(image, name, plan?.facing, still, { left: 0, right: scene.clientWidth });
              path?.pause();
              candidate.classList.add("ready");
            }
            if (path) {
              path.currentTime = phase * period;
              const box = image.getBoundingClientRect();
              distance = Math.max(distance, Math.abs(box.x - startX));
              if (box.top < -1 || box.bottom > scene.clientHeight + 1) {
                errors.push("Keep the character within the stage height.");
                break;
              }
            }
            await wait(still ? 380 : Math.max(24, 600 / sequence.length / samples));
          }
          if (actions.includes(name)) decoded.push(name);
          if (dance) {
            logs.push(`Afterglow · ${samples} poses · ${dance.bpm} BPM · ${(period / 1000).toFixed(2)} s`);
            if (!still && dance.tone !== "silent") {
              const buffer = soundtrack(dance);
              const samples = buffer.getChannelData(0);
              if (Math.abs(buffer.duration * 1000 - period) > 1 ||
                  !samples.every(Number.isFinite) || !samples.some(v => Math.abs(v) > .01)) {
                errors.push("The backing track is silent, invalid or out of sync.");
              } else {
                logs.push(`Verified ${dance.tone} music · ${buffer.length} samples · silent preview`);
              }
            }
            continue;
          }
          if (actions.length || custom) {
            const side = custom || Object.hasOwn(profiles, name);
            const view = side ? "side view, heading " + (plan?.facing ?? "right") : "front view";
            const travel = distance > 1 ? " · maximum displacement " + Math.round(distance) + "px" : "";
            const planted = !side && Array.from({length: samples}, (_,i) => pose(name, i/samples))
              .every(p => !p.legs[1].lift && !p.legs[-1].lift);
            logs.push(name + " · " + view + " · " + samples + " samples" + travel +
              (planted ? " · both feet planted" : ""));
          }
        } finally {
          path?.cancel();
        }
      }
    }
    const measuredAt = performance.now();
    const report = measurePreview(doc, { reducedMotion });
    report.actions = decoded;
    report.logs = [
      "Tested on stage in " + Math.round(measuredAt - start) + " ms.",
      "Measured " + report.samples + " layout samples in " + Math.round(performance.now() - measuredAt) + " ms.",
      ...logs, ...(custom?.logs ?? []),
    ];
    report.errors.push(...errors, ...(custom?.errors ?? []));
    return report;
  } catch {
    signal.throwIfAborted();
    return {
      width: scene.clientWidth, height: scene.clientHeight, contentHeight: 0,
      visible: 0, text: "", samples: 0, reducedMotion, animations: [], actions: [],
      warnings: [], errors: ["The preview failed to load or run on stage."],
    };
  } finally {
    candidate.remove();
    urls.forEach(url => URL.revokeObjectURL(url));
  }
}

export async function sendFeedback(scene, probe, reducedMotion, signal) {
  signal.throwIfAborted();
  const report = await inspect(scene, probe, reducedMotion, signal);
  const response = await fetch(api("feedback"), {
    method: "POST",
    credentials: "omit",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: probe.id, report }),
    signal,
  });
  if (!response.ok) throw new Error("Browser feedback unavailable");
  return report;
}
