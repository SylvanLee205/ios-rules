# 实际使用的图标图片备份（icons-used/）

这里存放了当前 Mac 与 iPhone Loon 配置（策略组 `img-url` + 插件图标）里引用到的 **15 个真实 PNG 图片文件**，不再依赖 `raw.githubusercontent.com`、GitLab 或第三方图床。

## 用法
`manifest.json` 里每个条目包含原始图片地址 `orig_url` 与自建 Pages 地址 `pages_url`。
如果以后上游图床挂了导致图标不显示，把 `img-url` 改成对应的 `pages_url` 即可。

## 和 `icons/` 目录的区别
- `icons-used/`：**真实图片文件已下载自托管**（防裂图）。
- `icons/`：MingForge 19 套图标目录的 JSON 清单备份（里面仍是原作者图片链接；全量原图库仓库很大，见 `SELF-HOSTED.md` 说明）。
