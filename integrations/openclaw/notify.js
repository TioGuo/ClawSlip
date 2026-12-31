import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import { isAbsolute } from "node:path";

export const NODE_COMMANDS = ["clawslip.print", "clawslip.status"];
const VALID_KINDS = new Set(["done", "approval", "question", "error", "note", "waiting"]);
const VALID_ORIENTATIONS = new Set(["normal", "reverse"]);

class NodeTransportError extends Error {
  constructor(stage, cause) {
    const raw = cause instanceof Error ? cause.message : String(cause);
    const message =
      raw
        .replace(/(token|authorization|secret|password)(\s*[=:]\s*)[^\s,;]+/gi, "$1$2[redacted]")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 240) || "unknown error";
    super(`ClawSlip ${stage} failed: ${message}`);
    this.name = "NodeTransportError";
    this.diagnostic = {
      transport: "node",
      stage,
      code: "NODE_REQUEST_FAILED",
      message,
    };
  }
}

function execLocal(executable, payload) {
  return new Promise((resolve, reject) => {
    const args = ["send", payload.kind, payload.message, "--agent", payload.agent || "OpenClaw"];
    if (payload.orientation) {
      args.push("--orientation", payload.orientation);
    }
    execFile(executable, args, { windowsHide: true, timeout: 120000 }, (err, output) => {
      if (err) {
        reject(err);
        return;
      }
      const trimmed = String(output || "").trim();
      try {
        resolve(JSON.parse(trimmed));
      } catch {
        resolve({ status: trimmed.includes('"preview"') ? "preview" : "sent" });
      }
    });
  });
}

function matchPrintNode(nodes, preferredNodeId) {
  const connected = (Array.isArray(nodes) ? nodes : []).filter(
    (node) =>
      node &&
      node.connected === true &&
      ((Array.isArray(node.commands) && node.commands.includes("clawslip.print")) ||
        (Array.isArray(node.caps) && node.caps.includes("clawslip")))
  );
  if (preferredNodeId) {
    const target = preferredNodeId.trim();
    return (
      connected.find((node) => node.nodeId === target || node.displayName === target) || null
    );
  }
  return connected[0] || null;
}

function decodeInvokePayload(result) {
  if (!result || typeof result !== "object") return { status: "sent" };
  if (result.payload && typeof result.payload === "object") return result.payload;
  if (typeof result.payloadJSON === "string" && result.payloadJSON.trim()) {
    try {
      return JSON.parse(result.payloadJSON);
    } catch {
      return { status: "sent" };
    }
  }
  return result;
}

async function sendViaNode(api, payload, preferredNodeId) {
  const gateway = api.runtime?.gateway;
  if (!gateway || typeof gateway.request !== "function") {
    return null;
  }
  if (typeof gateway.isAvailable === "function") {
    let available;
    try {
      available = await gateway.isAvailable();
    } catch (err) {
      throw new NodeTransportError("gateway availability", err);
    }
    if (!available) return null;
  }
  let listed;
  try {
    listed = await gateway.request("node.list", {}, {
      scopes: ["operator.read"],
      timeoutMs: 10000,
    });
  } catch (err) {
    throw new NodeTransportError("node.list", err);
  }
  if (listed && listed.ok === false) {
    const message = listed.error?.message || "Gateway rejected node.list";
    throw new NodeTransportError("node.list", new Error(message));
  }
  const node = matchPrintNode(listed?.nodes, preferredNodeId);
  if (!node) return null;

  const invokeParams = {
    nodeId: node.nodeId,
    command: "clawslip.print",
    params: {
      kind: payload.kind,
      message: payload.message,
      agent: payload.agent || "OpenClaw",
      ...(payload.orientation ? { orientation: payload.orientation } : {}),
      ...(payload.preview ? { preview: true } : {}),
    },
    timeoutMs: 120000,
    idempotencyKey: randomUUID(),
  };
  let res;
  try {
    res = await gateway.request("node.invoke", invokeParams, {
      scopes: ["operator.write"],
      timeoutMs: 125000,
    });
  } catch (err) {
    throw new NodeTransportError("node.invoke", err);
  }
  if (res && res.ok === false) {
    const message = res.error?.message || "Gateway rejected node.invoke";
    throw new NodeTransportError("node.invoke", new Error(message));
  }
  return {
    transport: "node",
    nodeId: node.nodeId,
    displayName: node.displayName || "ClawSlip P1",
    ...decodeInvokePayload(res),
  };
}

async function deliverSlip(api, cfg, payload) {
  const mode = cfg.mode || "auto";
  const executable = cfg.executable || process.env.CLAWSLIP_EXE;
  const hasLocal = Boolean(executable && isAbsolute(executable));
  let fallback;

  if (mode !== "local") {
    let remote;
    try {
      remote = await sendViaNode(api, payload, cfg.nodeId);
    } catch (err) {
      if (mode === "node") throw err;
      if (!(err instanceof NodeTransportError)) throw err;
      fallback = err.diagnostic;
    }
    if (remote) return remote;
    if (mode === "node") {
      throw new Error("未找到在线的 ClawSlip 打印节点，请在电脑端打开 ClawSlip 并连接节点。");
    }
  }
  if (hasLocal) {
    const local = await execLocal(executable, payload);
    return { transport: "local", ...local, ...(fallback ? { fallback } : {}) };
  }
  if (fallback) {
    const error = new Error("ClawSlip Gateway unavailable and no local executable is configured");
    error.code = "LOCAL_FALLBACK_UNAVAILABLE";
    error.diagnostic = fallback;
    throw error;
  }
  return null;
}

function validatePrintInput(raw) {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("参数必须是 JSON 对象");
  }
  const kind = typeof raw.kind === "string" ? raw.kind.trim() : "";
  if (!VALID_KINDS.has(kind)) {
    throw new Error(`kind 必须为 ${[...VALID_KINDS].join(" / ")}`);
  }
  const message = typeof raw.message === "string" ? raw.message.trim() : "";
  if (!message || message.length > 500) {
    throw new Error("message 不能为空且不超过 500 字符");
  }
  const agent =
    typeof raw.agent === "string" && raw.agent.trim() ? raw.agent.trim().slice(0, 64) : "OpenClaw";
  const orientation =
    typeof raw.orientation === "string" && raw.orientation.trim()
      ? raw.orientation.trim()
      : undefined;
  if (orientation && !VALID_ORIENTATIONS.has(orientation)) {
    throw new Error("orientation 必须为 normal 或 reverse");
  }
  return {
    kind,
    message,
    agent,
    ...(orientation ? { orientation } : {}),
    ...(raw.preview === true ? { preview: true } : {}),
  };
}

export function register(api) {
  const cfg = api.pluginConfig || {};
  const mode = cfg.mode || "auto";
  const executable = cfg.executable || process.env.CLAWSLIP_EXE;
  const hasLocal = Boolean(executable && isAbsolute(executable));
  const hasGateway = typeof api.runtime?.gateway?.request === "function";

  if (typeof api.registerNodeInvokePolicy === "function") {
    api.registerNodeInvokePolicy({
      commands: [...NODE_COMMANDS],
      defaultPlatforms: ["windows", "unknown"],
      handle: async (ctx) => ctx.invokeNode(),
    });
  }

  if (typeof api.registerTool === "function") {
    api.registerTool({
      name: "clawslip_print",
      label: "ClawSlip Print",
      description:
        "Print a short Paperang P1 thermal slip on the user's connected Windows computer (done, approval, question, waiting, error, note).",
      parameters: {
        type: "object",
        additionalProperties: false,
        required: ["kind", "message"],
        properties: {
          kind: {
            type: "string",
            enum: ["done", "approval", "question", "waiting", "error", "note"],
            description: "Slip category.",
          },
          message: {
            type: "string",
            minLength: 1,
            maxLength: 500,
            description: "Short 1-2 sentence summary (no secrets or full transcripts).",
          },
          agent: {
            type: "string",
            maxLength: 64,
            description: "Display source label on the slip (defaults to OpenClaw).",
          },
          orientation: {
            type: "string",
            enum: ["normal", "reverse"],
            description: "Optional one-off print orientation override.",
          },
          preview: {
            type: "boolean",
            description: "Set true to generate a PNG preview without printing paper.",
          },
        },
      },
      async execute(_toolCallId, params) {
        const payload = validatePrintInput(params);
        const result = await deliverSlip(api, cfg, payload);
        if (!result) {
          throw new Error(
            "未找到在线的 ClawSlip 打印节点或本机 CLI。请在连接喵喵机的电脑上打开 ClawSlip 并点击「连接节点」。"
          );
        }
        return {
          content: [{ type: "text", text: JSON.stringify(result) }],
          details: result,
        };
      },
    });
  }

  if (mode === "local" && !hasLocal) {
    api.logger.warn("ClawSlip 本地模式需要配置 clawslip.exe 的绝对路径。");
    return;
  }
  if (!hasGateway && !hasLocal) {
    api.logger.warn("ClawSlip 需要配置 clawslip.exe 的绝对路径，或在支持 Node 的 Gateway 中运行。");
    return;
  }

  if (cfg.autoNotify === false) return;

  api.on("agent_end", async ({ success }) => {
    if (typeof success !== "boolean") return;
    const payload = success
      ? { kind: "done", message: "本轮任务已完成，请查看结果。", agent: "OpenClaw" }
      : { kind: "error", message: "本轮任务报错，请返回会话检查。", agent: "OpenClaw" };
    try {
      const result = await deliverSlip(api, cfg, payload);
      if (!result) {
        api.logger.info("ClawSlip 当前没有在线打印节点，跳过自动小票。");
      } else if (result.fallback) {
        api.logger.info(
          `ClawSlip remote delivery failed, used local fallback: ${JSON.stringify(result.fallback)}`
        );
      } else if (result.status === "preview") {
        api.logger.info("ClawSlip 已保存预览。");
      } else {
        api.logger.info("ClawSlip 已发送小票。");
      }
    } catch (err) {
      api.logger.warn(
        `ClawSlip 发送失败（${err instanceof Error ? err.message : String(err)}），请检查设备，避免重复打印。`
      );
    }
  });
}
