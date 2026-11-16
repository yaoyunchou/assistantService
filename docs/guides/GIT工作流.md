# Git 分支工作流

> 本文约定本仓库的分支模型与日常操作，避免「改了半天不知道在哪个分支」「主分支落后几个月」的情况。
> 最后更新：2026-11-16

## 1. 分支模型

```
main ────●────●────●────●──────────────●────●──►  永远可发布、永远可运行
          \                          /
           ●──●──●──●───────────────●            迭代分支（按需求/主题）
```

| 分支 | 角色 | 规则 |
|---|---|---|
| `main` | **主分支 / 唯一真源** | 只接收来自迭代分支的合并。不直接在 main 上开发 |
| `feature/<主题>` | 迭代分支 | 一个需求/一个主题一条，完成后合回 main 并删除 |

### 命名建议

用「主题」而不是「日期」，因为日期分支过两周就不知道里面是什么了。

```
feature/pdd-audit          # 拼多多审核相关
feature/goofish-feishu     # 闲鱼迁飞书表
feature/desktop-tray       # 桌面端托盘/窗口
feature/fix-login-throttle # 修登录风控
```

> 历史遗留的 `feature/mac` 是按平台命名的，内容其实混了多个主题。
> 新分支请改用上面的主题式命名。

## 2. 日常操作

### 开一个新迭代

```bash
git checkout main
git pull                                  # 先同步，务必先拉
git checkout -b feature/xxx
```

### 开发中

```bash
git add -A
git commit -m "feat(模块): 做了什么"
git push -u origin feature/xxx            # 首次推送建立追踪
```

### 完成，合回 main

```bash
git checkout main
git pull
git merge --no-ff feature/xxx             # 保留合并节点，便于回溯一整个迭代
git push
git branch -d feature/xxx                 # 本地删除
git push origin --delete feature/xxx      # 远程删除
```

小改动（1-2 个提交）也可以用快进合并，历史更线性：

```bash
git merge --ff-only feature/xxx
```

### 从 main 同步最新代码到自己的迭代分支

```bash
git checkout feature/xxx
git merge main          # 或 git rebase main（分支未推送时用 rebase 更干净）
```

## 3. 提交信息约定

```
<类型>(<范围>): <描述>

类型：feat | fix | refactor | docs | chore | build | test | data
范围：goofish | pinduoduo | desktop | config | ...
```

例：

- `feat(goofish): 待发布队列改用飞书多维表格`
- `fix(desktop): 修复托盘无法唤起原生窗口`
- `docs(changelog): 记录本轮整理`

**一个提交只做一件事。** 代码改动和「停止跟踪某个文件」不要混在同一个提交里。

## 4. 哪些东西绝对不能提交

已在 `.gitignore` 中，此处只做说明，避免有人 `git add -f` 绕过：

| 路径 | 原因 |
|---|---|
| `tmp/` | 临时调试产物：探测脚本、抓包 JSON、Chromium profile、崩溃转储 |
| `config/goods_mapping.json` | **运行时业务数据**。开发环境下它的写入路径就是仓库里这个文件本身，业务操作会持续改写审核状态 |
| `dist/`、`dist_backup/` | 打包产物与重打包前的运行数据备份 |
| `data/`、`cache/`、`logs/` | 运行时数据与日志 |
| `.env` | 真实密钥（`.env.example` 是模板，可以提交） |
| `cookies/`、`browser_data*` | 登录态 |

> **判断标准**：这个文件会不会因为「程序跑了一次」而改变？
> 会 → 它是数据，不该进版本库。

## 5. 数据文件与种子的区分

有些文件既是「配置模板」又是「运行时写入目标」，这是本仓库最容易踩的坑。

以 `config/goods_mapping.json` 为例：

- 打包时由 `main.spec` 打进 `_internal/config/` 作为**只读种子**；
- 运行时 `get_safe_data_path()` 返回**可写路径**，用户修改写在那里；
- **但开发环境下可写路径就是项目根的那个文件**，于是本地调试会直接改写种子。

因此该文件已停止跟踪。若需修改种子内容（比如更新默认映射），
应在确认业务状态正确后，用 `git add -f` 显式提交一次快照，而不是让它长期处于「已修改」状态。

## 6. 常用排查命令

```bash
# 我现在在哪？和主分支差多少？
git status -sb
git log --oneline main..HEAD          # 当前分支领先 main 的提交
git log --oneline HEAD..main          # main 领先当前的提交

# 哪些分支已经合进 main 了（可安全删除）
git branch --merged main

# 这个文件为什么不进版本库？
git check-ignore -v <path>

# 提交前确认没有敏感信息
git diff --cached | grep -iE "password|secret|api_key|token"
```

## 7. 当前仓库状态（2026-11-16）

- 默认分支：`main`（远程 `origin/HEAD` 指向它）
- `main` 已快进到与 `feature/mac` 一致，包含全部最新成果
- `feature/mac` 暂时保留作为历史参考，后续可删除
- `feature/ai` 停留在 2026-09-06，无独有内容，可随时删除

## 8. 已知历史包袱

`tmp/` 下约 1700 个调试文件曾于提交 `d7e0480` 被误提交，现已停止跟踪，
但仍存在于 `d7e0480` 的提交历史中。因此：

- 全新 `git clone` 仍然会下载这些文件；
- 若要彻底瘦身，需在推送前用 `git filter-repo --path tmp --invert-paths` 重写历史，
  已推送后则成本显著上升（强推 + 通知所有协作者重新克隆）。

当前决定：**保持现状**，仅停止跟踪。
