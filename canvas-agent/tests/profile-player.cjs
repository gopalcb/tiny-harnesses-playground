// Simulate generated instructions but exercise the installed rig, images,
// browser measurement, mirroring, travel, repetitions and pause for real.
const assert = require("node:assert/strict");

module.exports = async function profilePlayer(browser, url) {
  const page = await browser.newPage({ viewport: {width: 1280, height: 840} });
  const problems = [];
  const reports = [];
  page.on("pageerror", error => problems.push(error.message));
  const css = "body{margin:0;display:grid;height:100vh;place-items:center}#robot{width:27.6vw;height:27.6vh;object-fit:contain}";
  const doc = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' blob:">
    <style>${css}</style><img id="robot" src="/canvas-agent/motions/still.webp">`;
  const custom = {
    duration: 1600, reps: 2, facing: "left", loop: false,
    frames: [[0, 0, 0, 0, 0, 0, 0, 0, 0], [15, 40, 80, 40, 80, 90, 20, 90, 20], [0, 0, 0, 0, 0, 0, 0, 0, 0]],
  };
  await page.route("**/api/feedback", async route => {
    reports.push(route.request().postDataJSON().report);
    await route.fulfill({ status: 204 });
  });
  await page.route("**/api/chat", async route => {
    const { message, viewport } = route.request().postDataJSON();
    const actions = message === "custom" ? [] : [message];
    const motion = message === "custom" ? custom : message === "run"
      ? {facing: "left", reps: 1, loop: true} : {facing: "left", reps: 2, loop: false};
    const events = [
      {probe: {id: message, document: doc, motion, actions}},
      {reply: "Done", actions, motion,
        canvas: {source: {html: "", css, robot: true}, document: doc, checks: [viewport], attempts: 1}},
    ];
    await route.fulfill({contentType: "application/x-ndjson", body: events.map(e => JSON.stringify(e)).join("\n") + "\n"});
  });

  async function waitFor(action) {
    await page.waitForFunction(name => document.querySelector("#robot")?.dataset.action === name, action, {timeout: 8000});
  }
  async function send(action) {
    await page.locator("#message").fill(action);
    await page.locator("#message").press("Enter");
    await waitFor(action);
    assert.deepEqual(reports.at(-1).errors, []);
  }
  try {
    await page.goto(url);
    // Exercise the retained manual controls in this test only.
    await page.locator(".stage-footer").evaluate(el => { el.style.display = "flex"; });
    await waitFor("idle");
    for (const [width, height] of [[390, 844], [1280, 840]]) {
      await page.setViewportSize({width, height});
      await page.evaluate(async () => {
        const {track} = await import("/canvas-agent/motion-player.js");
        const {travel} = await import("/canvas-agent/kinematics.js");
        const {durations} = await import("/canvas-agent/motions/durations.js");
        const image = document.querySelector("#robot");
        const scene = image.closest(".scene").getBoundingClientRect();
        const box = image.getBoundingClientRect();
        const scale = Math.min(box.width / 620, box.height / 640);
        // A prior moving scene must not override the requested heading.
        const prior = image.animate([{transform:"translateX(0)"},{transform:"translateX(65px)"}], 5000);
        prior.pause();
        const steady = track(image, "walk", "left", false, scene);
        steady.pause();
        const start = image.getBoundingClientRect().x;
        prior.currentTime = 5000;
        steady.currentTime = 250;
        if (image.getBoundingClientRect().x >= start) throw Error("Prior motion reversed the walk");
        steady.cancel();
        prior.cancel();
        for (const name of ["walk", "run"]) {
          for (const facing of ["left", "right"]) {
            const sign = facing === "left" ? -1 : 1;
            const path = track(image, name, facing, false, scene);
            path.pause();
            const timing = path.effect.getTiming();
            const stride = scale * travel[name];
            const distance = stride * timing.duration / durations[name];
            if (timing.iterations !== Infinity || distance < scene.width) throw Error("Short gait path");
            let previous = box.x;
            let wraps = 0;
            for (let i = 1; i <= 64; i++) {
              path.currentTime = i * timing.duration / 32;
              const pos = image.getBoundingClientRect();
              if (parseFloat(getComputedStyle(image).scale) !== sign) throw Error("Gait reversed");
              let step = (pos.x - previous) * sign;
              if (step < 0) {
                if (pos.left + pos.width/2 > scene.left && pos.left + pos.width/2 < scene.right)
                  throw Error("Wrapped before leaving the stage");
                wraps++;
                step += distance;
              }
              if (Math.abs(step - distance / 32) > .1) throw Error("Gait speed mismatch");
              previous = pos.x;
            }
            if (wraps !== 2) throw Error("Gait did not wrap exactly twice");
            path.cancel();
          }
        }
      });
    }
    await page.locator(".dock > [data-move=walk]").click();
    await waitFor("walk");
    await page.waitForTimeout(2350);
    const actor = page.locator("#robot");
    const routeTime = () => actor.evaluate(el => el.getAnimations()[0]?.currentTime ?? 0);
    assert.ok(await routeTime() > 2200, "Travel continues across gait cycles");
    await page.locator("#character").selectOption("robot");
    await page.waitForFunction(() => document.querySelector("#robot").src.includes("walk.webp"));
    assert.ok(await routeTime() > 2200, "Changing character should preserve the active route");
    await page.locator("#character").selectOption("figure");
    await page.waitForFunction(() => document.querySelector("#robot").src.startsWith("blob:"));
    assert.ok(await routeTime() > 2200);
    await page.locator("#stop").click();
    await waitFor("idle");
    assert.equal(await routeTime(), 0);

    await send("run");
    assert.ok(reports.at(-1).logs.some(log => log.includes("heading left")));
    await page.waitForFunction(() => {
      const img = document.querySelector("#preview").contentDocument.querySelector("#robot");
      return img && parseFloat(getComputedStyle(img).scale) === -1 && img.getBoundingClientRect().x < img.offsetLeft;
    }, null, {timeout: 3000});

    await page.waitForTimeout(1650);
    assert.equal(await actor.getAttribute("data-action"), "run");
    await send("custom");
    assert.ok(reports.at(-1).logs.some(log => log.includes("poses")));
    const rendered = page.frameLocator("#preview").locator("#robot");
    await page.waitForFunction(() => {
      const img = document.querySelector("#preview").contentDocument.querySelector("#robot");
      return img?.currentSrc.startsWith("blob:") && img.naturalWidth > 0;
    }, null, {timeout: 2000});
    const first = await rendered.getAttribute("src");
    await page.waitForTimeout(200);
    assert.notEqual(first, await rendered.getAttribute("src"));
    await page.waitForTimeout(1500);
    assert.equal(await page.locator("#robot").getAttribute("data-action"), "custom");
    await page.locator("#motion").click();
    await waitFor("idle");
    await send("custom");
    const still = await rendered.getAttribute("src");
    await page.waitForTimeout(250);
    assert.equal(still, await rendered.getAttribute("src"));
    await page.locator("#more").click();
    await page.locator('#moves [data-move="pushup"]').click({timeout: 3000});
    await waitFor("pushup");
    assert.match(await rendered.getAttribute("src"), /^blob:/);
    await page.locator("#character").selectOption("robot");
    await page.waitForFunction(() => document.querySelector("#robot").src.includes("posters/pushup.webp"));
    assert.match(await rendered.getAttribute("src"), /posters\/pushup\.webp/);
    await page.locator("#motion").click();
    await waitFor("idle");
    await send("pushup");
    assert.equal(await rendered.evaluate(el => parseFloat(getComputedStyle(el).scale)), -1);
    const src = await rendered.getAttribute("src");
    await page.waitForFunction(previous => document.querySelector("#robot").src !== previous, src, {timeout: 10000});
    assert.equal(await page.locator("#robot").getAttribute("data-action"), "pushup");
    await waitFor("idle");
    await page.locator("#clear").click();
    await waitFor("idle");
    assert.deepEqual(problems, []);
    console.log("Profile motion, repetitions, custom poses and reduced motion passed");
  } finally {
    await page.close();
  }
};
