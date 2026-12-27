import { setupChat } from "./chat.js";
import { durations } from "./motions/durations.js";
import { createPlayer } from "./motion-player.js";
import { setupPreview } from "./preview.js";

const byId = (id) => document.getElementById(id);
const labels = {
  idle: "Idle",
  wave: "Waving",
  jump: "Jumping",
  dance: "Dancing",
  clap: "Clapping",
  bow: "Bowing",
  nod: "Nodding",
  shake: "Shaking",
  think: "Thinking",
  smile: "Smiling",
  sad: "Sad",
  angry: "Angry",
  surprised: "Surprised",
  laugh: "Laughing",
  wink: "Winking",
  heart: "Love",
  point: "Pointing",
  shrug: "Shrugging",
  walk: "Walking",
  run: "Running",
  march: "Marching",
  jog: "Jogging",
  pushup: "Push-up",
  squat: "Squatting",
  lunge: "Lunging",
  kick: "Kicking",
  plank: "Plank",
  kneel: "Kneeling",
  profile: "Profile",
  situp: "Sit-up",
  custom: "Moving",
  unavailable: "Motion unavailable",
  cheer: "Cheering",
  sleep: "Sleeping",
  talk: "Talking",
  stretch: "Stretching",
};
export function mountHarness() {
  const lifetime = new AbortController();
  const {signal} = lifetime;
  const robot = byId("robot");
  const preview = setupPreview(robot);
  const stage = byId("stage");
  const motion = byId("motion");
  const expand = byId("expand");
  const more = byId("more");
  const library = byId("library");
  const main = stage.closest(".harness-workspace");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let still = reduced.matches;
  const character = byId("character");
  const player = createPlayer(robot, preview, announce);
  player.setCharacter(character.value);
  character.onchange = () => player.setCharacter(character.value);
  const title = name => ({ pushup: "Push-up", situp: "Sit-up" })[name] ?? name[0].toUpperCase() + name.slice(1);

  function announce(name) {
    const status = still && name === "idle" ? "Paused" : labels[name] ?? title(name);
    byId("status").textContent = status;
    const subject = robot.dataset.character === "robot" ? "White humanoid robot" : "Stick figure";
    robot.alt = subject + ". " + status;
    stage.classList.toggle("playing", !["idle", "unavailable"].includes(name));
    robot.dataset.action = name;
    for (const item of stage.querySelectorAll("[data-move]")) {
      item.classList.toggle("active", item.dataset.move === name);
    }
  }

  function play(actions, reveal = false, plan = null) {
    player.play(actions, reveal, plan, still);
  }
  function reset() {
    play([]);
  }

  function setMotion(value) {
    still = value;
    stage.classList.toggle("still", still);
    preview.setPaused(still);
    motion.title = still ? "Enable animation" : "Pause animation";
    motion.setAttribute("aria-label", motion.title);
    reset();
  }
  motion.onclick = () => setMotion(!still);
  reduced.addEventListener("change", () => setMotion(reduced.matches), {signal});
  setMotion(still);

  function showLibrary(show) {
    more.setAttribute("aria-expanded", String(show));
    library.hidden = !show;
  }
  for (const name of Object.keys(durations)) {
    const button = document.createElement("button");
    button.textContent = title(name);
    button.dataset.move = name;
    byId("moves").append(button);
  }
  for (const button of stage.querySelectorAll("[data-move]")) {
    button.onclick = () => {
      if (library.contains(button)) more.focus();
      showLibrary(false);
      play([button.dataset.move], true);
    };
  }
  more.onclick = () => showLibrary(library.hidden);
  byId("dismiss").onclick = () => {
    showLibrary(false);
    more.focus();
  };
  document.addEventListener("pointerdown", (event) => {
    if (!library.contains(event.target) && !more.contains(event.target)) showLibrary(false);
  }, {signal});

  expand.onclick = () => {
    const expanded = main.classList.toggle("expanded");
    expand.title = expanded ? "Show chat" : "Expand canvas";
    expand.setAttribute("aria-label", expand.title);
  };
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!library.hidden) byId("dismiss").click();
    else if (main.classList.contains("expanded")) expand.click();
  }, {signal});

  const closeChat = setupChat({
    play, reset, preview, stop: reset, isLooping: player.isLooping, unlockAudio: player.unlockAudio,
  });
  return () => {
    lifetime.abort();
    closeChat();
    preview.destroy();
    player.destroy();
  };
}
