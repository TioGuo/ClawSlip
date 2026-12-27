# 设备与 Agent 接入指南

## 设备

USB 使用系统 usbprint.sys 双向接口，筛选 VID 4348、PID 5584。该标识也可能用于其他设备，请核对实物。用能传数据的线连接，保留系统驱动。更换 USB 口后若设备 ID 改变，重新选择并保存。

蓝牙使用经典 RFCOMM 通道 1。先断开手机 App，再在 Windows 中配对。列表按设备名筛选，缓存的设备可能已离线。没有匹配名称时，可在设备框输入 `bt:` 加十二位十六进制蓝牙地址，不含分隔符。没有通过 BLE 发送打印数据，也不会向任意串口试发数据。

「测试连接」用 A5 查询固件版本，旧协议执行初始化握手。超时请检查开机状态、数据线、配对、其他程序占用和协议选择。A5 打印前会检查纸仓盖和热敏纸。传输中断可能已打印部分内容，程序不自动重试。用另一种连接试印前，请先确认上一张小票的实际状态。

## CLI 契约

命令以 `clawslip.exe` 开头，源码方式替换为 `python -m clawslip`。在 PowerShell 当前目录使用 `.\clawslip.exe`。

| 参数 | 用途 |
| --- | --- |
| `devices` | 列出候选设备 ID 和名称 |
| `status` | 读取默认配置，不探测设备 |
| `config DEVICE --protocol a5` | 保存列表中的 ID 或蓝牙地址，协议也可为 gen1、gen2 |
| `config preview` | 恢复仅预览 |
| `probe` | 使用默认设备测试连接 |
| `send KIND MESSAGE --agent NAME` | 一条事件。kind 取 done、approval、question、error、note 或通用 waiting |
| `event` | 从标准输入读取单个不超过 8 KiB 的 UTF-8 JSON 对象，读到 EOF |
| `watch-orca FOLDER` | 监听指定工作区，按 Ctrl+C 结束。省略目录则用当前目录 |

`send`、`event` 都可添加 `--preview FILE.png` 强制仅保存图片，覆盖同名文件。来源最多 64 字符，正文最多 500 字符，合并空白并按图片宽度折行，超过五行显示省略号。

```json
{"kind":"error","message":"构建失败，请检查 SDK 版本。","agent":"OpenClaw"}
```

事件只能指定上述字段，其中 agent 可省略。传动态内容优先用 JSON 标准输入，避免命令行留存原文。禁止把密钥、个人隐私和完整日志写到小票。

发送结果为 UTF-8 JSON。preview 表示已写入图片，connected 表示已建立协议连接，sent 表示发送流程已收到设备应答，实际出纸请看机器。操作错误返回 error 和退出码 1，参数格式错误返回 2。

配置存放在 `%LOCALAPPDATA%\ClawSlip\config.json`。默认预览会覆盖同目录的 latest.png，文件会保留在本机。可用环境变量 `CLAWSLIP_HOME` 切换目录。没有网络打印服务和离线重发队列。桌面手动打印使用当前选择，其他入口读取已保存配置。同一 Windows 会话中的发送使用互斥锁串行执行。

## Skill

把便携包所在目录加入运行 Agent 的进程 PATH。用 `clawslip.exe status` 确认 Agent 可访问。将整个 `skills/clawslip` 文件夹复制到宿主扫描的技能目录，例如 Codex 的 `~/.codex/skills/clawslip` 或 OpenClaw 工作区的 `skills/clawslip`。重新加载技能或开启新会话。

在任务指令里说明「用 ClawSlip 在需要审批、提问和报错时各打印一次简短摘要，任务完成时再打一张」。Skill 由 Agent 调用，无法拦截宿主在 Agent 暂停后才触发的审批弹窗。接入原生事件时，可让宿主通过 event 传入明确的 kind。纸质提醒不会改变审批状态。

## Orca

确保 Orca 已运行，本机可通过 ORCA_CLI_COMMAND 或 PATH 找到 orca.exe。在桌面点「监听 Orca 工作区」选择一个已打开的本地工作区，或使用 watch-orca。关闭窗口或停止监听即停止轮询。只运行一个监听实例。

每隔约 5 秒查询一次本地 agent list。首次见到会话时只记录状态，后续进入 done 打印本轮结束，进入 blocked 或 waiting 打印等待处理。工作区名会出现在纸上，不使用会话正文。两次查询间的短暂状态可能漏报；临时会话、缺少 ID 的会话或监听中断期间的事件不会补打。若需明确区分成功、失败、审批与提问，使用 Skill 或事件接口取代轮询。

## OpenClaw

可选扩展在 `integrations/openclaw`。需要一个支持 [agent_end 插件钩子](https://docs.openclaw.ai/plugins/hooks) 的本机 OpenClaw Gateway。按宿主版本检查插件许可和会话读权限。扩展只取 success 布尔值，发送固定文本，不传递 messages、error 或个人路径。开启后每轮都会触发。

1. 在便携包根目录执行 `openclaw plugins install .\integrations\openclaw`。宿主要求审查权限时，按实际信任范围决定是否启用。
2. 在 OpenClaw 的 `plugins.entries.clawslip.config.executable` 设置为 CLI 的绝对路径，或给 Gateway 进程设置 `CLAWSLIP_EXE`。确保它使用和桌面相同的 Windows 账户与配置目录。
3. 按宿主要求启用扩展并重启 Gateway。用默认预览模式执行一轮，查看 latest.png。接入结束回调后，Skill 只处理审批、提问和主动打印。

当前仅做了回调测试，实际安装和授权流程依赖宿主版本。远程 Gateway 不能直接访问这台电脑上的打印机。

## 设备协议与验证

Pillow 使用微软雅黑生成 384 点宽单色图，原尺寸粘贴抬头。每行 48 字节，最高位对应最左点，1 代表黑色。A5 采用逐包应答和最多 20 行的分块，旧协议按 21 行分块。每次发送打开独立连接，异常后关闭。

互操作参考资料包括 [A5 帧和时序](https://github.com/Orangray-MDJX/paperang-p1-connect/blob/HEAD/docs/protocol-a5.md)、[旧版 P1](https://github.com/wuhan005/paperang-p1) 和 [Gen2](https://github.com/createskyblue/paperang-miaomiaoji-tool-gen2)。第三方设备测试结果仅供参考。

本项目已用公开帧样本、模拟设备及 Windows 命名管道检查读写、分包、缺纸、损坏帧、超时与连接关闭。USB 和蓝牙均待实机验收。请分别记录 P1 固件、连接方式、测试连接结果、中文与抬头方向、纸张浓淡、末行走纸及连续两张的表现。
