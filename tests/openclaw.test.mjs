import assert from "node:assert/strict";
import { test } from "node:test";
import { once, EventEmitter } from "node:events";
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { register, NODE_COMMANDS } from "../integrations/openclaw/notify.js";

test("agent_end invokes a local executable without transcript text", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "clawslip-"));
  const cwd = process.cwd();
  t.after(() => {
    process.chdir(cwd);
    rmSync(dir, { recursive: true, force: true });
  });
  process.chdir(dir);
  writeFileSync(
    "send",
    `require("fs").writeFileSync("args", JSON.stringify(process.argv.slice(2))); console.log(JSON.stringify({status:"preview"}));`
  );
  let callback;
  const events = new EventEmitter();
  register({
    pluginConfig: { executable: process.execPath },
    logger: {
      warn: (m) => events.emit("error", Error(m)),
      info: () => events.emit("ready"),
    },
    on(name, fn) {
      assert.equal(name, "agent_end");
      callback = fn;
    },
  });
  for (const success of [true, false]) {
    const ready = once(events, "ready");
    await callback({ success, error: "sensitive", messages: ["sensitive"] });
    await ready;
    const args = JSON.parse(readFileSync("args", "utf8"));
    assert.equal(args[0], success ? "done" : "error");
    assert.equal(args.at(-1), "OpenClaw");
    assert.ok(!args.join("").includes("sensitive"));
  }
});

test("remote node mode registers policy, tool, and invokes connected ClawSlip node", async () => {
  const calls = [];
  let policy = null;
  let tool = null;
  let agentEnd = null;
  const infos = [];

  const api = {
    pluginConfig: { mode: "auto" },
    logger: {
      info: (m) => infos.push(m),
      warn: (m) => {
        throw new Error(`unexpected warn: ${m}`);
      },
    },
    runtime: {
      gateway: {
        async isAvailable() {
          return true;
        },
        async request(method, params, opts) {
          calls.push({ method, params, opts });
          if (method === "node.list") {
            return {
              nodes: [
                {
                  nodeId: "other-node",
                  displayName: "Phone",
                  connected: true,
                  commands: ["camera.list"],
                },
                {
                  nodeId: "clawslip-node-1",
                  displayName: "ClawSlip P1",
                  connected: true,
                  caps: ["clawslip"],
                  commands: ["clawslip.print", "clawslip.status"],
                },
              ],
            };
          }
          if (method === "node.invoke") {
            return {
              ok: true,
              nodeId: params.nodeId,
              command: params.command,
              payload: { status: "preview", kind: params.params.kind },
            };
          }
          throw new Error(`unexpected method ${method}`);
        },
      },
    },
    registerNodeInvokePolicy(p) {
      policy = p;
    },
    registerTool(t) {
      tool = t;
    },
    on(name, fn) {
      if (name === "agent_end") agentEnd = fn;
    },
  };

  register(api);
  assert.ok(policy);
  assert.deepEqual(policy.commands, NODE_COMMANDS);
  assert.ok(tool);
  assert.equal(tool.name, "clawslip_print");
  assert.ok(tool.parameters.properties.kind.enum.includes("waiting"));
  assert.ok(agentEnd);

  // Active print via tool
  const toolRes = await tool.execute("call-1", {
    kind: "approval",
    message: "准备发布 v0.4.0，请回会话审批。",
    preview: true,
  });
  assert.equal(toolRes.details.transport, "node");
  assert.equal(toolRes.details.nodeId, "clawslip-node-1");
  assert.equal(toolRes.details.status, "preview");

  // Automatic agent_end notification does not leak sensitive messages/errors
  await agentEnd({ success: false, error: "secret-stack", messages: ["secret-chat"] });
  const invokes = calls.filter((c) => c.method === "node.invoke");
  assert.equal(invokes.length, 2);
  assert.equal(invokes[1].params.command, "clawslip.print");
  assert.equal(invokes[1].params.params.kind, "error");
  assert.ok(!JSON.stringify(invokes[1].params).includes("secret"));
  assert.ok(infos.some((m) => m.includes("预览")));
});

test("remote node mode skips cleanly when no ClawSlip node is online", async () => {
  const infos = [];
  let agentEnd = null;
  let tool = null;

  register({
    pluginConfig: {},
    logger: { info: (m) => infos.push(m), warn: () => {} },
    runtime: {
      gateway: {
        async isAvailable() {
          return true;
        },
        async request(method) {
          if (method === "node.list") return { nodes: [] };
          throw new Error("should not invoke");
        },
      },
    },
    registerTool(t) {
      tool = t;
    },
    on(_name, fn) {
      agentEnd = fn;
    },
  });

  await agentEnd({ success: true });
  assert.ok(infos.some((m) => m.includes("跳过")));
  await assert.rejects(
    () => tool.execute("c1", { kind: "note", message: "hi" }),
    /未找到在线的 ClawSlip 打印节点/
  );
});

test("auto mode falls back locally with structured node.list diagnostics", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "clawslip-fallback-"));
  const cwd = process.cwd();
  t.after(() => {
    process.chdir(cwd);
    rmSync(dir, { recursive: true, force: true });
  });
  process.chdir(dir);
  writeFileSync(
    "send",
    `console.log(JSON.stringify({status:"preview"}));`
  );
  let tool;
  const infos = [];
  register({
    pluginConfig: { mode: "auto", executable: process.execPath },
    logger: { info: (m) => infos.push(m), warn: () => {} },
    runtime: {
      gateway: {
        async isAvailable() {
          return true;
        },
        async request() {
          return { ok: false, error: { message: "timeout token=secret-token" } };
        },
      },
    },
    registerTool(t) {
      tool = t;
    },
    on() {},
  });

  const result = await tool.execute("fallback-1", {
    kind: "note",
    message: "local fallback",
    preview: true,
  });
  assert.equal(result.details.transport, "local");
  assert.equal(result.details.fallback.stage, "node.list");
  assert.equal(result.details.fallback.code, "NODE_REQUEST_FAILED");
  assert.ok(!JSON.stringify(result.details).includes("secret-token"));
  assert.ok(infos.length === 0);
});

test("auto mode falls back locally with node.invoke diagnostics", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "clawslip-fallback-"));
  const cwd = process.cwd();
  t.after(() => {
    process.chdir(cwd);
    rmSync(dir, { recursive: true, force: true });
  });
  process.chdir(dir);
  writeFileSync("send", `console.log(JSON.stringify({status:"sent"}));`);
  let tool;
  register({
    pluginConfig: { mode: "auto", executable: process.execPath },
    logger: { info: () => {}, warn: () => {} },
    runtime: {
      gateway: {
        async isAvailable() {
          return true;
        },
        async request(method) {
          if (method === "node.list") {
            return {
              nodes: [
                {
                  nodeId: "clawslip-node-1",
                  connected: true,
                  commands: ["clawslip.print"],
                },
              ],
            };
          }
          return { ok: false, error: { message: "node invoke timeout" } };
        },
      },
    },
    registerTool(t) {
      tool = t;
    },
    on() {},
  });

  const result = await tool.execute("fallback-2", {
    kind: "note",
    message: "invoke fallback",
  });
  assert.equal(result.details.transport, "local");
  assert.equal(result.details.fallback.stage, "node.invoke");
});
