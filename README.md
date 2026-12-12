# ios-rules

**自己持有的 iOS 规则库：分流、重写、去广告，三件套，不被任何一家上游卡脖子。**

这是 [mingforge](https://github.com/mingforge) 自有的规则仓库。所有规则都从多个上游合并生成、提交进本仓库，订阅地址指向本仓库自己的 raw 链接。任何一家上游停更、删库、改版，本仓库都保留上一版可用内容，其它上游继续更新。

> 继承自 [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script)（已归档，2026-10-27）。原作者停止维护后，本仓库接过底子并持续合并其它活源。

## 目录

| 目录 | 内容 | 订阅方式 |
|---|---|---|
| `rule/` | **分流规则**：按 App/服务分，每个服务一个文件，六平台（QuantumultX / Surge / Clash / Loon / Shadowrocket / AdGuard）。常用服务在主目录平铺（与 bm7 相同找法），v2fly 长尾服务在 `rule/Extra/` 分层 | 按服务订阅单个文件，或用搜索站找 |
| `docs/` | **搜索站**：静态页面 + 索引，搜服务名复制订阅直链 | 见下「搜索站」 |
| `rewrite/` | **重写规则**：按 App 分的 QX 重写片段（去广告、解锁、净化），每个片段自带 `[mitm]` 段 | 订阅单个 `.snippet` / `.conf` |
| `filter/` | **去广告规则**：QX 格式，按 App 分 + 一个总表 `adblock.list` | 订阅 `adblock.list` 或单个 App 文件 |
| `scripts/` | **JS 脚本**：重写规则引用的脚本本体，全部镜像到本仓库 | 由重写规则自动引用 |
| `custom/` | **你自己的规则**：放这里，生成时原样合并、优先级最高 | 见下 |
| `tools/generate.py` | 生成器：拉取上游、合并、去重、生成全部产物 | 见下 |

## 订阅地址

基础地址：`https://raw.githubusercontent.com/mingforge/ios-rules/main/`

### 分流（按服务订阅，QX 示例）

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/QuantumultX/Apple/Apple.list
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/QuantumultX/WeChat/WeChat.list
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/QuantumultX/Ai/Ai.list
```

其它平台把 `QuantumultX` 换成 `Surge` / `Clash` / `Loon` / `Shadowrocket` / `AdGuard`，服务名不变。主目录每个平台约 670 个常用服务（bm7 的 669 个 + 新增的 Ai），与 bm7 仓库相同的平铺找法，GitHub 网页能完整列出。

### Extra 分层（长尾服务）

v2fly 有、bm7 没有的一千多个长尾服务放在 `rule/Extra/<平台>/<首字母>/<服务名>/`，五个路由平台齐全（QX 策略默认 `Proxy`，其它平台无动作，与 Ai 服务一致）。这样主目录保持 bm7 量级、没有 GitHub 目录截断警告，服务一个不少：

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rule/Extra/QuantumultX/M/mongodb/mongodb.list
https://cdn.jsdelivr.net/gh/mingforge/ios-rules@main/rule/Extra/QuantumultX/M/mongodb/mongodb.list
```

### 搜索站

不用翻目录：搜索站搜服务名，点卡片复制 raw / jsDelivr 直链。

- 地址：https://mingforge.github.io/ios-rules （需仓库开启 GitHub Pages，Source 选 `main` 分支 `/docs` 目录；开启前可用仓库里的 `docs/index.html` 本地预览）
- 索引 `docs/index.json` 由 `tools/build_site.py` 每日自动生成，主目录和 Extra 服务全收录。

### 重写（QX）

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rewrite/12306.snippet
https://raw.githubusercontent.com/mingforge/ios-rules/main/rewrite/AmapAds.conf
```

全库 MITM 主机汇总（一次对照用）：

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/rewrite/mitm.list
```

### 去广告（QX）

总表（全部 App 的去广告规则合在一起，去重后约 11 万条，全是 `reject`）：

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/filter/adblock.list
```

只想订某一个 App（例如百度、爱奇艺）：

```
https://raw.githubusercontent.com/mingforge/ios-rules/main/filter/百度.list
https://raw.githubusercontent.com/mingforge/ios-rules/main/filter/爱奇艺.list
```

共 268 个按 App 分的文件，文件名与原 App 名的对应关系见 `filter/MANIFEST.md`。

## MITM：规则自动带 hostname，但证书和开关要手动装一次

每个重写片段都自带 `[mitm]` 段，`hostname = ...` 列出该片段需要解密的域名（生成器从重写规则的 URL pattern 里自动提取，上游自带的 `[mitm]` 也会合并去重）。`rewrite/mitm.list` 是全库汇总。

**但 MITM 还需要你在手机上做一次手动设置，规则文件做不到：**

1. 在 QuantumultX 里安装并信任 MITM 证书（QX 设置 → MitM → 生成证书 → 安装描述文件 → 设置里信任）。
2. 在 QX 里打开 MitM 开关。

装一次即可，之后所有重写规则的 hostname 都会自动生效，不用一个个手加。

## 分类逻辑：不用从零分，源作者已经分好了

### 分流（rule/）

- **底子是 bm7 的 669 个 App**：已经按 App 分好文件夹，而且六个平台的格式都已经有了。直接用，不用转换、不用重新分类。
- **新域名从 v2fly / MetaCubeX / ddranic 补**：这三家也是按服务分好的域名清单。生成器做两件事：(1) 把 v2fly 的 `include:` 指令展开成完整域名清单；(2) 把域名转成各平台的规则格式（QX 是 `host-suffix, 域名, 策略`，Clash 是 `- DOMAIN-SUFFIX,域名`，Surge 是 `DOMAIN-SUFFIX,域名,策略`，以此类推）。
- **新域名用什么策略**：跟 bm7 里那个 App 原有文件的策略一致（比如 Apple 原来走代理，新补的 Apple 域名也走代理），不给新域名乱定策略。v2fly 分类与 bm7 服务按归一化名字匹配（忽略大小写和 `-`/`_`，如 `apple-music` 并入 `AppleMusic`），不建重复服务。如果 bm7 里没有这个 App（v2fly 有但 bm7 没有），在 `rule/Extra/<平台>/<首字母>/` 下新建该 App 的文件，QX 策略默认走代理，并在 `rule/MANIFEST.md` 里标注这是 v2fly 新增的 App。
- **bm7 的手调内容只加不删**：新域名写进每个服务文件里的 `AUTO-MERGED` 段，原有规则一行不动。

### 去广告（filter/）

- **fmz200 的 filter.list**：本身已经是 QX 格式，而且已经按 App 分好段（`# > <AppName>` 标记，262 个 App）。生成器只按这个标记拆成每 App 一个文件，不用重新分类。
- **ddgksf2013 的 Filter**：本身已经是 QX 格式，而且已经是一个 App 一个文件（Emby.list、WeChat.list……）。生成器直接按原文件名收进来，不用重新分类。
- **anti-AD、ACL4SSR、AdRules**：这三个是通用去广告域名清单（不分 App），格式各不相同（域名列表/ABP 等）。生成器把它们统一转换成 QX 格式（domain → `host-suffix, <domain>, reject`），去重后合并进通用去广告总表 `filter/adblock.list`，不按 App 拆。
- **总表 `adblock.list` 只含 reject 规则**：真正去广告的规则（`reject` / `reject-200` / `reject-img` 等）才进总表。个别按 App 文件里带的是分流策略动作（例如 `host-suffix,365yg.com,ByteDance`，这是把字节跳动域名分流到 ByteDance 策略组，不是去广告），这类规则保留在各自的 App 文件里（原动作不变），**不进总表**——否则会把正常 App 的域名误拒掉。
- 整个过程全自动，每天跑一次，不用人手工分。

### 重写（rewrite/）与脚本（scripts/）

- **fmz200**：`rewrite.snippet`（730 个 App）+ cleanup / cookies / weibo / XWebAds 四个辅助片段，按 `# > <AppName>` 标记拆成每 App 一个 `.snippet`。
- **ddgksf2013**：`Rewrite` 仓库的 AdBlock/（24 个）+ Function/（6 个，含 EmbyPlugin）+ Html/（4 个），原样收进，按原文件名。
- **脚本**：重写规则引用的 JS 脚本全部镜像到本仓库 `scripts/`（fmz200 的 146 个 + ddgksf2013 的 111 个 + 其它作者的 108 个），重写规则里的脚本 URL 一律改写为本仓库自己的 raw 地址（`raw.githubusercontent.com/mingforge/ios-rules/main/scripts/...`），不再指回原作者地址。两家同名脚本不互相覆盖，分来源存放并在文件名/目录上区分。
- 个别脚本 URL 原作者那边已 404（14 个），改写不到，保留原地址并在日志里警告，不阻塞构建。

## 来源清单与选源标准

### 选源标准（定了就按这个来）

1. **有人在积极维护**：最近几个月有更新、有人在修问题。停更的不要。
2. **规则准确率过关**：没有大量报错反馈。误差大的不要。
3. **至少有一点使用痕迹**：几个星、几个 fork，或者被别的项目引用过。**零星、零 fork 的仓库不要**——零星零 fork 意味着没人用、没人背书，没法判断靠不靠谱。
4. **星数高低不是硬门槛**：不要求几百上千星。一个人自己维护的小仓库，只要维护得认真、规则准，也可以做源头。反过来，星数再高，如果已经停更、没人维护、误差大，也不要。
5. **不加无审核自动爬取的源**：像 MagicRule 那种全网自动爬、无人工审核、README 自己都承认可能有错的、过期的、没用的掺在里面的，误差大，**不加**。

下面每一家都满足上面三点（有人维护 + 规则准 + 有人用），才列进来。

### 来源表（星数与最后更新于 2026-12-10 实查）

| 来源 | 用途 | 星数 / Fork | 最后更新 | 维护状态 | 维护方式 |
|---|---|---|---|---|---|
| [blackmatrix7/ios_rule_script](https://github.com/blackmatrix7/ios_rule_script) | 分流底子（rule/ 的 669 个服务） | 28,795 / 4,175 | 2026-10-27 | **已归档**（冻结底子，不再更新） | 人工维护（原作者手调） |
| [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community) | 分流新域名 | 10,125 / 1,508 | 2026-12-10 | 活跃维护 | 社区维护 |
| [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) | 分流新域名（其 `.txt` 文本源目前为空，暂无实际贡献） | 5,852 / 830 | 2026-12-10 | 活跃维护 | 社区维护 |
| [ddranic/ios-proxy-rules](https://github.com/ddranic/ios-proxy-rules) | 分流新域名（v2fly 衍生，补充源） | 6 / 0 | 2026-12-05 | 活跃维护（小众补充源） | 个人维护 |
| [fmz200/wool_scripts](https://github.com/fmz200/wool_scripts)（奶思） | 重写 + 去广告 + 脚本 | 6,114 / 346 | 2026-12-09 | 活跃维护 | 个人维护 |
| [ddgksf2013/Filter](https://github.com/ddgksf2013/Filter)（墨鱼） | 去广告（按 App） | 41 / 50 | 2026-12-01 | 活跃维护 | 个人维护 |
| [ddgksf2013/Rewrite](https://github.com/ddgksf2013/Rewrite)（墨鱼） | 重写 | 513 / 173 | 2026-06-15 | 活跃维护 | 个人维护 |
| [ddgksf2013/Scripts](https://github.com/ddgksf2013/Scripts)（墨鱼） | 脚本 | 157 / 99 | 2026-11-07 | 活跃维护 | 个人维护 |
| [ddgksf2013/Profile](https://github.com/ddgksf2013/Profile)（墨鱼） | QX 主配置（参考） | 428 / 137 | 2026-01-19 | 活跃维护 | 个人维护 |
| [ddgksf2013.top](https://ddgksf2013.top)（墨鱼自己的网站） | QX 主配置 + Ai.yaml 等分流 | —（个人网站） | 2026-11-23 | 活跃 | 个人维护 |
| [privacy-protection-tools/anti-AD](https://github.com/privacy-protection-tools/anti-AD) | 通用去广告 | 11,034 / 796 | 2026-12-08 | 活跃维护 | 社区维护 |
| [ACL4SSR/ACL4SSR](https://github.com/ACL4SSR/ACL4SSR) | 通用去广告 | 7,062 / 2,043 | 2026-12-04 | 活跃维护 | 社区维护 |
| [Cats-Team/AdRules](https://github.com/Cats-Team/AdRules) | 通用去广告 | 3,713 / 226 | 2026-12-10 | 活跃维护 | 社区维护（自动汇总 + 人工审核） |

**墨鱼（ddgksf2013）网站与 GitHub 的分工**：一部分在 GitHub 仓库（Filter / Rewrite / Profile / Scripts），一部分在他自己的网站 [ddgksf2013.top](https://ddgksf2013.top)。网站上的 `Profile/QuantumultX.conf`（他的 QX 主配置）和 `filter/Ai.yaml`（OpenAI 分流）等也拉下来了——Ai.yaml 已转成 `rule/*/Ai/Ai.list`。网站上的 `rewrite/*.conf` 和 `scripts/*.js` 拉不到（返回的是站点首页 HTML，不是文件），已跳过并警告，GitHub 那边有等价内容，不影响构建。`rule/MANIFEST.md` 和 `filter/MANIFEST.md` 里注明了哪些内容来自网站、哪些来自 GitHub。

## custom/：放你自己的规则

`custom/` 里的规则是你自己的，生成时**原样合并、优先级最高、最后写入**，不会被上游覆盖。

- `custom/Example.list`：示例格式，照着写。
- 分流、去广告、重写都可以放，文件名随意，生成器按内容识别。
- 想加一条自己的分流/去广告规则，往这里加就行，下次自动更新时自动带上。

## 生成器用法

```bash
# 完整构建（首次：拉 bm7 底子 + 全部上游）
python3 tools/generate.py --root . --upstream-dir _fetch/upstream

# 日常 / CI：底子已提交，不再下载
python3 tools/generate.py --root . --upstream-dir _fetch/upstream --skip-base

# 跳过 v2fly/ddranic 新鲜度合并（只用 ddgksf2013.top 的新鲜数据）
python3 tools/generate.py --root . --upstream-dir _fetch/upstream --skip-base --skip-freshness

# 只用本地已有上游克隆，不拉取
python3 tools/generate.py --root . --upstream-dir _fetch/upstream --skip-base --skip-upstream

# 跑单元测试
python3 tests/test_generate.py

# 生成搜索站（docs/index.html + docs/index.json）
python3 tools/build_site.py --root .
```

生成器是确定性的：排序后输出，不带墙钟时间戳，同一份上游跑两次字节完全一致。

## 自动更新：为什么不会超时

每天 04:00（北京时间）GitHub Actions 自动跑一次（`.github/workflows/daily-update.yml`，`0 20 * * *` UTC），有变化才提交。

一次运行大概几分钟，不会超时，原因：

1. **bm7 底子只拉一次**：8,844 个文件已提交进仓库，每天不再下载。
2. **每天只拉还活着的上游**：v2fly、MetaCubeX、ddranic、fmz200、ddgksf2013、anti-AD、ACL4SSR、AdRules。
3. **用浅克隆，不逐个文件调 API**：`git clone --depth 1` 一次性把整个仓库拉下来，生成器直接读本地克隆出来的文件。v2fly 有 1,500+ 个文件，逐个调 GitHub API 会撞限流又慢，所以不用 API。
4. **生成器只做文本合并/去重**：秒级到分钟级。
5. **兜底**：workflow 设了 `timeout-minutes: 30`，超时就停，不会无限挂着。clone 失败最多重试 1 次，再失败就跳过该源（警告 + 保留上一版输出），不清空、不致命。

## 许可证

GPL-3.0（见 `LICENSE`）。bm7 的底子是 GPL-2.0，fmz200 是 GPL-3.0，合并后的仓库用 GPL-3.0，各上游的署名保留在生成文件的头部和 `rule/MANIFEST.md` / `filter/MANIFEST.md` 里。

## 已知事项

- **GitHub Pages 需手动开启一次**：仓库 Settings → Pages → Source 选 `main` 分支 `/docs` 目录，搜索站才会上线到 https://mingforge.github.io/ios-rules 。
- **14 个重写脚本 URL 原作者那边 404**：改写不到本仓库，保留原地址并警告（主要是 Keywos、Yu9191、ZenmoFeiShi、bm7 的饿了么/美团、chavyleung 等几个作者的脚本）。
- **ddgksf2013.top 的 rewrite/scripts 拉不到**：返回站点首页 HTML，已跳过，GitHub 仓库里有等价内容。
- **MetaCubeX 的 `.txt` 文本源是空的**：目前对分流无实际贡献，保留在来源表里備查。
- **仓库体积约 546MB**：主要是 bm7 底子里的几个大型 AdGuard/Advertising 列表（单个文件最大约 15MB，未超 GitHub 100MB 单文件限制）。
