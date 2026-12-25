# Loon 自托管维护工具（Mac 本机）

防跑路目标仓库：`SylvanLee205/ios-rules`（`my-rules` 分支，通过 GitHub Pages 发布）。
Pages 固定基址：`https://sylvanlee205.github.io/ios-rules/`

## 目录说明
- `ios-rules-work/`：仓库 `my-rules` 分支的本地 Git 工作副本（直接 `git push` 发布，避开 jsDelivr/raw 的 503 问题）。
- `local-plugin-backup/`：首次收集的 54 个 Loon 插件原文离线备份。
- `icon-catalogs-backup/`：MingForge 19 个图标集目录 JSON 离线备份。
- `remaining-repos.json`：因 GitHub Fork/建仓库频率冷却尚未独立 Fork 的上游仓库名单。
- `maintain.py`：日常维护脚本。

## 常用命令

在本目录下执行：

```bash
# 1. 把 Mac 当前 Loon 在用的所有插件重新归档并推送到 GitHub（新增插件后运行）
python3 maintain.py backup-plugins

# 2. 同步当前外部远程规则快照到 collected/rules/ 并推送
python3 maintain.py sync-rules

# 3. 同步当前策略组/插件用到的图标 PNG 到 icons-used/ 并推送
python3 maintain.py sync-icons

# 4. 修改本地规则后一键发布到 custom/（Pages URL 不变，Loon 订阅无需改地址）
python3 maintain.py push-custom /path/to/bybit.list bybit.list

# 5. 同步已有 Fork 的上游更新（含把 ios-rules 上游 main 合并进 my-rules）
python3 maintain.py sync-forks

# 6. GitHub 创建频率冷却解除后（通常数小时到 24 小时），慢速补 Fork 剩余上游仓库
python3 maintain.py fork-remaining
```

## 为什么选 GitHub Pages 而不是 jsDelivr / raw.githubusercontent？
- `raw.githubusercontent.com` 对部分 IP/代理出口会返回 Fastly `503 Backend.max_conn reached`，Loon 抓到 503 HTML 会导致规则集为空。
- jsDelivr 对自定义分支名支持不稳定（分支名 404 或缓存不刷新）。
- GitHub Pages 分支固定 URL 已实测 **iPhone 和 Mac Loon 原生下载器都能正常加载**，且改文件推送后 URL 不变。

## 注意事项
- `main` 分支保持上游纯镜像，不要手动往 `main` 传自定义文件。
- 订阅节点用的 URL（如 Taxi 的订阅地址）和密钥绝不写进任何 GitHub 仓库或 `~/agent-memory`。
