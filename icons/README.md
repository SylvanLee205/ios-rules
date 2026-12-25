# Loon 图标集目录归档（icons/）

这里保存了 MingForge 整理的 19 个图标集目录 JSON 备份（`catalog.json` 为总目录，其余为各套图标列表），保证上游目录删除后仍可查阅图标名称与原始图片地址。

## 注意：JSON 目录 ≠ 图片文件本身
这些 JSON 里的 `img` / `url` 字段仍指向原作者仓库（如 `Koolson/Qure`、`Orz-3/mini`、`lige47/QuanX-icon-rule` 等）的 jsDelivr/raw 链接。
上游图片仓库一旦删库，只有这份 JSON 仍会裂图。彻底防跑路需要同时备份图片仓库或把用到的图片自托管到本仓库（见维护脚本说明）。
