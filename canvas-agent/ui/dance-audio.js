import { score } from "./dance-music.js";

// Decode once in the silent probe. Playback uses exactly those samples even
// though the final streaming event carries a new copy of the arrangement.
let lastKey, lastBuffer;
export function soundtrack(remix) {
  const key = JSON.stringify(remix);
  if (key !== lastKey) {
    lastBuffer = score(remix);
    lastKey = key;
  }
  return lastBuffer;
}

export function createDanceAudio() {
  const button = document.createElement("button");
  button.id = "dance-sound";
  button.type = "button";
  const header = document.querySelector("#conversation header");
  let context, source, muted = false, cue;

  function disconnect() {
    source?.stop();
    source?.disconnect();
    source = null;
  }

  function sync() {
    disconnect();
    if (!cue) return;
    const playing = !muted && context?.state === "running";
    button.textContent = playing ? "Mute music" : "Enable music";
    if (!playing) return;
    const buffer = soundtrack(cue.remix);
    const offset = (performance.now() - cue.start) / 1000;
    if (!cue.loop && offset >= buffer.duration) return;
    source = context.createBufferSource();
    source.buffer = buffer;
    source.loop = cue.loop;
    source.connect(context.destination);
    source.start(0, Math.max(0, offset) % buffer.duration);
  }

  // Only the submit gesture is guaranteed to carry browser activation. Audio
  // stays silent until the final accepted dance, never during an agent probe.
  function unlock() {
    try {
      if (!context) {
        context = new AudioContext();
        context.onstatechange = sync;
      }
      if (context.state === "suspended") context.resume().catch(sync);
    } catch {
      // Keep visual playback available. The music button lets the user retry.
    }
  }
  button.onclick = () => {
    muted = !!source;
    if (!muted) unlock();
    sync();
  };
  function stop() {
    cue = null;
    disconnect();
    button.remove();
  }
  return {
    unlock,
    stop,
    start(remix, start, loop) {
      stop();
      if (!remix || remix.tone === "silent") return;
      cue = { remix, start, loop };
      header.append(button);
      sync();
    },
    destroy() {
      stop();
      if (context) {
        context.onstatechange = null;
        context.close();
      }
    },
  };
}
