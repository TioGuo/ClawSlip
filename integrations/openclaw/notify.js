import { execFile } from "node:child_process";
import { isAbsolute } from "node:path";

export function register(api) {
  const executable = api.pluginConfig?.executable || process.env.CLAWSLIP_EXE;
  if (!executable || !isAbsolute(executable)) {
    api.logger.warn("ClawSlip 需要配置 clawslip.exe 的绝对路径。");
    return;
  }
  api.on("agent_end", ({ success }) => {
    if (typeof success !== "boolean") return;
    const args = success
      ? ["send", "done", "本轮任务已完成，请查看结果。"]
      : ["send", "error", "本轮任务报错，请返回会话检查。"];
    execFile(executable, [...args, "--agent", "OpenClaw"],
      { windowsHide: true, timeout: 120000 }, (err, output) => {
        if (err) api.logger.warn("ClawSlip 发送失败，请检查设备，避免重复打印。");
        else if (output.includes('"preview"')) api.logger.info("ClawSlip 已保存预览。");
      });
  });
}
