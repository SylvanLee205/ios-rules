# 离歌（lige47）图标集自托管镜像（icons-lige/）

来源：离歌开源图标库 `lige47/lige_icon`（`https://github.com/lige47/lige_icon`，MIT/作者分享图标库，版权归原作者 lige47 所有）。

## 内容
- `icon/`：完整 PNG 图标图片 **1,619 张**（含机场、代理软件、国内 App、国旗、Emby 等分类），全部自托管，不依赖上游仓库存活。
- `ligeicon.json`：Loon 官方格式图标集清单（字段 `name`/`description`/`icons`），其中所有图标 URL 均已改写为本仓库的 GitHub Pages 自托管直链。

## 在 Loon 里怎么添加
在 Loon App 中找到「图标集 / 图标库」添加入口，订阅以下地址即可浏览并给任意策略组选用离歌图标：
`https://sylvanlee205.github.io/ios-rules/icons-lige/ligeicon.json`

## 如何同步离歌最新图标
在 Mac 终端运行：
`python3 ~/WorkBuddy\ AI/loon-rule-tools/maintain.py sync-icons-lige`
自动下载离歌最新仓库压缩包、替换 PNG 并重新生成自托管链接 JSON（订阅 URL 不变）。
