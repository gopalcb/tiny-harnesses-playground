# Tiny Harness — Agent tool calling & reflection simulation

Run `./start.command` from this folder. With the portfolio running (`npm start` in
`../profile`), open [Tiny Harness on port 4200](http://127.0.0.1:4200/tiny-harness-canvas-simulation).
The portfolio loads Tiny Harness as a local Angular route with the site's shared header.
The [standalone app](http://127.0.0.1:2030/) also works without the portfolio.
The launcher uses uv and Python 3.11 or newer. Press Control-C in the server
terminal to stop it. Keep the backend on loopback with a single worker so feedback
reaches the process that issued the preview.

Chat needs a local OpenAI-compatible model with function calling. The interactive
app tests drafts in your open tab without launching a separate browser. Type **stop** to end a simulation, even while the model is busy.

## Try it

The stage uses the line figure. The footer is temporarily hidden via
`.stage-footer` in `ui/style.css`. It retains the robot selector, manual
movements, playback controls and code view for later use.

- Try “Dance” or “Dance once with slower house music”. The model retrieves
  Afterglow's eight phrases and music chart, chooses a movement accent for each
  phrase and writes a five-note hook. At 128 BPM the 64 beats take 30 seconds.
  The browser checks the animation and synthesized audio silently. The accepted
  mix uses the existing figure and background. Use **Mute music** in chat or
  type **stop** to end both. With reduced motion enabled the pose is silent.
  The [original preview](http://127.0.0.1:4200/canvas-agent/dance.html) shares
  the choreography and synthesizer but has its own lighting and controls.
- Ask for another dance to get a different sequence. The live player draws
  eight phrases from ten, including Charleston steps and cross jacks. It keeps
  the glide, kicks and cartwheel connected and ends on the spin and landing.
  With a previous dance in this browser's memory, the next mix changes the
  opener, at least five phrase positions, five accents and three melody notes.
  It also changes key and switches between breakbeat, four-on-the-floor,
  half-time and shuffle. A continuous performance loops its accepted arrangement
  until you request another or stop.
- Try “Walk”, “Run to the left”, “Do push-ups”, or “Lift one knee while reaching
  both arms forward”. Activities repeat until you type **stop**
  or start a different activity. Travel wraps at the stage edge
  and maintains its heading. March and jog face forward in place.
- Try “Do 20 push-ups” for a fixed count. Explicit counts from one to twenty
  finish automatically. Short gestures such as greetings play once by default.
  With reduced motion enabled, the character holds a still pose.
- Try “Make the background a blue gradient and float the character up and down”.
  Watch the **Testing draft** indicator and follow **Workflows** in chat to
  inspect model passes, token usage, tool arguments and results, validation
  errors, stage measurements, revisions, timing and memory decisions. Tool
  payloads are shown as text. Workflows opens automatically. Scroll up to inspect
  an earlier step and return to the bottom to follow the live log.
- When the footer is enabled, **Code** shows the accepted document. **Preview** switches back. **Reset**
  clears the design. Stopping freezes generated CSS and returns the character
  to idle. Type a new request to change the animation.

For new movements the model can submit two to eight side-view poses with named
joint directions or angles, a facing direction, duration and repetitions.
The stage checks limb reach and reports knee and hand movement. The rig is
two-dimensional. Twists, motion toward the camera and interactions with objects
are approximate. Walking and running take priority over an earlier CSS path.

## How a turn works

1. The page supplies the previous four exchanges, current HTML and CSS, character,
   bounds and action, viewport, colors and motion preference. The server supplies
   the renderer defaults and clip durations from `ui/motions/durations.js`.
2. `backend/agent.py` looks up relevant accepted answers. On a miss the local
   model chooses its own reply, movements and tools. The agent factory and
   permission checks come from the OpenAI wrapper in `lib.custom-llm-services`.
   `agent-wrappers/canvas.yaml` configures the model. `backend/agent_wrapper.py`
   implements the calls to replace a design, append CSS, try a motion or reset.
3. The server validates generated HTML and CSS, including nested keyframes,
   and streams a one-use probe to the UI. A temporary sandboxed frame displays
   the draft on the stage at its actual size. The host uses the selected
   character renderer, samples the proposed motion, checks layout and CSS
   animations with `ui/measure.js`, and reports timings, warnings and errors.
   The accepted document remains intact while the model reviews the result.
4. Each tool returns its report to the same model run. The model can revise the
   draft up to twice. The UI commits only an accepted design. Cancellation,
   timeout or failed verification leaves the visible design unchanged.
   Measurements cannot prove that every frame is correct or that the answer
   matches the intended meaning.

The CLI can only list, size or read the temporary preview files. SQLite tools
evaluate expressions in memory. Text extraction reads local markup. Generated
scripts and external resources are blocked. The application controls WebP URLs.

## Saved responses

A random ID in browser storage scopes saved questions to that browser origin.
SQLite stores accepted questions, replies, actions, editable designs, revision
counts and short check summaries in `.data/memory.sqlite3`. This local file is
unencrypted and excluded from Git. Prior history and starting designs are hashed
for context matching. Failed drafts and full runtime logs are excluded. The store
keeps up to 256 entries and expires entries after 30 days on access.

Exact matches require the same question, starting canvas, history, model and
display context. Dance answers always return to the model as references for a
fresh arrangement. The app rechecks other saved visual changes before reuse. For a
related prompt on the same starting canvas, the model gets the prior example
and verification notes to adapt. Similarity uses the sibling `rag-agents/.venv`
and locally cached MiniLM weights, offline. If unavailable, word overlap provides
a fallback. This is retrieval, with no model training.

**Clear chat** cancels the current turn and clears the page. **Memory → Clear
memory** removes this browser's saved replies and keeps the current chat open.

| Environment variable | Behavior |
| --- | --- |
| `CANVAS_LLM_URL` | Defaults to `http://127.0.0.1:7001/v1` or the port in `LOCAL_LLM_MANAGER_CHAT_PORT`. |
| `CANVAS_LLM_MODEL` | Defaults to `default_model`. |
| `CANVAS_LLM_KEY` | Defaults to `local`. |
| `CANVAS_LLM_OFF=1` | Disable model requests. |
| `CANVAS_CACHE_OFF=1` | Disable retrieval and storage of new answers. |
| `CANVAS_CACHE_PATH` | Choose another local SQLite file. |
| `CANVAS_EMBED_OFF=1` | Use word overlap for related queries. |

## API

The composer checks `GET /api/model/status` every 15 seconds while visible.
It uses the configured local provider without generating text. For MLX, the
backend reads the local listener's model name because the catalog can contain
multiple cached models. The name is omitted if it cannot be identified.

`POST /api/chat` accepts a message, optional history, viewport, state,
reduced_motion, canvas and memory_id. Use the last result's `canvas.source` for
follow-ups. No canvas field preserves the current design. A null canvas resets
it. Plain JSON clients without a UI use the offline Chromium checker for
designs. Only this path and offline browser tests need a separate Chromium
installation (`uv run --locked playwright install chromium`).

```sh
curl http://127.0.0.1:2030/api/chat -H 'Content-Type: application/json' \
  -d '{"message":"Jump and wave","history":[]}'
```

For the interactive loop set `browser_feedback` to true and send
`Accept: text/event-stream` through Cloudflare Tunnel. Local clients can also use
`Accept: application/x-ndjson`. The stream contains status updates, trace events,
probes and the final result. A trace includes kind, title, elapsed_ms and
optional data. Each probe has a one-use ID, document and
optional actions. POST the ID and measured report to `/api/feedback` within
15 seconds while continuing to read the stream. See `ui/browser-feedback.js`
and `backend/feedback.py` for the schema. Expired or duplicate IDs return 410.
`DELETE /api/memory` clears the UUID supplied in `X-Canvas-Memory`. API clients
that omit an ID share one local API namespace. `GET /api/health` checks the server.

## Animation source and tests

The line character in `ui/figure.js` draws SVG frames from `ui/front-pose.js`
and `ui/kinematics.js`. The original robot remains available in the selector.
The shipped WebPs in `ui/motions` are ready to use. The character is a vector
interpretation of the front view in `image.png`. Edit `art/robot.cjs` for the
jointed model and `art/motion.cjs` for poses and timing. Use Node.js 22.12+ and
`npm install` for optional browser and art tooling. Run `npm run poses` for a
contact sheet in `art/outputs/poses.png` and side-view sequences in
`art/outputs/profile-poses.png`, or `npm run art` to rebuild and check
the transparent animations, still poses and timing manifest.

`ui/profile.js` draws the side-view armor. `ui/kinematics.js` solves joints
for planted feet and hands, and interpolates custom joint poses. The WebP
builder and the live player share this geometry. `ui/motion-player.js` scales
travel to the displayed stride length and wraps the route offstage without reversing.

- Run `uv run --locked pytest -q` for backend tests. Set `CANVAS_TEST_CHROMIUM=1`
  and `CANVAS_TEST_MINILM=1` to include real browser rendering and offline embeddings.
- With the app running, set `CANVAS_URL=http://127.0.0.1:4200/tiny-harness-canvas-simulation`.
  Run `npm run test:spa` to check menu navigation and live scrolling.
  Use `npx playwright install chromium` if the Node browser is missing. Run
  `npm test` for desktop and mobile UI tests using simulated provider results.
- With the local model running, `npm run test:dance:live` checks two identical
  requests, the audio output, unchanged stage geometry, mute, stop and SPA navigation.
  `npm run test:live` checks live animation, cache
  replay, gestures, a browser-only overflow fault, follow-up edits, source display
  reset and model-selected joint movements. The live tests use temporary browser profiles and clear their own
  saved responses. They can take several minutes depending on the local model.
