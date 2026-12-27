import { api } from "./api.js";
import { createDetails } from "./details.js";
import { setupMemory } from "./memory.js";
import { watchModel } from "./model-status.js";

function element(tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

async function ask(message, history, request, preview, memoryId, progress, details) {
  const signal = AbortSignal.any([request, AbortSignal.timeout(300_000)]);
  // Cloudflare Tunnel needs SSE to relay browser probes before the turn finishes.
  const url = api("chat");
  const accept = url.startsWith("https://") ? "text/event-stream" : "application/x-ndjson";
  const response = await fetch(url, {
    method: "POST",
    credentials: "omit",
    headers: { "Content-Type": "application/json", Accept: accept },
    body: JSON.stringify({ message, history, memory_id: memoryId, ...preview.context() }),
    signal,
  });
  if (!response.ok) throw new Error("Chat unavailable");
  // Both transports send one JSON object per nonempty line.
  const parse = line => JSON.parse(line.startsWith("data:") ? line.slice(5) : line);
  let buffer = "";
  let result;
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.trim() || line.startsWith(":")) continue;
      const event = parse(line);
      if (event.probe) {
        progress("Testing the draft on stage…");
        details.add({kind: "test", title: "Testing on stage"});
        await preview.inspect(event.probe, signal);
        progress("Reviewing the test results…");
      } else if (event.trace) {
        details.add(event.trace);
        if (event.trace.kind === "reflection") progress("Reviewing results…");
      } else if (event.status) progress(event.status);
      else result = event;
    }
  }
  if (buffer.trim()) result = parse(buffer);
  if (
    !response.ok ||
    typeof result?.reply !== "string" ||
    !result.reply.trim() ||
    !Array.isArray(result.actions) ||
    !result.actions.every((action) => typeof action === "string")
  ) {
    throw new Error("Invalid chat response");
  }
  return result;
}

export function setupChat({ play, reset, preview, stop, isLooping, unlockAudio }) {
  const transcript = document.getElementById("transcript");
  const messages = document.getElementById("messages");
  const welcome = document.getElementById("welcome");
  const form = document.getElementById("composer");
  const input = document.getElementById("message");
  const send = document.getElementById("send");
  const clear = document.getElementById("clear");
  const memory = setupMemory();
  const stopWatching = watchModel();
  const prompts = document.querySelectorAll("[data-prompt]");
  let history = [];
  let active = null;
  let follow = true;

  // Follow streamed events while the reader is at the newest entry. Scrolling
  // back to inspect a tool call suspends following until they return.
  transcript.addEventListener("scroll", () => {
    follow = transcript.scrollHeight - transcript.clientHeight - transcript.scrollTop < 32;
  });
  const scroll = new ResizeObserver(() => {
    if (follow) transcript.scrollTop = transcript.scrollHeight;
  });
  scroll.observe(messages);

  function updateControls() {
    welcome.hidden = !!messages.childElementCount;
    clear.disabled = !welcome.hidden;
    preview.setBusy(!!active);
    memory.setBusy(!!active);
    prompts.forEach((button) => {
      button.disabled = !!active;
    });
    send.dataset.state = active ? "stop" : "send";
    send.formNoValidate = !!active;
    send.title = active ? "Stop response" : "Send message";
    send.setAttribute("aria-label", send.title);
    send.disabled = !active && !input.value.trim();
  }

  function resize() {
    input.style.height = "auto";
    input.style.height = `${input.scrollHeight + input.offsetHeight - input.clientHeight}px`;
  }

  function stopSimulation() {
    active?.abort();
    preview.stop();
    stop();
  }
  document.getElementById("stop").addEventListener("click", stopSimulation);

  // Local playback commands must work even when the model is busy or offline.
  function stopCommand(text) {
    return /^(?:(?:can|could|would) you )?(?:please[ ,]+)?(?:stop|halt|cancel)(?: (?:the )?(?:simulation|animation|movement|motion|running|walking|danc(?:e|ing)(?: and (?:the )?music)?|exercising|jumping|doing .+|now|it|everything))?(?:,? please)?[.!?]*$/i.test(text.trim());
  }

  async function submit(text = input.value, retry = false) {
    const message = text.trim();
    const stopping = stopCommand(message);
    if (!message || (active && !stopping)) return;
    if (stopping) stopSimulation();
    else unlockAudio();
    const request = new AbortController();
    active = request;
    messages.querySelector(".retry")?.remove();
    const turn = retry ? messages.lastElementChild : element("article", "turn", "");
    const answer = element("p", "waiting", "Thinking…");
    const speaker = element("strong", "agent", "Tiny Harness");
    speaker.prepend(document.querySelector("#brand svg").cloneNode(true));
    turn.replaceChildren(element("p", "question", message), speaker, answer);
    const details = createDetails(turn);
    if (!retry) messages.append(turn);
    if (!retry && text === input.value) input.value = "";
    updateControls();
    resize();
    input.focus({ preventScroll: true });
    follow = true;
    transcript.scrollTop = transcript.scrollHeight;

    let result;
    let failure;
    try {
      if (stopping) {
        result = {reply: "Simulation stopped.", actions: []};
        details.add({kind: "complete", title: "Stopped locally. No model call needed."});
      } else {
        result = await ask(message, history, request.signal, preview, memory.id, (status) => {
          if (active === request) answer.textContent = status;
        }, details);
        request.signal.throwIfAborted();
        if (result.error) failure = result.reply;
      }
    } catch (error) {
      failure = request.signal.aborted
        ? "Response stopped."
        : error.name === "TimeoutError"
          ? "The response timed out."
          : "Couldn’t reach Tiny Harness. Please try again.";
      details.add({kind: "error", title: failure});
    } finally {
      details.finish();
    }
    // Clearing the chat can start a new turn before the old fetch finishes.
    if (active !== request) {
      answer.className = "answer";
      answer.textContent = "Response stopped.";
      return;
    }
    active = null;
    updateControls();
    // Keep the final response in view below the expanded event list.
    turn.append(answer);
    if (failure) {
      answer.className = "error";
      answer.textContent = failure;
      const again = element("button", "retry", "Retry");
      again.type = "button";
      again.addEventListener("click", () => submit(message, true));
      turn.append(again);
    } else {
      answer.className = "answer";
      answer.textContent = result.reply;
      history.push(
        { role: "user", content: message },
        { role: "assistant", content: [...result.reply].slice(0, 4000).join("") },
      );
      history = history.slice(-8);
      if (Object.hasOwn(result, "canvas")) {
        preview.show(result.canvas);
        if (result.canvas?.browser && !result.runtime) {
          details.add({kind: "result", title: "Final browser report", data: result.canvas.browser});
        }
      }
      if (result.memory === "exact" || result.memory === "related") {
        turn.append(element("p", "checks", result.memory === "exact"
          ? "Reused a saved response" : "Used a related response"));
      }
      const design = Object.hasOwn(result, "canvas");
      const movement = result.motion?.frames?.length ||
        result.actions.some(name => !["idle", "talk", "think"].includes(name));
      const idle = result.actions.length === 1 && result.actions[0] === "idle";
      if (!stopping && idle && !design) {
        stopSimulation();
        details.add({kind: "playback", title: "Returned to idle"});
      } else if (!stopping && (movement || !isLooping() || (design && !result.canvas?.source.robot))) {
        play(result.actions, !design, result.motion);
        if (movement || design) {
          const continuous = isLooping();
          details.add({
            kind: "playback", title: continuous ? "Playing until stopped" : "Applied to stage",
            data: { actions: result.actions, motion: result.motion, loop: continuous },
          });
        }
      }
    }
    if (follow) transcript.scrollTop = transcript.scrollHeight;
  }

  input.addEventListener("input", () => {
    resize();
    updateControls();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if (!event.repeat) submit();
    }
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (active && !stopCommand(input.value)) active.abort();
    else submit();
  });
  prompts.forEach((button) =>
    button.addEventListener("click", (event) => {
      event.preventDefault();
      submit(button.dataset.prompt);
    }),
  );
  clear.addEventListener("click", (event) => {
    event.preventDefault();
    active?.abort();
    active = null;
    history = [];
    messages.replaceChildren();
    preview.show(null);
    input.value = "";
    resize();
    updateControls();
    reset();
    input.focus({ preventScroll: true });
  });
  updateControls();
  return () => {
    scroll.disconnect();
    stopWatching();
    active?.abort();
    active = null;
  };
}
