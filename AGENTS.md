# AGENTS.md — 通用开发、Git 提交与发布契约

本文件为跨项目通用的 Agent 工作契约。凡在本仓库执行代码修改、功能开发、文档维护或版本发布时，必须严格遵守以下规则。

---

## 1. 小功能原子提交（Local Git Commit）

1. **一功能一提交**：每完成一个独立的小功能、Bug 修复或局部重构，必须先完成验证，再**立即提交一次本地 Git commit**，然后才开始下一个任务。禁止把多个不相关的功能攒成一次大提交。
2. **先验证再提交**：提交前运行项目对应的校验命令（如 `typecheck` / `lint` / `test` / `build`），确认无新增报错；若项目暂无测试，至少做一次最小可运行验证。
3. **提交范围干净**：仅暂存与当前任务直接相关的文件，不夹带临时日志、调试产物、本地配置或敏感密钥。
4. **提交信息规范**：使用简洁明确的祈使句主题（或项目既有的 Conventional Commits 风格），一句话说清「改了什么」。

---

## 2. 推送 GitHub 前的文档核对（Pre-Push Docs Gate）

**每次执行 `git push` 到 GitHub 之前，必须完成以下核对：**

1. **核对 `README.md`**：检查项目简介、功能列表、配置说明、安装与运行命令、截图或徽章是否已落后于当前代码。
2. **核对项目文档**：检查 `docs/`（或其他文档目录）中的架构说明、接口/协议说明、使用指南、路线图等是否需要同步。
3. **更新并提交**：
   - 若存在任何用户可见改动、交互变更、新增配置或命令变更，必须先更新对应文档并单独提交（如 `Update README and docs for ...`），再执行推送。
   - 若全部为纯内部重构且未影响任何已文档化行为，可跳过修改，但需在最终回复中明确说明「已核对 README 与项目文档，无需更新」。

---

## 3. 攒批推 GitHub、升版本与发 Release

当积累了一组已完成的小功能（通常 2–5 个提交）、完成一个完整阶段目标，或用户明确提出发版时，按以下顺序执行：

1. **前置核对**：确认工作区干净、核心校验/测试全部通过，并完成第 2 节的文档核对。
2. **检查并升级版本号**：
   - 检查当前版本（如 `package.json`、`pyproject.toml`、`Cargo.toml` 等）对应的 `v<version>` Tag 或 GitHub Release 是否已存在。
   - 若已存在或已包含新功能，按语义化版本（SemVer）升级版本号：
     - `patch`（`0.0.x`）：Bug 修复、微调
     - `minor`（`0.x.0`）：向后兼容的新功能
     - `major`（`x.0.0`）：破坏性变更
   - 将版本号文件变更单独提交（如 `Bump version to v<version>`）。
3. **准备发布说明**：汇总自上一版本以来的全部重要变更（按「新增 / 修复 / 优化」分类），如项目使用 `CHANGELOG.md` 或 `docs/releases/v<version>.md` 则一并更新提交。
4. **推送代码到 GitHub**：`git push` 当前主干/目标分支（严禁未经明确授权使用 `--force`）。
5. **打 Tag 并发布 GitHub Release**：
   - 创建带注释标签：`git tag -a "v<version>" -m "Release v<version>"`（或 `-F <release-notes-file>`）。
   - 推送标签：`git push origin "v<version>"`。
   - 若仓库配置了 Release Workflow，确认云端工作流触发成功并生成 Release；若无自动工作流，使用 `gh release create "v<version>" --title "v<version>" --notes-file <file>` 创建正式 Release 并附带构建产物。

---

## 4. 安全边界与豁免场景

- **跳过条件**：纯问答、只读排查、方案讨论或用户明确说「先不提交 / 先不发版」时，不触发 Git 提交、推送和 Release。
- **敏感信息保护**：严禁把 `.env`、API Key、Token、私钥、个人本机路径配置提交到仓库。
- **破坏性操作需确认**：执行 `git push --force`、`git reset --hard`、删除远程分支或删除已发布 Tag/Release 前，必须先向用户确认。

---

## 5. 项目专属约定（复制到新项目后按需填写）

```markdown
- 技术栈 / 运行环境：Windows x64、Python 3.12、Tk、Pillow、pywin32、Node.js 22+
- 校验与测试命令：python -m unittest discover -s tests、node --test tests/openclaw.test.mjs、ruff check clawslip tests tools
- 构建与打包命令：python tools/build.py，版本取自 integrations/openclaw/package.json
- 文档目录与发布说明路径：README.md、docs/setup.md、docs/releases/v<version>.md
- 发版额外步骤：解压便携包验证桌面端和 CLI，分别注明 P1 USB、蓝牙及 Agent 宿主的实际验证范围。
```
