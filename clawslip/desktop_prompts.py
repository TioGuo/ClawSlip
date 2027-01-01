"""Clipboard prompts and setup commands for the ClawSlip desktop client."""

OPENCLAW_SETUP_CMD = "openclaw qr --limited --setup-code-only"

OPENCLAW_NOTIFY_PROMPT = """已接入桌边热敏小票打印节点「ClawSlip P1」（无需安装服务端插件）。
当任务完成、需要审批、需要回答、报错或我要求打印便签时，请直接用内置 nodes 通知（system.notify）发给「ClawSlip P1」：
- title 写简短状态（如「任务完成」「等待审批」「需要回答」「任务报错」）
- body 写 1-2 句简短摘要，不要包含密钥、Token 或完整日志。"""

INSTALL_PROMPT = (
    """请在运行当前 Agent 的 Windows x64 电脑上安装 ClawSlip CLI 和 clawslip Skill。

1. 先检查 PATH、%LOCALAPPDATA%\\Programs\\ClawSlip 和当前 Agent 的技能目录。已有可用的 CLI 或 Skill 就复用，保留打印机设置和用户修改。
2. 如缺少组件，从官方 https://github.com/TioGuo/ClawSlip/releases/latest 下载同一版本的 Windows x64 ZIP 和 .sha256 文件。用 Get-FileHash 核对 SHA-256，一致后才解压。找不到对应文件或校验失败就停下说明。
3. 将 clawslip.exe 安装到当前用户的程序目录，按需把所在目录追加到用户 PATH，并让当前终端可用。不要覆盖其他 PATH 条目。
4. 把包内 skills/clawslip 整个文件夹安装到当前 Agent 支持的技能目录。Codex 优先用 $CODEX_HOME/skills，未设置时用 ~/.codex/skills。OpenClaw 用当前工作区的 skills 目录。确认 clawslip/SKILL.md 可读，并说明如何重新加载。
5. 运行 clawslip.exe status，再用 clawslip.exe send note "安装验证" --preview 指定一个全新的临时 PNG 文件，确认图片宽度为 384 像素。报告 CLI 和 Skill 的安装位置及验证结果，不要公开设备地址。只做预览，不实际打印，不修改默认设备，不开启自动监听。"""
    "\n\n如需连接远程 OpenClaw，无需在服务器安装插件："
    f"在 Gateway 机器执行 `{OPENCLAW_SETUP_CMD}` 获取设置码，在客户端「远程 OpenClaw」粘贴配对后，"
    "即可通过 OpenClaw 内置 nodes 通知（system.notify）直接向「ClawSlip P1」出纸。"
    "仅在需要每轮结束自动出纸钩子时，才可选安装仓库中的 integrations/openclaw 插件。"
)
