// Exercise two independent model turns with identical starting state in the SPA.
const assert = require("node:assert/strict");
const {chromium} = require("playwright");

async function main() {
  const browser = await chromium.launch({args:["--autoplay-policy=user-gesture-required"]});
  const page = await browser.newPage({viewport:{width:1350,height:860}, reducedMotion:"no-preference"});
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("response", response => {
    if (response.url().endsWith("/api/feedback")) console.log("Browser probe",response.status());
  });
  await page.addInitScript(() => {
    const start = AudioBufferSourceNode.prototype.start;
    window.played = [];
    AudioBufferSourceNode.prototype.start = function(...args) {
      const samples = this.buffer.getChannelData(0);
      const event = {state:this.context.state, loop:this.loop, seconds:this.buffer.duration,
        peak:samples.reduce((v,x)=>Math.max(v,Math.abs(x)),0), ended:false};
      window.played.push(event);
      window.lastAudioContext = this.context;
      this.onended = () => event.ended = true;
      return start.apply(this,args);
    };
  });
  const stage = () => page.evaluate(() => {
    const image = document.querySelector("#robot");
    const {width,height,x,y} = image.getBoundingClientRect();
    const bounds = image.closest(".scene").getBoundingClientRect();
    return {width,height,x:(x-bounds.x).toFixed(2),y:(y-bounds.y).toFixed(2),
      background:getComputedStyle(document.querySelector("#stage")).backgroundColor};
  });
  const input = page.locator("#message");
  async function ask() {
    const response = page.waitForResponse(r => r.url().endsWith("/api/chat"), {timeout:260000});
    await input.fill("dance");
    await input.press("Enter");
    const lines = (await (await response).text()).trim().split("\n").map(line => JSON.parse(line));
    const result = lines.pop();
    console.log(lines.filter(e => e.trace?.kind === "tool").map(e => e.trace.data));
    console.log(result.reply, result.tools, result.motion, result.runtime?.logs);
    assert.ok(!result.error);
    assert.ok(result.tools.includes("remix_dance"));
    assert.equal(result.canvas, undefined);
    assert.ok(result.runtime.logs.some(s => s.includes("silent preview")));
    assert.ok(result.motion.loop);
    assert.notEqual(result.memory,"exact");
    await page.waitForSelector("#robot[data-action=dance]");
    await page.getByRole("button",{name:"Mute music"}).waitFor();
    return result.motion.dance;
  }
  try {
    await page.goto(process.env.CANVAS_URL || "http://127.0.0.1:4200/tiny-harness-canvas-simulation");
    await page.locator("#robot[data-action=idle]").waitFor();
    const initial = await stage();
    const first = await ask();
    assert.deepEqual(await stage(),initial);
    const played = await page.evaluate(()=>window.played);
    assert.equal(played.length,1);
    assert.ok(played[0].loop && played[0].state==="running" && played[0].peak>.01);
    assert.ok(Math.abs(played[0].seconds - 64*60/first.bpm)<.001);
    await page.locator("#dance-sound").click();
    await page.waitForFunction(()=>window.played[0].ended);
    await page.locator("#dance-sound").click();
    await page.waitForFunction(()=>window.played.length===2);
    await input.fill("stop dancing");
    await input.press("Enter");
    await page.waitForFunction(()=>window.played[1].ended);
    await page.locator("#robot[data-action=idle]").waitFor();
    await page.locator("#clear").click();
    const second = await ask();
    const changes = key => [...first[key]].filter((v,i)=>v!==second[key][i]).length;
    assert.ok(changes("steps")>=5 && changes("order")>=5 && changes("melody")>=3);
    assert.notEqual(second.groove,first.groove);
    assert.ok(Math.abs(first.transpose-second.transpose)>=3);
    assert.deepEqual(await stage(),initial);
    await page.locator('nav a[href="/rag-agents"]').click();
    await page.waitForFunction(()=>window.lastAudioContext.state==="closed");
    assert.deepEqual(errors,[]);
    console.log("Both live mixes played. Size, background, mute, stop and teardown passed.");
  } finally {
    const id = await page.evaluate(()=>localStorage.getItem("canvas-agent.memory"));
    if (id) await page.request.delete(new URL("/canvas-agent/api/memory",page.url()).href,
      {headers:{"X-Canvas-Memory":id}});
    await browser.close();
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
