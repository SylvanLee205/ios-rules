# 自建规则 / 插件 / 图标防跑路仓库说明

本分支（`my-rules`）由 `SylvanLee205` 自己维护，通过 GitHub Pages 提供固定 HTTPS 直链：
`https://sylvanlee205.github.io/ios-rules/`

## 分支结构
- `main`：保持上游 `mingforge/ios-rules` 原样镜像，不手动改。
- `my-rules`：在镜像基础上叠加自己的内容并发布 Pages。合并上游更新时不会覆盖下列自有目录：

| 目录 | 内容 | 是否已自托管真实文件 |
|---|---|---|
| `rule/Loon/` | 上游 MingForge 全部 Loon 规则（已在镜像内） | 是（Pages 直链） |
| `custom/` | 自己维护的规则：`bybit.list`、`pikpak.list` 等 | 是（已接入 Loon） |
| `plugins/` | 当前 Loon 在用的 54 个插件原文 + `manifest.json` | 是 |
| `plugin-scripts/` | 插件内部引用的外部 JS 脚本快照（53 个） | 是 |
| `collected/rules/` | 当前 Loon 订阅的 26 个外部远程规则快照 + `manifest.json` | 是 |
| `icons-used/` | 当前策略组与插件用到的 15 个真实 PNG 图标 | 是 |
| `icons/` | MingForge 19 套图标集目录 JSON 备份 | 仅 JSON（原图仍指向上游） |

## 注意事项
1. **插件换自托管链接的前提**：插件原文里引用的 JS 脚本路径仍是原作者地址。`plugin-scripts/` 已经把 JS 存了下来，但 Loon 加载的插件文本不会自动改写内部 JS 地址；如需彻底离线自托管，可用脚本把插件内的 JS URL 替换为 Pages 地址后再发布（非默认行为，避免误伤带正则/参数的脚本链接）。
2. **图标图片全库**：`Qure`、`Orz-3/mini`、`lige47/lige_icon`、`IconResource` 等完整图库体积在几十到一百多 MB，集中塞进本仓库会拖慢 Pages 构建。当前策略是：**正在用的图标图片全部自托管（`icons-used/`）**，全量图库等 GitHub 建仓库频率限制解除后再以独立镜像仓库 Fork 保存。
3. 维护脚本放在 Mac：`~/WorkBuddy AI/loon-rule-tools/maintain.py`。
