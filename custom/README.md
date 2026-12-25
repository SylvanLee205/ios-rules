# Sylvan 自建 Loon 规则集

- `bybit.list`：上游 MingForge bybit 与本地补充域名/IP 合并（客户端策略 `台湾家宽优选`）。
- `pikpak.list`：上游 MingForge PikPak 与 `pikpak.com` 补充合并（客户端策略 `下载专用`）。

`main` 分支保持上游镜像（可用 `gh api -X POST repos/SylvanLee205/ios-rules/merge-upstream -f branch=main` 同步）；自定义规则维护在 `my-rules` 分支 `custom/`。
