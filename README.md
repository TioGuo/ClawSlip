<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/clawslip/svg/clawslip-horizontal-reverse.svg">
    <img src="assets/brand/clawslip/svg/clawslip-horizontal.svg" width="410" alt="ClawSlip · 小票蟹">
  </picture>
</p>

<h3 align="center">One reply, one little slip. · 每次回复，一张小票。</h3>

<p align="center">让 Orca、OpenClaw 和你的脚本通过电脑，把任务提醒送到桌边的喵喵机。</p>

<p align="center">
  <a href="https://github.com/TioGuo/ClawSlip/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/TioGuo/ClawSlip?style=flat-square&amp;color=FF493E&amp;label=ClawSlip"></a>
  <img alt="Windows x64" src="https://img.shields.io/badge/Windows-x64-3578CE?style=flat-square">
  <img alt="Paperang P1" src="https://img.shields.io/badge/Paperang-P1-0A2038?style=flat-square">
  <img alt="USB 与蓝牙" src="https://img.shields.io/badge/USB-Bluetooth-2865BC?style=flat-square&amp;logo=bluetooth&amp;logoColor=white">
  <a href="LICENSE"><img alt="MIT 许可" src="https://img.shields.io/badge/License-MIT-2EA44F?style=flat-square"></a>
</p>

<p align="center">
  <a href="https://github.com/TioGuo/ClawSlip/releases/latest"><strong>下载 Windows 版</strong></a>　·　<a href="#第一张小票">快速上手</a>　·　<a href="#接入-agent">接入 Agent</a>　·　<a href="docs/setup.md">使用指南</a>　·　<a href="#从源码运行">开发</a>　·　<a href="#赞助支持">赞助支持</a>
</p>

![用 ClawSlip 排版的三张数字样票，依次为提问、审批和任务完成](docs/slips.png)

离开屏幕去倒杯水，回来时，一张小票告诉你构建已经完成。遇到需要确认的操作，Agent 也可以打出一句问题，等你回到原会话处理。

## 第一张小票

从 [GitHub Releases](https://github.com/TioGuo/ClawSlip/releases/latest) 下载 Windows x64 便携包，完整解压，双击 **ClawSlip-Desktop.exe**。无需安装 Python。可执行文件暂未签名。

1. **找到打印机**　装好热敏纸并开机。用蓝牙时点「扫描蓝牙」，用 USB 数据线时点「刷新」。从列表选中自己的 Paperang。
2. **连接**　保留「自动识别」，点「连接」。程序只做协议握手。连接成功后，协议栏会显示识别结果。
3. **选方向**　面向自己摆放时可用「正向」。打印机反着放时点「反向 180°」，抬头、正文和时间一起旋转。右侧预览即时更新并自动保存，下一条消息立即生效。
4. **试印并保存**　点「打印一张」。位置合适后，点「保存为默认」，CLI 和 Agent 就会沿用当前设备、协议和方向。

![桌面端的蓝牙扫描、协议选择、方向切换与小票预览](docs/desktop.png)

<sub>上图为客户端截图，蓝牙地址和工作区数量为示例。顶部三张小票是程序渲染的数字样张。</sub>

> [!TIP]
> 没有打印机也能用。首次启动默认「仅预览」，点「导出 PNG」就能查看 384 点宽的黑白小票。随时可以选回「仅预览」并保存，暂停后续实打。

## 接入 Agent

**让 AI 帮你安装**　点窗口顶部的「复制安装提示词」，把内容粘贴给这台 Windows 电脑上的 Agent。提示词引导它检查现有安装、校验官方便携包、配置 CLI 和 Skill，并用 PNG 验证。复制按钮只写入剪贴板。

**在后台等小票**　下方默认选择「自动识别全部本机工作区」。点「开始监听」后，ClawSlip 会跟随本机 Orca 会话的变化更新工作区数量。只关心一个项目时，可改选「选择单个工作区…」。

点「后台运行」或右上角 × 收到系统托盘，监听继续。单击托盘图标或再次打开快捷方式即可恢复窗口。右键可停止监听、切换开机自启或退出程序。窗口顶部提供可选的「开机自启」开关（默认关闭，开启后登录 Windows 时静默启动到系统托盘）与「关于」入口（启动时静默检查 GitHub 新版本提醒，并内置赞助收款码）。

| 入口 | 适合的场景 | 触发方式 |
| --- | --- | --- |
| [ClawSlip Skill](skills/clawslip/SKILL.md) | 任务完成、审批、提问、报错、主动打印 | Agent 写一两句摘要，调用本机 CLI |
| [Orca 工作区](docs/setup.md#orca) | 一轮结束或等待人工处理 | 默认打开即监听全部本机工作区，可关闭「打开时监听」或改选单个目录 |
| [OpenClaw 远程节点](docs/setup.md#openclaw) | 远程完成、审批、提问与报错 | 配对为远程 Node 后直接用原生 `system.notify` 出纸，无需装服务端插件；可选装扩展启用每轮自动出纸 |
| [CLI 与 JSON](docs/setup.md#cli-契约) | 自己的脚本和自动化 | 调用 `send` 或通过标准输入调用 `event` |

Orca 的等待状态无法区分审批和提问，结束状态也不保证任务成功。要打印具体原因，可让 Agent 主动上报。每类事件选一个来源，避免重复出纸。审批和回答始终在原会话完成。远程 OpenClaw 通过出站 WebSocket 连接这台 Windows 电脑，不需要把打印机或监听端口暴露到公网。客户端默认打开「打开时监听」，也会自动握手已保存的 USB 或蓝牙打印机，不会因为自动连接而出纸。

### 在 PowerShell 里试一试

在解压目录执行以下命令。第一条扫描设备，第二条只生成反向样张，第三条使用已保存的默认设置。

```powershell
.\clawslip.exe scan
.\clawslip.exe send question '选 PDF 还是 PNG？' --agent Orca --orientation reverse --preview sample.png
.\clawslip.exe send note '出门记得带数据线。' --agent OpenClaw
```

也可以运行 `.\clawslip.exe connect 设备ID --save`，把「设备ID」替换成扫描结果中的完整标识。只有连接成功才会保存。详见[命令、配置和故障排查](docs/setup.md)。

## 实机记录

| 项目 | 验证范围 |
| --- | --- |
| Paperang P1L · 经典蓝牙 | Windows 主动发现未配对设备，Gen2 直连并完成正向与反向中文实印。尾部走纸调至 192 点，约 24 毫米 |
| Paperang P1L · USB | 系统 USBPRINT 驱动握手成功，已读取型号、设备状态和蓝牙地址。尚未通过 USB 试印 |
| 打印方向 | 正向与反向均已实印验证。缺少系统微软雅黑时自动回退至随包内置的文泉驿微米黑（Apache-2.0） |
| Agent 宿主 | Orca 主会话自动监听已实测；远程 OpenClaw 零插件原生 `system.notify` 已在真实 Gateway 与 P1L 实机出纸验证 |

其他固件的兼容性请以实际连接为准。ClawSlip 是独立开发的开源项目，与设备厂商无关联。

## 从源码运行

<details>
<summary>Windows x64 · Python 3.12（含 Tk）· Node.js 22+</summary>

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m clawslip.desktop
python -m clawslip --help
python -m unittest discover -s tests
node --test tests/openclaw.test.mjs
ruff check clawslip tests tools
python tools/build.py
```

便携包位于 `dist/`。运行时锁文件和未修复公告说明见 [依赖策略](docs/dependencies.md)。开发与发布流程见 [AGENTS.md](AGENTS.md)。

</details>

## 赞助支持

如果 ClawSlip 帮你的桌边喵喵机派上了用场，欢迎请作者喝杯咖啡、添卷热敏纸，支持项目持续维护。

<table>
  <tr>
    <td align="center">
      <img src="docs/sponsor/alipay.png" width="200" alt="支付宝赞助"><br>
      <sub><strong>支付宝</strong></sub>
    </td>
    <td align="center">
      <img src="docs/sponsor/wechat.png" width="200" alt="微信赞赏码"><br>
      <sub><strong>微信赞赏</strong></sub>
    </td>
  </tr>
</table>

---

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/youtiaostudio/youtiaostudio-dark-bg.svg">
    <img alt="youtiaostudio" src="assets/brand/youtiaostudio/youtiaostudio.svg" width="154">
  </picture><br>
  <sub>ClawSlip · 小票蟹　/　<a href="LICENSE">MIT License</a></sub>
</p>


## Orca monitoring scope

Automatic monitoring follows primary local sessions, including both normal project workspaces and Bots main chats (`botHome: true`). Child worktrees, Bot-dispatched sub-task worktrees, and child or subagent panes are ignored. Turns manually interrupted in Orca (`interrupted: true` / `outcome: cancellation`) do not print a completion slip; failed turns print an error slip. A completed or waiting session keeps monitoring active. The client labels a manual pause separately from a send failure that stops monitoring.
