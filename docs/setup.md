# 设备与 Agent 接入指南

[返回首页](../README.md)　·　[命令速查](#cli-契约)　·　[Skill](#skill)　·　[Orca](#orca)　·　[OpenClaw](#openclaw)

## 设备

USB 使用系统 usbprint.sys 双向接口，筛选 VID 4348、PID 5584。该标识也可能用于其他设备，请核对实物。用能传数据的线连接，保留系统驱动。更换 USB 口后若设备 ID 改变，重新选择并保存。

**蓝牙**使用经典 RFCOMM 通道 1。先断开手机 App，点「扫描蓝牙」主动搜索约 7 秒。列表会合并 USB、蓝牙缓存和按名称匹配的搜索结果。缓存设备可能已离线。未配对的 P1L 可以尝试直接连接，若系统要求配对，请在 Windows 设置中完成后重试。也可以在设备框输入 `bt:` 加十二位十六进制蓝牙地址，不含分隔符。程序不使用 BLE 打印。

**连接**时，自动识别先试 Gen2 握手，未得到有效应答时关闭后重新连接并尝试 A5 查询。Gen1 可手动选择。连接成功后会释放设备，下次打印时重新连接。单击「保存为默认」才会更新其他入口的设置。

**打印方向**在预览右上角切换，点击后立即保存并对下一条消息（桌面、CLI、Orca 与远程 OpenClaw）生效。正向为默认值，反向会把整张票旋转 180°，适合从出纸口另一侧阅读。两种方向都会在打印完毕后走纸 192 点，约 24 毫米，方便撕取。走纸空白不计入 PNG。

> [!WARNING]
> 如果连接超时，请检查开机状态、数据线、配对和手机 App 占用。A5 打印前会检查纸仓盖和热敏纸。发送中断时可能已有部分内容出纸，程序不会自动重打。切换连接方式前先查看实际出纸情况。

## CLI 契约

命令以 `clawslip.exe` 开头，源码方式替换为 `python -m clawslip`。在 PowerShell 当前目录使用 `.\clawslip.exe`。

| 参数 | 用途 |
| --- | --- |
| `devices` | 快速读取 USB 和蓝牙缓存 |
| `scan` | 主动搜索经典蓝牙设备，合并 USB 与缓存，显示匹配项及配对状态 |
| `connect DEVICE [--protocol auto] [--save]` | 检测指定设备，也可手选 gen1、gen2 或 a5。添加 --save 才会在连接成功后保存默认设备 |
| `status` | 读取默认配置，不探测设备 |
| `config DEVICE --protocol a5` | 保存列表中的 ID 或蓝牙地址，协议也可为 gen1、gen2 |
| `config preview` | 恢复仅预览 |
| `probe` | 使用默认设备测试连接 |
| `send KIND MESSAGE --agent NAME` | 一条事件。kind 取 done、approval、question、error、note 或通用 waiting |
| `event` | 从标准输入读取单个不超过 8 KiB 的 UTF-8 JSON 对象，读到 EOF |
| `watch-orca FOLDER` | 监听指定工作区，按 Ctrl+C 结束。省略目录则用当前目录 |
| `watch-orca --auto` | 自动识别全部本机 Orca 工作区，不能同时指定目录 |

`config`、`send` 和 `event` 支持 `--orientation normal` 或 `--orientation reverse`。前者为正向，后者旋转 180°。通过 config 保存方向，send 和 event 只覆盖当次方向。切换设备时会保留原方向，旧配置默认正向。

```powershell
# 将下方示例 ID 换成 scan 返回的实际设备 ID
.\clawslip.exe connect bt:001122334455 --save
.\clawslip.exe status
# 已确认使用 Gen2 时，可同时保存设备、协议和反向设置
.\clawslip.exe config bt:001122334455 --protocol gen2 --orientation reverse
```

`send`、`event` 都可添加 `--preview FILE.png` 强制仅保存图片，覆盖同名文件。来源最多 64 字符，正文最多 500 字符，合并空白并按图片宽度折行，超过五行显示省略号。

```json
{"kind":"error","message":"构建失败，请检查 SDK 版本。","agent":"OpenClaw"}
```

事件只能指定上述字段，其中 agent 可省略。传动态内容优先用 JSON 标准输入，避免命令行留存原文。禁止把密钥、个人隐私和完整日志写到小票。

发送结果为 UTF-8 JSON。preview 表示已写入图片，connected 表示已建立协议连接，sent 表示发送流程已收到设备应答，实际出纸请看机器。操作错误返回 error 和退出码 1，参数格式错误返回 2。

配置存放在 `%LOCALAPPDATA%\ClawSlip\config.json`。默认预览会覆盖同目录的 latest.png，文件会保留在本机。可用环境变量 `CLAWSLIP_HOME` 切换目录。没有网络打印服务和离线重发队列。桌面手动打印使用当前选择，其他入口读取已保存配置。同一 Windows 会话中的发送使用互斥锁串行执行。

## Skill

在客户端顶部点 **复制安装提示词**，将内容粘贴给能在本机执行安装的 Agent。提示词要求优先复用已安装组件，缺少文件时从 [GitHub Releases](https://github.com/TioGuo/ClawSlip/releases/latest) 下载同版本 Windows ZIP 和 SHA-256 校验文件，校验通过再安装。最后用一张临时 PNG 验证。复制操作不会发送消息、改动设置或打印。

把便携包所在目录加入运行 Agent 的进程 PATH。用 `clawslip.exe status` 确认 Agent 可访问。将整个 `skills/clawslip` 文件夹复制到宿主扫描的技能目录，例如 Codex 的 `~/.codex/skills/clawslip` 或 OpenClaw 工作区的 `skills/clawslip`。重新加载技能或开启新会话。

在任务指令里说明「用 ClawSlip 在需要审批、提问和报错时各打印一次简短摘要，任务完成时再打一张」。Skill 由 Agent 调用，无法拦截宿主在 Agent 暂停后才触发的审批弹窗。接入原生事件时，可让宿主通过 event 传入明确的 kind。纸质提醒不会改变审批状态。

## Orca

确保 Orca 已运行，本机可通过 ORCA_CLI_COMMAND 或 PATH 找到 orca.exe。先确认已保存的默认设备和方向。首次使用保持仅预览，自动提醒写入 latest.png。

| 监听范围 | 桌面端 | 命令行 |
| --- | --- | --- |
| 全部本机工作区 | 保持「自动识别全部本机工作区」，点「开始监听」 | `clawslip.exe watch-orca --auto` |
| 单个目录 | 选「选择单个工作区…」，选定目录后开始监听 | `clawslip.exe watch-orca "项目目录"` |

自动模式按本地会话所属的工作区计数，包含仍被 Orca 列出的已结束会话。没有可识别会话的空工作区、远程主机和缺少身份信息的会话不计入。客户端默认打开「打开时监听」，切换项目时无需重新选择目录。取消这个开关只影响下次启动，当前监听不会被强制停止。点击「停止监听」属于手动暂停，界面会明确显示「已手动暂停」。会话进入 done 或 waiting 后，界面会显示对应的会话事件和小票处理结果。要缩小范围，先停止监听再选择单个目录。避免同时运行桌面和命令行监听。

如果已经保存 USB 或蓝牙打印机，客户端启动时会自动做一次协议握手，状态显示「正在自动连接已保存的打印机」。握手只读取设备应答，不会打印测试纸。连接失败不会阻止 Orca 监听，检查设备后可点击「连接」重试。

### 后台运行

点「后台运行」或关闭窗口后，程序保留在 Windows 通知区域，已启用的监听继续工作。单击图标或再次打开快捷方式恢复窗口。右键可开始或停止监听、切换「开机自启」，选「退出 ClawSlip」可完全关闭。托盘不可用时程序会提示，关闭窗口将退出。程序默认不启用开机自启；在窗口顶部或托盘右键打开「开机自启」后，会写入当前用户的 Windows 启动项（`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`），下次登录时以 `--background` 静默启动到托盘，关闭开关即清理启动项。点顶部「关于」可查看当前版本、手动检查 GitHub Releases 更新提醒与赞助收款码（启动时也会在后台静默检查一次更新，只提醒不自动下载）。

桌面端在 Orca 查询失败时每 15 秒重试。打印或保存预览失败时停止监听，托盘提示会更新。检查设备和设置后可重新开始。停止监听时，已开始的打印任务仍可能完成。

每隔约 5 秒查询一次本地 agent list 与 worktree ps。首次见到会话时只记录状态；后续正常完成打印本轮结束，报错打印本轮报错，在 Orca 中手动中断/取消的轮次不打印完成小票；进入 blocked 或 waiting 打印等待处理。小票使用项目或工作区名，不包含会话正文。两次查询间的短暂状态可能漏报。断开后恢复时根据上次和当前状态判断，不重放中间事件。若需明确区分审批与提问，使用 Skill 或事件接口取代轮询。

## OpenClaw

Windows 客户端可以把当前电脑注册为 `ClawSlip P1` 远程 Node，让 OpenClaw Gateway 通过出站 WebSocket 直接出纸，不需要把打印机或监听端口暴露到公网。

### 推荐方式：零插件接入（原生 `system.notify`）

无需在 OpenClaw 服务器安装插件、修改配置或重启 Gateway：

1. 在 Gateway 所在机器运行 `openclaw qr --limited --setup-code-only` 获取设置码（客户端「远程 OpenClaw」内提供「复制获取命令」按钮）。
2. 在客户端「远程 OpenClaw」粘贴设置码，点「配对并连接」。若 Gateway 要求人工批准设备，先批准设备，再点「连接节点」。客户端使用 Windows DPAPI 加密保存设备私钥与 device token，配置文件不保留明文凭据。
3. 配对在线后，直接让 OpenClaw 通过内置 `nodes` 通知（`system.notify`）发给 `ClawSlip P1` 即可打印小票（也可点「复制通知规则」把简短约束粘贴给 Agent）。标题会自动映射为 `done` / `approval` / `question` / `waiting` / `error` / `note`，超长文本自动截断为 500 字符。

### 可选方式：安装服务端插件（每轮结束自动出纸）

仅在需要 `agent_end` 钩子自动出纸或 `clawslip_print` 专用工具时，才需要在服务器安装 `integrations/openclaw`：

1. 在便携包根目录执行 `openclaw plugins install .\integrations\openclaw`。宿主要求审查权限时，按实际信任范围决定是否启用，并允许 `conversationAccess: read`。若宿主阻止 typed `agent_end` hook，在 `plugins.entries.clawslip.hooks` 中设置 `allowConversationAccess: true`。
2. 在 OpenClaw 中放行 `clawslip.print` 和 `clawslip.status`。远程 Agent 可调用 `clawslip_print`，传入 `kind`、`message`、可选 `agent`、`orientation` 和 `preview`。扩展只取 `success` 布尔值，自动提醒发送固定文本，不传递 messages、error 或个人路径。
3. 用 `clawslip_print` 设置 `preview: true` 做一次无纸验证，再按需开启自动结束提醒。

命令行也可以完成配对和常驻节点连接。

```powershell
.\clawslip.exe openclaw pair
# 将设置码通过标准输入传入，或将其作为最后一个参数
.\clawslip.exe openclaw run
.\clawslip.exe openclaw status
```

带凭据的 `ws://` 地址默认拒绝。受控的本地网络测试可以显式加上 `--allow-insecure`，生产 Gateway 应使用 `wss://`。

`openclaw run` 会在断线后自动重连，并依次尝试设置码中的备用 Gateway 地址。节点只注册 `system.notify`、`clawslip.print` 和 `clawslip.status`，拒绝其他命令。设置码、设备私钥和 device token 不会写入日志或小票。真实 Gateway 的审批界面与策略名称会随 OpenClaw 版本变化，按宿主版本核对后再启用。

## 设备协议与验证

Pillow 优先使用微软雅黑生成 384 点宽单色图，系统缺少微软雅黑、黑体或 Noto Sans CJK 时自动回退至随包内置的文泉驿微米黑（`assets/fonts/wqy-microhei.ttc`，Apache-2.0 许可），原尺寸粘贴抬头。每行 48 字节，最高位对应最左点，1 代表黑色。A5 采用逐包应答和最多 20 行的分块，旧协议按 21 行分块。每次发送打开独立连接，异常后关闭。

互操作参考资料包括 [A5 帧和时序](https://github.com/Orangray-MDJX/paperang-p1-connect/blob/HEAD/docs/protocol-a5.md)、[旧版 P1](https://github.com/wuhan005/paperang-p1) 和 [Gen2](https://github.com/createskyblue/paperang-miaomiaoji-tool-gen2)。第三方设备测试结果仅供参考。

已在同一台 Paperang P1L 上通过 USB 查询型号、状态和蓝牙地址，通过经典蓝牙完成 Gen2 正向与反向中文实印、走纸调整及真实远程 OpenClaw 原生 `system.notify` 出纸。USB 实印尚未验证。自动化测试还覆盖内置字体回退、公开帧样本、模拟设备、Windows 命名管道、分包、缺纸、损坏帧、空读、超时和连接关闭。


## Orca monitoring scope

Automatic monitoring follows primary local sessions, including both normal project workspaces and Bots main chats (`botHome: true`). Child worktrees, Bot-dispatched sub-task worktrees, and child or subagent panes are ignored. A completed or waiting session keeps monitoring active. The client labels a manual pause separately from a send failure that stops monitoring.
