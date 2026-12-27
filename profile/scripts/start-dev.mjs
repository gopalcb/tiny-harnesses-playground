// Keep the development API and Vite on the same lifecycle. An API started
// separately (including by rag-agents/start.command) belongs to its caller.
import { spawn, execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";

const proxy = JSON.parse(readFileSync(new URL("../proxy.conf.json", import.meta.url)));
const target = new URL(proxy["/api/rag/**"].target);
const backend = new URL("../../rag-agents/", import.meta.url);
let api, angular;

async function ready() {
  try {
    const response = await fetch(new URL("/api/rag/health", target), {
      signal: AbortSignal.timeout(3000), redirect: "error",
    });
    if (response.ok && (await response.json()).status === "ready") return true;
  } catch (error) {
    if (error.cause?.code === "ECONNREFUSED") return false;
  }
  throw new Error(`The service at ${target.origin} did not return a RAG readiness response.`);
}

function stop() {
  angular?.kill("SIGTERM");
  api?.kill("SIGTERM");
}
for (const signal of ["SIGINT", "SIGTERM", "SIGHUP"]) process.once(signal, stop);

try {
  if (!(await ready())) {
    console.log(`Starting the RAG API on ${target.origin}…`);
    const env = { ...process.env };
    delete env.VIRTUAL_ENV;
    execFileSync("uv", ["sync", "--locked", "--python", "3.13"], { cwd: backend, env, stdio: "inherit" });
    api = spawn(".venv/bin/python", [
      "-m", "uvicorn", "backend.app:app", "--host", target.hostname, "--port", target.port, "--no-access-log",
    ], { cwd: backend, env, stdio: "inherit" });
    api.once("exit", () => angular?.kill("SIGTERM"));
    const deadline = Date.now() + 60_000;
    while (!(await ready())) {
      if (api.exitCode !== null || api.signalCode || Date.now() > deadline) {
        throw new Error("The RAG API failed to start. Check the Python output above.");
      }
      await wait(250);
    }
  }
  console.log(`RAG API ready on ${target.origin}`);
  angular = spawn("ng", ["serve", "--host", "127.0.0.1", ...process.argv.slice(2)], { stdio: "inherit" });
  process.exitCode = await new Promise((resolve, reject) => {
    angular.once("error", reject);
    angular.once("exit", code => resolve(code ?? 1));
  });
} catch (error) {
  console.error(error.message, "Use npm run start:ui for the site alone.");
  process.exitCode = 1;
} finally {
  stop();
}
