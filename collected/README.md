# 当前 Loon 远程订阅规则镜像（collected/rules/）

这里完整保存了你 Loon 里正在订阅的 **22 个当前外部远程规则**（以 Mac 生效配置为准）（以 Mac 生效配置为准）（kelee / adrules / Moli-X / yuumimi / blackmatrix7 Cloudflare 等）的原文快照。
另外本仓库本身就是 `mingforge/ios-rules` 的完整镜像，其自带的所有 Loon 规则已在 `rule/Loon/` 下，同样通过 Pages 自托管。

## 怎么用镜像地址替换失效的上游地址？
在 Loon 的「配置 → 订阅规则 / 远程规则」中，把某个上游 URL 换成 `manifest.json` 里对应的 `pages_url` 即可，**策略（policy）和标签（tag）保持原样不用动**。

> 建议：现在上游正常的规则不必急着换（换不换由你决定）；一旦某天上游 404/503/删库，直接从 `manifest.json` 查 `pages_url` 换上即可无缝恢复。
> 本目录由本机 `loon-rule-tools/maintain.py` 定期刷新，保持与当前生效订阅内容同步。
