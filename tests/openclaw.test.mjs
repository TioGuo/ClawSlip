import assert from "node:assert/strict";
import { test } from "node:test";
import { once } from "node:events";
import { EventEmitter } from "node:events";
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { register } from "../integrations/openclaw/notify.js";

test("agent_end invokes a local executable without transcript text", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "clawslip-"));
  const cwd = process.cwd();
  t.after(() => {
    process.chdir(cwd);
    rmSync(dir, {recursive: true, force: true});
  });
  process.chdir(dir);
  // Run Node as a stand-in for the CLI. Its first argument is a local script.
  writeFileSync("send", `require("fs").writeFileSync("args", JSON.stringify(process.argv.slice(2))); console.log('"preview"');`);
  let callback;
  const events = new EventEmitter();
  register({
    pluginConfig: {executable: process.execPath},
    logger: {warn: m => events.emit("error", Error(m)), info: () => events.emit("ready")},
    on(name, fn) { assert.equal(name, "agent_end"); callback = fn; },
  });
  for (const success of [true, false]) {
    const ready = once(events, "ready");
    callback({success, error:"sensitive", messages:["sensitive"]});
    await ready;
    const args = JSON.parse(readFileSync("args"));
    assert.equal(args[0], success ? "done" : "error");
    assert.equal(args.at(-1), "OpenClaw");
    assert.ok(!args.join("").includes("sensitive"));
  }
});
