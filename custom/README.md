# 自定义规则

这个目录放你自己写的规则。每天自动更新时，`tools/generate.py`
会把这里的每个 `.list` 文件原样合并到 `rule/<平台>/` 下面，
**永远不会被上游覆盖**。上游同名文件会被你的版本顶掉。

格式：每行一条 Surge 风格规则，`#` 开头是注释，例如：

```
# 屏蔽某个广告域名
DOMAIN-SUFFIX,example-ad.com,REJECT
# 某个 App 走代理
DOMAIN-SUFFIX,example-app.com,PROXY
```

写好后直接提交（或等每天自动更新跑完），然后在 Quantumult X
里订阅 `rule/QuantumultX/<文件名>` 即可。

示例文件：
- `Example.list`：格式示例，默认不生效（全是注释）。
