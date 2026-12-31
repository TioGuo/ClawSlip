---
name: clawslip
description: 使用 ClawSlip 给喵喵机 P1 打印简短小票（支持本机 Windows CLI 和远程 OpenClaw 打印节点）。用户要求主动打印，或已为当前任务打开完成、审批、提问、报错纸质提醒时使用。
---

## 入口选择

### 1. 远程 OpenClaw（优先）

当 OpenClaw 运行在远程服务器，用户的 Windows 电脑已通过设置码配对为 `ClawSlip P1` 打印节点时：

- **已安装 ClawSlip 插件**：直接调用 `clawslip_print` 工具，传入 `kind`、`message`、可选 `agent`（默认 `OpenClaw`）、`orientation`（`normal` / `reverse`）和 `preview`（`true` 仅生成预览）。
- **未安装插件但已配对节点**：通过 `node.invoke` 调用已在线 `ClawSlip P1` 节点的 `clawslip.status`（查看连接与方向）或 `clawslip.print`（参数与上相同）。需要 Gateway 的 `gateway.nodes.commands.allow` 放行 `clawslip.print` 和 `clawslip.status`。

### 2. 本机 Windows（Orca / Codex / 本机脚本）

在连接打印机的 Windows 本机调用 `clawslip.exe`。先用 `clawslip.exe status` 确认设置。找不到工具时说明需要将便携包目录加入 PATH。保留用户选择的设备、协议与预览模式。

```powershell
clawslip.exe send done '客户端已构建，测试全部通过。' --agent Orca
clawslip.exe send approval '准备部署到生产环境，请回到会话审批。' --agent OpenClaw
clawslip.exe send question '导出为 PDF 还是 PNG？' --agent Orca
clawslip.exe send error '构建失败，请检查 SDK 版本。' --agent OpenClaw
clawslip.exe send note '出门记得带上数据线。' --agent Orca
```

## 内容与安全规则

- 根据已授权的通知范围，每个事件最多发一张。启用了 Orca 监听或 OpenClaw `agent_end` 自动提醒时，跳过它们已覆盖的完成/报错通知，只主动发送审批、提问或便签。
- 把来源改成真实的 Agent 名称。用一两句话写明结果或下一步。避开密钥、验证码、个人资料、完整日志和会话原文。本机动态文本通过独立参数或 `clawslip.exe event` 的 UTF-8 JSON 标准输入传入，不拼接成可执行命令。
- 审批和提问仍须走原会话的交互流程。小票不授予权限，也不代表用户答复。
- 只看样张时传 `preview: true`（远程）或 `--preview preview.png`（本机）。返回 `preview` 表示仅保存图片，`sent` 表示设备已应答。失败或超时请提示用户查看机器和纸张，避免重复发送。
