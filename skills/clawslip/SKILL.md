---
name: clawslip
description: 使用 ClawSlip 给喵喵机 P1 打印简短小票。用户要求主动打印，或已为当前任务打开完成、审批、提问、报错纸质提醒时使用。
---

在连接打印机的 Windows 本机调用 `clawslip.exe`。先用 `clawslip.exe status` 确认设置。找不到工具时说明需要将便携包目录加入 PATH。保留用户选择的设备、协议与预览模式。

根据已授权的通知范围，每个事件最多发一张。启用了 Orca 监听或 OpenClaw 结束回调时，跳过它们已覆盖的通知。把来源改成真实的 Agent 名称。

```powershell
clawslip.exe send done '客户端已构建，测试全部通过。' --agent Orca
clawslip.exe send approval '准备部署到生产环境，请回到会话审批。' --agent OpenClaw
clawslip.exe send question '导出为 PDF 还是 PNG？' --agent Orca
clawslip.exe send error '构建失败，请检查 SDK 版本。' --agent OpenClaw
clawslip.exe send note '出门记得带上数据线。' --agent Orca
```

- 用一两句话写明结果或下一步。避开密钥、验证码、个人资料、完整日志和会话原文。动态文本通过独立参数或 `clawslip.exe event` 的 UTF-8 JSON 标准输入传入，不拼接成可执行命令。
- 审批和提问仍须走原会话的交互流程。小票不授予权限，也不代表用户答复。
- 只看样张时加 `--preview preview.png`。返回 `preview` 表示仅保存图片，`sent` 表示设备已应答。失败或超时请提示用户查看机器和纸张，避免重复发送。
