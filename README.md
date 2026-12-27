# ClawSlip · 小票蟹

用 Windows 电脑把 Agent 通知打印到喵喵机 Paperang P1。桌面端、CLI 和 Skill 共用同一台默认打印机。支持任务完成、审批、提问、报错和主动打印。

![ClawSlip 桌面端与 384 点小票预览](docs/desktop.png)

**硬件验证进度**　已实现 Windows USBPRINT 与经典蓝牙 RFCOMM，已做模拟设备测试。尚未在真实 P1 上验证两种连接的出纸效果。不同固件使用不同协议。项目由 youtiaostudio 开发，与设备厂商无关联。

## 开始使用

1. 在 [Releases](https://github.com/TioGuo/ClawSlip/releases/latest) 下载 Windows x64 便携 ZIP，完整解压，启动 `ClawSlip-Desktop.exe`。便携版不需要另装 Python。当前可执行文件未签名。
2. 默认仅预览。选事件、填写来源和内容，右侧显示小票，点「导出 PNG」可保存样张。
3. 装纸、开机，接 USB 数据线或在 Windows 设置中配对蓝牙。点「刷新」，选择匹配的 P1。先用 `a5` 点「测试连接」，旧固件可分别测试 `gen1`、`gen2`。测试连接不打印。
4. 连接成功后点「打印一张」。确认文字方向、清晰度和走纸，再点「保存为默认」供 CLI、Skill 和自动提醒使用。选回「仅预览」并保存可暂停后续实打。

## 从命令行调用

在解压目录打开 PowerShell。第一条发送示例只保存图片，后两条使用已保存的默认设备。

```powershell
.\clawslip.exe devices
.\clawslip.exe send question '请选择导出格式。' --agent Orca --preview sample.png
.\clawslip.exe send approval '请回到会话审批部署。' --agent OpenClaw
.\clawslip.exe send note '出门带上数据线。' --agent Orca
```

| 接入方式 | 能做什么 |
| --- | --- |
| [Skill](skills/clawslip/SKILL.md) 或 CLI | 由 Agent 指定五种事件和简短摘要。审批、回答保留在原会话 |
| Orca 工作区监听 | 自动通知本轮结束、等待处理。Orca 状态无法区分审批与提问，也无法证明任务成功 |
| [OpenClaw 扩展](integrations/openclaw/index.js) | 通过 agent_end 回调区分完成和失败。已验证回调逻辑，尚未在真实 OpenClaw 中加载 |

详见[设备与 Agent 接入指南](docs/setup.md)。同一事件只启用一种通知来源，以免重复出纸。

## 源码运行与校验

建议 Windows 11 x64、Python 3.12（含 Tk）和 Node.js 22 或更高版本。使用虚拟环境中的 Python。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt pyinstaller ruff
python -m clawslip.desktop
python -m clawslip --help
python -m unittest discover -s tests
node --test tests/openclaw.test.mjs
ruff check clawslip tests tools
python tools/build.py
```

便携包位于 `dist/`。项目使用 [MIT 许可](LICENSE)。协议资料与验证边界见[接入指南](docs/setup.md)。
