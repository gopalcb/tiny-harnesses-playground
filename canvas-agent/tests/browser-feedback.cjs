// An intentionally broken draft, a repair, and a subsequent movement. A real
// browser measures the sandbox while mocked endpoints isolate this test from ML.
const assert = require("node:assert/strict");

module.exports = async function browserFeedback(browser, url) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 820 } });
  const drafts = [];
  const requests = [];
  const snapshots = [];
  const problems = [];
  const html = "<p>Verified scene</p>";
  const css = "body{background:teal}p{animation:bob 1s infinite alternate}@keyframes bob{to{transform:translateY(12px)}}";
  const document = `<style>${css}</style>${html}`;
  let deleted;
  page.on("pageerror", error => problems.push(error.message));
  await page.route("**/api/memory", async route => {
    deleted = { method: route.request().method(), id: route.request().headers()["x-canvas-memory"] };
    await route.fulfill({ json: { cleared: true } });
  });
  await page.route("**/api/feedback", async route => {
    const { id, report } = route.request().postDataJSON();
    drafts.push({ id, report });
    snapshots.push(await page.locator("#preview").evaluate(frame => frame.srcdoc));
    await route.fulfill({ json: { ok: true } });
  });
  await page.route("**/api/chat", async route => {
    const request = route.request().postDataJSON();
    requests.push(request);
    if (request.message === "Draft then cancel") {
      const probe = { id:"cancel", document:"<p>Temporary preview</p>" };
      return route.fulfill({contentType:"application/x-ndjson", body:
        JSON.stringify({probe}) + "\n" + JSON.stringify({reply:"Late", actions:["run"]}) + "\n"});
    }
    if (requests.length > 2) {
      return route.fulfill({ json: requests.length === 3
        ? { error: true, reply: "Could not verify layout.", actions: [] }
        : { reply: "Retried successfully.", actions: [] } });
    }
    const events = requests.length === 1 ? [
      { trace: {kind:"tool", title:"Calling render_canvas", data:{arguments:{design:"<strong>draft</strong>"}}} },
      { probe: { id: "broken", document: "<div style='width:4000px'>Overflows</div>" } },
      { trace: {kind:"browser", title:"Draft 1 measured", data:{...request.viewport, errors:["overflow"]}} },
      { status: "Revising…" },
      { trace: {kind:"reflection", title:"Reviewing results", data:{pass:2}} },
      { probe: { id: "repaired", document } },
      { trace: {kind:"browser", title:"Draft 2 measured", data:{...request.viewport, errors:[], text:"Verified scene"}} },
      { reply: "Ready", actions: ["idle"], memory: "related",
        canvas: { source: { html, css, robot: false }, checks: [request.viewport], attempts: 2, document,
          browser: { ...request.viewport, logs: ["Animation checked."] } } },
    ] : [
      { probe: { id: "movement", document: '<img id="robot" width="72" src="/canvas-agent/motions/posters/wave.webp">',
        actions: ["wave", "jump"] } },
      { reply: "Hello", actions: ["wave"], tools: ["play"], memory: "exact" },
    ];
    await route.fulfill({
      contentType: "application/x-ndjson",
      body: events.map(e => JSON.stringify(e)).join("\n") + "\n",
    });
  });
  await page.goto(url);
  // Exercise the retained manual controls in this test only.
  await page.locator(".stage-footer").evaluate(el => { el.style.display = "flex"; });
  await page.locator("#message").fill("Animate the label");
  await page.locator("#message").press("Enter");
  await page.locator("#testing").waitFor();
  assert.ok(await page.locator(".probe.ready").isVisible());
  assert.ok(await page.locator("#preview").isHidden());
  await page.locator("#preview").waitFor();
  const first = requests[0];
  assert.equal(first.browser_feedback, true);
  assert.equal(first.state.action, "idle");
  assert.ok(first.state.robot.width > 0 && first.state.robot.height > 0);
  assert.equal(first.canvas, null);
  assert.match(first.memory_id, /^[\da-f-]{36}$/);
  assert.deepEqual(drafts.map(d => d.id), ["broken", "repaired"]);
  assert.deepEqual(snapshots, ["", ""]);
  assert.match(drafts[0].report.errors.join(" "), /overflow/i);
  const { report } = drafts[1];
  assert.equal(report.width, first.viewport.width);
  assert.equal(report.height, first.viewport.height);
  assert.deepEqual(report.errors, []);
  assert.ok(report.samples > 1 && report.animations[0].changed);
  assert.ok(report.logs.length > 0);
  assert.equal(report.text, "Verified scene");
  assert.equal(await page.locator(".probe").count(), 0);
  await page.getByText("Used a related response").waitFor();
  assert.equal(first.state.character, "figure");
  const details = page.locator(".details").first();
  assert.ok(await details.evaluate(el => el.open));
  assert.match(await details.innerText(), /1 tool call · 2 tests/);
  await details.getByText("Calling render_canvas").click();
  assert.match(await details.innerText(), /<strong>draft<.strong>/);
  assert.equal(await details.locator("strong").count(), 0);
  await details.getByText("Reviewing results").waitFor();
  await details.getByText("Draft needs changes").click();
  assert.match(await details.innerText(), /overflow/i);
  await details.getByText("Stage test passed").click();
  assert.match(await details.innerText(), /Verified scene/);
  await details.locator(":scope > summary").click();
  await page.locator("#motion").click();
  await page.waitForFunction(() =>
    document.getElementById("preview").contentDocument.getAnimations()[0]?.playState === "paused");
  await page.locator("#message").fill("Wave");
  await page.locator("#message").press("Enter");
  await page.getByText("Reused a saved response").waitFor();
  assert.equal(requests[1].reduced_motion, true);
  assert.deepEqual(requests[1].canvas, { html, css, robot: false });
  assert.equal(requests[1].memory_id, first.memory_id);
  assert.equal(snapshots[2], document);
  assert.equal(drafts[2].report.reducedMotion, true);
  assert.deepEqual(drafts[2].report.actions, ["wave", "jump"]);
  assert.deepEqual(drafts[2].report.errors, []);
  await page.locator("#robot").waitFor();
  await page.locator("#preview").waitFor();
  await page.locator("#message").fill("Another change");
  await page.locator("#message").press("Enter");
  await page.locator(".retry").waitFor();
  assert.equal(await page.locator("#preview").evaluate(frame => frame.srcdoc), document);
  await page.locator(".retry").click();
  await page.getByText("Retried successfully.").waitFor();
  assert.deepEqual(requests[3].history, requests[2].history);
  await page.locator("#motion").click();
  await page.locator("#message").fill("Draft then cancel");
  await page.locator("#message").press("Enter");
  await page.locator(".probe.ready").waitFor();
  await page.locator("#message").fill("stop");
  await page.locator("#message").press("Enter");
  await page.getByText("Simulation stopped.").waitFor();
  await page.locator(".probe").waitFor({state: "detached"});
  assert.equal(await page.locator("#preview").evaluate(frame => frame.srcdoc), document);
  await page.waitForFunction(() =>
    document.getElementById("preview").contentDocument.getAnimations()[0]?.playState === "paused");
  assert.equal(drafts.length, 3, "Aborted checks should not post feedback");
  assert.equal(requests.length, 5, "Stop is a local command");
  assert.equal(await page.getByText("Late", {exact:true}).count(), 0);
  await page.locator("#clear").click();
  assert.equal(deleted, undefined);
  await page.reload();
  await page.locator("#memory").click();
  await page.locator("#clear-memory").click();
  await page.getByText("Saved responses cleared.").waitFor();
  assert.deepEqual(deleted, { method: "DELETE", id: first.memory_id });
  assert.deepEqual(problems, []);
  await page.close();
  console.log("In-browser measurement, repair, playback and memory controls passed");
};
