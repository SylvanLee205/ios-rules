# 拆分 AI 规则自托管镜像（custom/ai/）

来源上游：**[VPSDance/ai-proxy-rules](https://github.com/VPSDance/ai-proxy-rules)**（GitHub Actions 每日自动更新、按单个服务拆分、原生 Loon 格式）。
上游仓库已 Fork 备份至：`https://github.com/SylvanLee205/ai-proxy-rules`（上游删库不丢副本）。

| 文件 | 对应服务 | 上游源文件 | Loon 标签建议 |
|---|---|---|---|
| `openai.list` | ChatGPT / OpenAI | `rules/loon/openai.list` | `ChatGPT` |
| `claude.list` | Claude / Anthropic | `rules/loon/anthropic.list` | `Claude` |
| `gemini.list` | Google AI / Gemini / AI Studio | `rules/loon/google-ai.list` | `Gemini` |
| `muse.list` | Meta AI / Muse | `rules/loon/meta-ai.list` | `Muse` |

为保证手机端（iOS）兼容与分流干净，本目录镜像版本统一剔除了：
- `PROCESS-NAME` / `PROCESS-PATH` 规则（官方文档说明 iOS 直接忽略进程规则）；
- `DOMAIN-KEYWORD,datadog` / `DOMAIN-KEYWORD,sentry`（通用第三方监控关键词，避免把其他 App 的监控流量误入 AI 组）。

## 更新方式
在 Mac 上运行：
`python3 ~/WorkBuddy\ AI/loon-rule-tools/maintain.py sync-ai`
即可从上游拉最新版本、自动清洗并推送到本目录（Loon 订阅 URL 不变，推送后等约 1–2 分钟 Pages 生效）。

## Loon 规则顺序约定
这四条独立 AI 订阅必须排在汇总 `AI.lsr`（tag `AI`）和 `Google` 规则**之前**，利用 Loon「先中先生效」保证各 AI 单拎策略优先于汇总规则。
