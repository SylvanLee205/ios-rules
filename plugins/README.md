# Loon 插件自托管归档（plugins/）

本目录归档了当前 Mac / iPhone Loon 配置中正在使用的全部插件原文（共 54 个），防止上游删库、改名或 URL 失效导致插件无法更新或重装。

## 文件说明
- `NN-原名.plugin` / `.lpx`：插件原文，文件名前缀数字与 Loon `[Plugin]` 顺序对应。
- `manifest.json`：记录每个插件的原始上游 URL、本地文件名、当前 Loon 配置行、自托管 GitHub Pages 固定链接（`self_pages_url`）。

## 以后怎么换用自托管链接？
把 Loon 插件订阅地址从原始 URL 换成对应的：
`https://sylvanlee205.github.io/ios-rules/plugins/<文件名>`

> 注意：部分插件内部如果通过 `script` / `http-script` 引用了外部 JS 脚本 URL，仅归档插件文本不会自动归档那些外部 JS；换链接前可用维护脚本检查外部引用。

## 如何一键同步最新插件？
在本机运行维护脚本（见 `loon-rule-tools/maintain.py backup-plugins`），会自动按 Mac 当前 `[Plugin]` 读取缓存或下载并提交到本目录。
