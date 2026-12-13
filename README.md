# ios-rules

[![每日规则更新](https://github.com/mingforge/ios-rules/actions/workflows/daily-update.yml/badge.svg)](https://github.com/mingforge/ios-rules/actions/workflows/daily-update.yml)
![服务数](https://img.shields.io/badge/%E6%9C%8D%E5%8A%A1-1716-blue)
![平台](https://img.shields.io/badge/%E5%B9%B3%E5%8F%B0-QuantumultX%20%7C%20Surge%20%7C%20Clash%20%7C%20Loon%20%7C%20Shadowrocket%20%7C%20AdGuard-lightgrey)
![License](https://img.shields.io/badge/license-GPL--3.0-green)

面向主流代理客户端的分流、重写与去广告规则集，多源合并、每日自动更新。

本项目以 [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script)（已归档）为基础，持续合并多个仍在维护的上游规则源，统一生成各平台格式并提交至本仓库。所有订阅地址均指向本仓库，单个上游停更或删除不影响已发布内容。

在线搜索：**https://mingforge.github.io/ios-rules** —— 输入服务名即可复制订阅直链。

## 特性

- **多源合并**：分流、重写、去广告规则来自多个上游，生成时统一去重；上游新增域名自动并入对应服务，人工维护的规则保持不变。
- **六平台输出**：Quantumult X、Surge、Clash、Loon、Shadowrocket 五个路由平台服务齐全，AdGuard 提供大类规则。
- **自包含订阅**：重写规则引用的 JS 脚本镜像在本仓库内，订阅不依赖原作者地址。
- **每日自动更新**：GitHub Actions 每日拉取上游并重新生成，有变化才提交；单个上游拉取失败时保留上一版，不清空已有产物。
- **可扩展**：`custom/` 目录中的自有规则在生成时优先合并，不会被上游覆盖。

## 支持平台

| 平台 | 目录 | 说明 |
|---|---|---|
| Quantumult X | `rule/QuantumultX/`、`rule/Extra/QuantumultX/` | 分流规则；另有 `rewrite/` 重写与 `filter/` 去广告 |
| Surge | `rule/Surge/`、`rule/Extra/Surge/` | 分流规则 |
| Clash | `rule/Clash/`、`rule/Extra/Clash/` | 分流规则（含 YAML 格式） |
| Loon | `rule/Loon/`、`rule/Extra/Loon/` | 分流规则 |
| Shadowrocket | `rule/Shadowrocket/`、`rule/Extra/Shadowrocket/` | 分流规则 |
| AdGuard | `rule/AdGuard/` | 按大类划分的规则（广告、隐私等） |

## 快速开始

推荐通过[搜索站](https://mingforge.github.io/ios-rules)查找服务并复制订阅地址。也可以按以下规律直接拼接：

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/<平台>/<服务名>/<服务名>.list
```

以 Apple 服务为例：

**Quantumult X**

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/QuantumultX/Apple/Apple.list
```

**Surge**

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/Surge/Apple/Apple.list
```

**Clash**

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/Clash/Apple/Apple.yaml
```

**Loon**

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/Loon/Apple/Apple.list
```

**Shadowrocket**

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/Shadowrocket/Apple/Apple.list
```

**AdGuard**（按大类订阅）

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/AdGuard/Advertising/Advertising.txt
```

**重写与去广告（Quantumult X）**

```
# 重写片段（按 App 订阅，自带 [mitm] 段）
https://raw.githubusercontent.com/mingforge/ios-rules/main/rewrite/12306.snippet

# 去广告总表
https://raw.githubusercontent.com/mingforge/ios-rules/main/filter/adblock.list
```

使用重写规则前，需在 Quantumult X 中安装并信任 MITM 证书、开启 MitM 开关（一次性设置）；各片段所需的 `hostname` 已包含在文件内，无需逐个添加。全库 MITM 主机汇总见 `rewrite/mitm.list`。

如 raw 地址访问不畅，可将前缀替换为 jsDelivr：`https://cdn.jsdelivr.net/gh/mingforge/ios-rules@main/`，其后路径不变。

## 目录结构

```
rule/          分流规则，按平台与服务划分
  QuantumultX/ Surge/ Clash/ Loon/ Shadowrocket/
                 主目录：672 个常用服务，平铺排列
  Extra/         长尾服务：1,044 个，按平台与首字母分层
  AdGuard/       AdGuard 大类规则
rewrite/       Quantumult X 重写片段（按 App 划分）
filter/        Quantumult X 去广告规则（按 App 划分，含总表 adblock.list）
scripts/       重写规则引用的 JS 脚本（本仓库镜像）
custom/        自有规则，生成时优先合并
docs/          搜索站（静态页面与索引）
tools/         生成器（generate.py）与搜索站构建（build_site.py）
tests/         生成器单元测试
```

主目录与 `Extra/` 合计 1,716 个服务，五个路由平台一致。常用服务平铺于主目录便于浏览，长尾服务分层存放以避免单目录文件过多。

## 更新机制

- 每日 04:00（Asia/Shanghai）由 GitHub Actions 自动运行（`.github/workflows/daily-update.yml`），拉取各上游最新内容，重新生成全部产物与搜索站索引，有变化时提交。
- 基础规则集已提交在本仓库中，日常构建只拉取仍在维护的上游；上游以浅克隆或单文件方式获取，不逐个调用 API。
- 生成器为确定性输出：相同上游输入产生字节一致的结果。单个上游拉取失败时跳过该源并保留上一版产物，不影响其余规则。
- 服务来源与合并细节记录在 `rule/MANIFEST.md` 与 `filter/MANIFEST.md`。

本地构建：

```bash
python3 tools/generate.py --root . --upstream-dir _fetch/upstream --skip-base
python3 tools/build_site.py --root .
python3 tests/test_generate.py
```

## 致谢

本项目的规则来自以下上游项目，感谢各位作者的维护：

- [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script) —— 分流规则基础
- [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community) —— 分流域名补充
- [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) —— 分流域名补充
- [ddranic/ios-proxy-rules](https://github.com/ddranic/ios-proxy-rules) —— 分流域名补充
- [fmz200/wool_scripts](https://github.com/fmz200/wool_scripts) —— 重写、去广告与脚本
- [ddgksf2013](https://github.com/ddgksf2013)（Filter / Rewrite / Scripts）—— 去广告、重写与脚本
- [privacy-protection-tools/anti-AD](https://github.com/privacy-protection-tools/anti-AD)、[ACL4SSR/ACL4SSR](https://github.com/ACL4SSR/ACL4SSR)、[Cats-Team/AdRules](https://github.com/Cats-Team/AdRules) —— 通用去广告规则

各上游的署名保留在生成文件头部及 MANIFEST 中。

## 许可证

[GPL-3.0](LICENSE)。

## 免责声明

规则资源来自于网络，本项目仅做收集、合并与格式转换，不保证规则的准确性与完整性。使用本项目产生的任何后果由使用者自行承担。
