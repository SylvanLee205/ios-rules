#!/usr/bin/env python3
"""Build the ios-rules search site (docs/index.html + docs/index.json).

Indexes three collections -- rule/ (flat main layer + rule/Extra/
v2fly long-tail layer), rewrite/ snippets and filter/ ad-block
lists -- into one compact JSON index (names, file paths, rule
counts, official App Store artwork URLs; never rule contents),
plus a single self-contained static search page with three tabs
（分流 / 重写 / 去广告）. The same page is served at the root site
mingforge.github.io. The compact index is embedded into the
page itself (zero fetch on load; ~41KB gzipped), so rendering
never depends on a second request succeeding. docs/index.json
is still written for compatibility.

Icons are official artwork only: App Store artwork (iTunes
Search API, strict name match) or, for names with no app, the
official site favicon derived from the rule domains. Cached in
tools/app-icons.json; the page falls back to a letter when an
icon fails to load. Third-party redrawn icon sets are never used.

Usage: python3 tools/build_site.py [--root DIR] [--icons-cap N]
Deterministic apart from icon-cache growth: sorted output, no
timestamps.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Quantumult X first (primary client), rest alphabetical.
# Site entries: Clash+Mihomo merged into one entry (variants kept).
PLATFORMS = ["QuantumultX", "AdGuard", "Anywhere", "Egern",
             "Loon", "Mihomo", "Shadowrocket", "SingBox", "Stash",
             "Surfboard", "Surge"]
DISK_PLATFORMS = ["QuantumultX", "AdGuard", "Anywhere", "Clash",
                  "Egern", "Loon", "Mihomo", "Shadowrocket",
                  "SingBox", "Stash", "Surfboard", "Surge"]
PLATFORM_LABELS = {"QuantumultX": "Quantumult X",
                   "Mihomo": "Mihomo"}
FILTER_EXT = {"AdGuard": ".txt", "Anywhere": ".arrs",
              "Mihomo": ".yaml", "Egern": ".yaml",
              "Loon": ".list", "Shadowrocket": ".list",
              "SingBox": ".json", "Stash": ".yaml",
              "Surfboard": ".list", "Surge": ".list"}
REWRITE_EXT = {"AdGuard": ".txt", "Anywhere": ".amrs",
               "Mihomo": ".yaml", "Egern": ".yaml",
               "Loon": ".lpx", "Shadowrocket": ".srmodule",
               "SingBox": ".json", "Stash": ".stoverride",
               "Surfboard": ".list", "Surge": ".sgmodule"}
RAW_BASE = "https://raw.githubusercontent.com/mingforge/ios-rules/main"
CDN_BASE = "https://cdn.jsdelivr.net/gh/mingforge/ios-rules@main"

# Search terms for names whose App Store listing differs.
ICON_ALIASES = {
    "WeChat": "微信", "Bilibili": "哔哩哔哩", "BiliBili": "哔哩哔哩",
    "Douyin": "抖音", "QQMusic": "QQ音乐", "NetEaseMusic": "网易云音乐",
    "Alipay": "支付宝", "Taobao": "淘宝", "JD": "京东",
    "Pinduoduo": "拼多多", "Xiaohongshu": "小红书", "RED": "小红书",
    "Zhihu": "知乎", "Weibo": "微博", "Baidu": "百度",
    "Amap": "高德地图", "Meituan": "美团", "Ele": "淘宝闪购",
    "DingTalk": "钉钉", "Feishu": "飞书", "Lark": "飞书",
    "iQIYI": "爱奇艺", "Youku": "YOUKU", "TencentVideo": "腾讯视频",
    "MangoTV": "芒果TV", "Kuaishou": "快手", "Genshin": "原神",
    "HonorOfKings": "王者荣耀",
    "QuantumultX": "Quantumult X", "Clash": "Clash - Rule Based Proxy",
    "Mihomo": "Clash Mi", "Stash": "Stash", "Surfboard": "Surfboard",
    "Egern": "Egern", "Anywhere": "Anywhere", "SingBox": "sing-box",
    "Surge": "Surge 6", "AdGuard": "AdGuard Ad Blocker for Safari",
    "Spotify": "Spotify", "YouTube": "YouTube", "Netflix": "Netflix",
    "Disney": "Disney+", "HBO": "Max", "Twitter": "X",
    "Facebook": "Facebook", "Instagram": "Instagram",
    "TikTok": "TikTok", "Telegram": "Telegram", "Whatsapp": "WhatsApp",
    "Discord": "Discord", "Reddit": "Reddit", "Twitch": "Twitch",
    "Amazon": "Amazon", "eBay": "eBay", "PayPal": "PayPal",
    "Microsoft": "Microsoft Copilot", "Google": "Google", "Apple": "Apple Store",
    "GitHub": "GitHub", "Notion": "Notion", "Slack": "Slack",
    "Dropbox": "Dropbox", "Outlook": "Microsoft Outlook",
    "Steam": "Steam", "PlayStation": "PlayStation", "Xbox": "Xbox",
    "Adobe": "Acrobat Reader", "OpenAI": "ChatGPT", "Claude": "Claude",
    "Gemini": "Google Gemini", "Wikipedia": "Wikipedia",
    "Pinterest": "Pinterest", "Snapchat": "Snapchat",
    "LinkedIn": "LinkedIn", "Teams": "Microsoft Teams",
    "OneDrive": "Microsoft OneDrive", "iCloud": "iCloud",
    "TestFlight": "TestFlight", "AmazonPrimeVideo": "Prime Video",
    "AppleMusic": "Apple Music", "AppleTV": "Apple TV",
    "GoogleDrive": "Google Drive", "MicrosoftEdge": "Microsoft Edge",
    "12306": "铁路12306", "AcFun": "AcFun", "Adidas": "adidas",
    "Brave": "Brave", "BuBeiDanCi": "不背单词", "华住会": "华住会",
    "agilebits": "1Password", "lkcoffee": "瑞幸咖啡",
    "ddmaicai": "叮咚买菜", "now": "Now TV",
}

# Chinese display names (README headings cover most; these fill gaps).
ZH_NAMES = {
    "ChinaIPs": "中国IP", "China": "中国", "Lan": "局域网",
    "Proxy": "代理", "Direct": "直连", "Global": "全球",
    "WeChat": "微信", "Bilibili": "哔哩哔哩", "BiliBili": "哔哩哔哩",
    "Douyin": "抖音", "QQMusic": "QQ音乐", "NetEaseMusic": "网易云音乐",
    "Alipay": "支付宝", "Taobao": "淘宝", "JD": "京东",
    "Pinduoduo": "拼多多", "Xiaohongshu": "小红书", "RED": "小红书",
    "Zhihu": "知乎", "Weibo": "微博", "Baidu": "百度",
    "Amap": "高德地图", "Meituan": "美团", "DingTalk": "钉钉",
    "Feishu": "飞书", "iQIYI": "爱奇艺", "TencentVideo": "腾讯视频",
    "MangoTV": "芒果TV", "Kuaishou": "快手", "Genshin": "原神",
    "HonorOfKings": "王者荣耀", "12306": "铁路12306",
    "Apple": "苹果", "Microsoft": "微软", "Google": "谷歌",
    "Amazon": "亚马逊", "Tencent": "腾讯", "Alibaba": "阿里巴巴",
    "ByteDance": "字节跳动", "NetEase": "网易", "BaiduMap": "百度地图",
    "Ctrip": "携程", "Didi": "滴滴", "PDD": "拼多多",
    "ChinaMobile": "中国移动", "ChinaTelecom": "中国电信",
    "ChinaUnicom": "中国联通", "ChinaMax": "中国大陆",
    "ChinaMedia": "国内媒体", "ChinaNews": "国内新闻",
    "Game": "游戏", "Games": "游戏", "Video": "视频",
    "Music": "音乐", "Social": "社交", "Shopping": "购物",
    "Finance": "金融", "Bank": "银行", "Education": "教育",
    "Travel": "旅行", "Food": "美食", "Health": "健康",
    "Ai": "AI", "AI": "AI", "Copilot": "Microsoft Copilot",
    "eBay": "eBay", "Yandex": "Yandex", "Akamai": "Akamai",
}


# Subtitle annotations: every card carries one (MagicRule-style).
# Chinese/common name where known, otherwise a proper display name.
SUBTITLES = {
 "ByteDance":"字节跳动域名拦截","UnblockURLinWeChat":"微信解除链接限制（conf）",
 "115":"115网盘","1337x":"1337x 资源站","17173":"17173游戏网","178":"178游戏网",
 "2KGames":"2K Games 游戏","360Cloud":"360云服务","3dm":"3DM游戏网","4399":"4399小游戏",
 "4chan":"4chan 论坛","4Paradigm":"第四范式","51nod":"51Nod 编程","8btc":"巴比特",
 "9News":"9News 新闻","9to5":"9to5Mac 科技新闻","Abema":"ABEMA 视频","AbemaTV":"ABEMA 电视",
 "Accuweather":"AccuWeather 天气","Acer":"宏碁","AcFun":"AcFun 弹幕视频","AdBlock":"广告拦截",
 "AdColony":"AdColony 广告","AdGuardSDNSFilter":"AdGuard DNS 过滤","Adidas":"阿迪达斯",
 "Adobe":"Adobe 软件","AdobeActivation":"Adobe 激活","Afdian":"爱发电","AFP":"法新社",
 "AkamaiCloud":"Akamai 云服务","ALJazeera":"半岛电视台","All4":"Channel 4 视频",
 "AmazonCloud":"亚马逊云服务","AmazonCN":"亚马逊中国","AmazonIP":"亚马逊 IP",
 "AmazonPrimeVideo":"Prime Video 视频","AmazonTrust":"Amazon Trust 证书","AMD":"AMD 芯片",
 "Anaconda":"Anaconda Python","AnandTech":"AnandTech 科技","Android":"安卓",
 "Anime":"动漫","Anthropic":"Anthropic AI","AOL":"AOL 美国在线","Apifox":"Apifox 接口工具",
 "APKCombo":"APKCombo 应用下载","Apkpure":"APKPure 应用下载","AppleDaily":"苹果日报",
 "AppleDev":"Apple 开发者","AppleFirmware":"Apple 固件","AppleHardware":"Apple 硬件",
 "AppleID":"Apple ID 账号","AppleMail":"Apple 邮箱","AppleMedia":"Apple 媒体服务",
 "AppleMusic":"Apple Music 音乐","AppleNews":"Apple News 新闻","AppleProxy":"Apple 代理",
 "AppleTV":"Apple TV 电视","AppStore":"App Store 应用商店","Asahi":"朝日新闻",
 "AsianMedia":"亚洲媒体","Atlassian":"Atlassian 软件","Bahamut":"巴哈姆特",
 "BaiduCloud":"百度云","BardAI":"Bard AI","BBC":"BBC 英国广播","Beats":"Beats 耳机",
 "Bestbuy":"百思买","BesTV":"百视通","BiliBiliIntl":"哔哩哔哩国际版","BlockHttpDNS":"拦截 HTTPDNS",
 "Bloomberg":"彭博社","Blued":"Blued 社交","BMW":"宝马","Bootcss":"Bootstrap 中文网",
 "BrightCove":"Brightcove 视频云","CableTV":"有线电视","Camera360":"Camera360 相机",
 "Canon":"佳能","CBS":"CBS 电视台","CCTV":"央视","ChinaASN":"中国 ASN","ChinaDNS":"中国 DNS",
 "ChinaIPsBGP":"中国 IP BGP","ChinaMaxNoMedia":"中国大陆（无媒体）","ChinaNoMedia":"中国（无媒体）",
 "Chromecast":"Chromecast 投屏","Cisco":"思科","Civitai":"Civitai AI 模型","Claude":"Claude AI",
 "CloudCN":"国内云服务","Cloudflare":"Cloudflare CDN","CloudGlobal":"全球云服务",
 "Clubhouse":"Clubhouse 语音社交","Cnet":"CNET 科技新闻","CNN":"CNN 新闻","Coolapk":"酷安",
 "Crypto":"加密货币","Cryptocurrency":"加密货币","CSDN":"CSDN 开发者社区","Dailymail":"每日邮报",
 "Dailymotion":"Dailymotion 视频","DAZN":"DAZN 体育直播","Deezer":"Deezer 音乐","Dell":"戴尔",
 "Developer":"开发者服务","DiabloIII":"暗黑破坏神3","DigiCert":"DigiCert 证书",
 "DigitalOcean":"DigitalOcean 云服务器","Discord":"Discord 社交","DiscoveryPlus":"Discovery+ 视频",
 "Disney":"迪士尼","Disqus":"Disqus 评论","Docker":"Docker 容器","Download":"下载服务",
 "Dropbox":"Dropbox 云盘","Duckduckgo":"DuckDuckGo 搜索","Duolingo":"多邻国",
 "DynDNS":"DynDNS 动态域名","EA":"EA 游戏","EasyPrivacy":"EasyPrivacy 隐私过滤",
 "Emby":"Emby 媒体服务器","Emojipedia":"Emojipedia 表情百科","Epic":"Epic Games 游戏",
 "Espn":"ESPN 体育","Facebook":"Facebook 社交","Figma":"Figma 设计","FitnessPlus":"Apple Fitness+ 健身",
 "FlipBoard":"Flipboard 新闻","Fox":"Fox 福克斯","FreeCodeCamp":"freeCodeCamp 编程",
 "FuboTV":"FuboTV 电视","GameDownload":"游戏下载","GameDownloadCN":"国内游戏下载",
 "Garena":"Garena 游戏","Gemini":"Google Gemini AI","Gettyimages":"Getty Images 图片",
 "Gigabyte":"技嘉","GitBook":"GitBook 文档","Gitee":"Gitee 码云","GitHub":"GitHub 代码托管",
 "GitLab":"GitLab 代码托管","GlobalMedia":"全球媒体","GlobalScholar":"全球学术",
 "GlobalSign":"GlobalSign 证书","Gog":"GOG 游戏","GoogleDrive":"Google 云端硬盘",
 "GoogleEarth":"Google 地球","GoogleSearch":"Google 搜索","GoogleVoice":"Google Voice 电话",
 "GovCN":"中国政府网站","Gucci":"古驰","HashiCorp":"HashiCorp 工具","HBO":"HBO 电视",
 "HBOAsia":"HBO 亚洲","Hearthstone":"炉石传说","HeroesoftheStorm":"风暴英雄","Heroku":"Heroku 云平台",
 "HiNet":"中华电信 HiNet","HKBN":"香港宽频","Hkgolden":"香港高登论坛","HP":"惠普",
 "HuaweiCloud":"华为云","Huffpost":"赫芬顿邮报","Hulu":"Hulu 视频","IBM":"IBM",
 "iCloud":"iCloud 云服务","iCloudPrivateRelay":"iCloud 私密中继","IMDB":"IMDb 电影数据库",
 "Imgur":"Imgur 图片","Instagram":"Instagram 社交","Intel":"英特尔","iQIYIIntl":"爱奇艺国际版",
 "ITV":"ITV 电视台","Jetbrains":"JetBrains 开发工具","JOOX":"JOOX 音乐","Jquery":"jQuery 库",
 "Jsdelivr":"jsDelivr CDN","KakaoTalk":"KakaoTalk 聊天","Keep":"Keep 健身",
 "KingsoftCloud":"金山云","KKBOX":"KKBOX 音乐","LastFM":"Last.fm 音乐","LastPass":"LastPass 密码管理",
 "LG":"LG 电子","Line":"LINE 聊天","LineTV":"LINE TV 视频","LinkedIn":"LinkedIn 领英",
 "Linux":"Linux 系统","Logitech":"罗技","Mail":"邮箱服务","Mailru":"Mail.ru 邮箱",
 "McDonalds":"麦当劳","MEGA":"MEGA 网盘","MicrosoftEdge":"Microsoft Edge 浏览器",
 "MIUIPrivacy":"MIUI 隐私","Mozilla":"Mozilla 基金会","My5":"My5 视频","Naver":"Naver 韩国门户",
 "NBC":"NBC 电视台","NeteaseCloud":"网易云","Netflix":"Netflix 流媒体","NGA":"NGA 玩家社区",
 "Niconico":"Niconico 弹幕视频","Nike":"耐克","Nikkei":"日经新闻","Nintendo":"任天堂",
 "Notion":"Notion 笔记","Npmjs":"npm 包仓库","NTPService":"NTP 时间服务","Nvidia":"英伟达",
 "NYPost":"纽约邮报","NYTimes":"纽约时报","OKX":"OKX 交易所","OneDrive":"OneDrive 云盘",
 "OnePlus":"一加","OpenAI":"OpenAI","Opera":"Opera 浏览器","OPPO":"OPPO 手机","Oracle":"甲骨文",
 "Oreilly":"O'Reilly 出版","Origin":"Origin 游戏平台","Overcast":"Overcast 播客",
 "Overwatch":"守望先锋","Pandora":"Pandora 音乐","ParamountPlus":"Paramount+ 视频",
 "Patreon":"Patreon 创作者平台","PayPal":"PayPal 支付","PBS":"PBS 电视台","PChome":"PChome 台湾电商",
 "Peacock":"Peacock 视频","Picacg":"哔咔漫画","PikPak":"PikPak 网盘","Pinterest":"Pinterest 图片社交",
 "Pixiv":"Pixiv 插画","PlayStation":"PlayStation 游戏","PPTV":"PPTV 视频","PrimeVideo":"Prime Video 视频",
 "Protonmail":"Proton Mail 邮箱","Python":"Python 编程","Qobuz":"Qobuz 音乐","Qualcomm":"高通",
 "Rakuten":"乐天","Razer":"雷蛇","Reddit":"Reddit 论坛","RemoteDesktop":"远程桌面",
 "Riot":"Riot Games 游戏","Roblox":"Roblox 游戏","Rockstar":"Rockstar Games 游戏",
 "RTHK":"香港电台","Salesforce":"Salesforce CRM","Samsung":"三星","Scholar":"学术搜索",
 "Sectigo":"Sectigo 证书","Shopee":"Shopee 虾皮电商","Shopify":"Shopify 电商","Siri":"Siri 语音助手",
 "Slack":"Slack 协作","SlideShare":"SlideShare 幻灯片","Snap":"Snapchat","Sony":"索尼",
 "SoundCloud":"SoundCloud 音乐","SourceForge":"SourceForge 开源托管","Speedtest":"Speedtest 测速",
 "Spotify":"Spotify 音乐","Stackexchange":"Stack Exchange 问答","Starbucks":"星巴克",
 "StarCraftII":"星际争霸2","Steam":"Steam 游戏平台","SteamCN":"Steam 中国","Stripe":"Stripe 支付",
 "STUN":"STUN 穿透服务","SublimeText":"Sublime Text 编辑器","Supercell":"Supercell 游戏",
 "Synology":"群晖","TapTap":"TapTap 游戏","TCL":"TCL","Teambition":"Teambition 协作",
 "Teams":"Microsoft Teams","TeamViewer":"TeamViewer 远程","Telegram":"Telegram 聊天",
 "TencentCloud":"腾讯云","TeraBox":"TeraBox 网盘","Tesla":"特斯拉","TestFlight":"TestFlight 测试",
 "ThomsonReuters":"汤森路透","Threads":"Threads 社交","TIDAL":"TIDAL 音乐","TikTok":"TikTok 短视频",
 "Tmdb":"TMDB 影视数据库","TruthSocial":"Truth Social 社交","Tumblr":"Tumblr 博客","TVB":"TVB 电视台",
 "Twitch":"Twitch 直播","Twitter":"Twitter / X","UBI":"育碧","Ubisoft":"育碧","Ubuntu":"Ubuntu 系统",
 "UC":"UC 浏览器","Udacity":"Udacity 课程","UKMedia":"英国媒体","Unity":"Unity 游戏引擎",
 "USMedia":"美国媒体","Vercel":"Vercel 云平台","Verisign":"Verisign 证书","Verizon":"Verizon 电信",
 "Vimeo":"Vimeo 视频","VISA":"Visa 支付","Vivo":"vivo 手机","VK":"VK 社交","VOA":"美国之音",
 "W3schools":"W3Schools 教程","Wanfang":"万方数据","Westerndigital":"西部数据","WeTV":"WeTV 视频",
 "Whatsapp":"WhatsApp 聊天","Wikimedia":"维基媒体","WildRift":"英雄联盟手游","WIX":"Wix 建站",
 "Wordpress":"WordPress 建站","WorldofWarcraft":"魔兽世界","Xbox":"Xbox 游戏","YouTube":"YouTube 视频",
 "YouTubeMusic":"YouTube Music 音乐","Zalo":"Zalo 聊天","Zendesk":"Zendesk 客服","Zoho":"Zoho 办公",
 "Advertising":"去广告","AdvertisingLite":"去广告精简版","Game":"游戏","ChinaIPs":"中国IP",
 "Copilot":"Microsoft Copilot","eBay":"eBay 电商","Yandex":"Yandex","Akamai":"Akamai CDN",
 "airbnb":"Airbnb 爱彼迎","aliyun":"阿里云","aliyun-drive":"阿里云盘","alphabet":"Alphabet 谷歌母公司",
 "amap":"高德地图","anker":"安克","archive":"Internet Archive 档案馆","asus":"华硕",
 "autodesk":"欧特克","aws":"AWS 亚马逊云","azure":"Microsoft Azure 云","bandcamp":"Bandcamp 音乐",
 "bangumi":"Bangumi 番组计划","bilibili-cdn":"哔哩哔哩 CDN","bilibili-game":"哔哩哔哩游戏",
 "bitwarden":"Bitwarden 密码管理","blender":"Blender 三维软件","blogspot":"Blogspot 博客",
 "booking":"Booking.com 订房","canva":"Canva 设计","chaoxing":"超星学习通","chegg":"Chegg 学习",
 "chesscom":"Chess.com 国际象棋","chinapost":"中国邮政","chinaz":"站长之家","cisco":"思科",
 "cnbeta":"cnBeta 科技新闻","cnblogs":"博客园","codeberg":"Codeberg 代码托管","codecademy":"Codecademy 编程",
 "codeforces":"Codeforces 编程竞赛","colorfulclouds":"彩云天气","comfy":"ComfyUI",
 "coursera":"Coursera 课程","cowtransfer":"奶牛快传","craigslist":"Craigslist 分类信息",
 "creative commons":"知识共享","creative-commons":"知识共享","ctrip":"携程","ctyun":"天翼云",
 "curseforge":"CurseForge 模组","cursor":"Cursor 编辑器","dcard":"Dcard 台湾论坛",
 "debian":"Debian 系统","deepseek":"DeepSeek AI","deppon":"德邦快递","deviantart":"DeviantArt 艺术社区",
 "dewu":"得物","discourse":"Discourse 论坛","discuz":"Discuz! 论坛","dji":"大疆","dnspod":"DNSPod",
 "dongchedi":"懂车帝","doubao":"豆包 AI","dribbble":"Dribbble 设计","duckduckgo":"DuckDuckGo 搜索",
 "dw":"德国之声","economist":"经济学人","edx":"edX 课程","elsevier":"爱思唯尔","envato":"Envato 素材",
 "epicgames":"Epic Games 游戏","eset":"ESET 安全","evernote":"印象笔记","f-droid":"F-Droid 应用商店",
 "facebook-dev":"Facebook 开发者","fandom":"Fandom 粉丝维基","fastly":"Fastly CDN","fedora":"Fedora 系统",
 "feedly":"Feedly 阅读器","feishu":"飞书","figma":"Figma 设计","firebase":"Firebase 云服务",
 "firefox":"Firefox 火狐浏览器","flickr":"Flickr 图片","flutter":"Flutter 开发框架",
 "fontawesome":"Font Awesome 图标","forbes":"福布斯","formula1":"F1 赛车","fqnovel":"番茄小说",
 "framer":"Framer 设计","ft":"金融时报","futu":"富途证券","gamersky":"游民星空","gandi":"Gandi 域名",
 "ganji":"赶集网","geetest":"极验验证","gfycat":"Gfycat 动图","github-copilot":"GitHub Copilot",
 "gitlab":"GitLab 代码托管","godaddy":"GoDaddy 域名","goodreads":"Goodreads 图书","golang":"Go 语言",
 "google-play":"Google Play 商店","google-scholar":"Google 学术","groq":"Groq AI","guokr":"果壳",
 "habr":"Habr 科技社区","haier":"海尔","haskell":"Haskell 编程","hcaptcha":"hCaptcha 验证",
 "headhunter":"猎聘","hetzner":"Hetzner 云服务器","hikvision":"海康威视","hisense":"海信",
 "hm":"H&M","homebrew":"Homebrew 包管理","homedepot":"家得宝","honor":"荣耀","hotstar":"Hotstar 视频",
 "hsbc":"汇丰银行","huawei-dev":"华为开发者","huaweicloud":"华为云","huggingface":"Hugging Face AI",
 "hujiang":"沪江网校","humblebundle":"Humble Bundle 游戏包","huobi":"火币","hypergryph":"鹰角网络",
 "ieee":"IEEE","iina":"IINA 播放器","imagebam":"ImageBam 图床","imgbb":"ImgBB 图床",
 "inoreader":"Inoreader 阅读器","insider":"Insider 新闻","intel-dev":"英特尔开发者",
 "internet-archive":"Internet Archive 档案馆","intuit":"Intuit 财务软件","ipip":"IPIP 定位",
 "itchio":"itch.io 游戏","itunes":"iTunes","java":"Java 编程","jd":"京东","jetbrains-ai":"JetBrains AI",
 "jiemian":"界面新闻","jinshuju":"金数据","jlc":"嘉立创","jtexpress":"极兔速递","jushuitan":"聚水潭",
 "kaggle":"Kaggle 数据竞赛","kakao":"Kakao","kaspersky":"卡巴斯基","kernel":"Linux 内核",
 "khanacademy":"可汗学院","kick":"Kick 直播","kindle":"Kindle 阅读","kingkonglive":"金刚直播",
 "kodi":"Kodi 媒体中心","konami":"科乐美","koolearn":"新东方在线","kraken":"Kraken 交易所",
 "kuaikan":"快看漫画","kucoin":"KuCoin 交易所","kugou":"酷狗音乐","kurogames":"库洛游戏",
 "kuwo":"酷我音乐","lagou":"拉勾招聘","landian":"蓝点网","lanzou":"蓝奏云","lark":"飞书",
 "lark-global":"Lark 飞书国际版","letsencrypt":"Let's Encrypt 证书","lianjia":"链家",
 "libgen":"Library Genesis 图书","liepin":"猎聘","linuxdo":"LINUX DO 社区","lizhi":"荔枝播客",
 "localbitcoins":"LocalBitcoins 交易","louisvuitton":"路易威登","ltn":"自由时报","mafengwo":"马蜂窝",
 "manhuagui":"漫画柜","manhuaren":"漫画人","manus":"Manus AI","mapbox":"Mapbox 地图",
 "marvel":"漫威","mastercard":"万事达卡","masterclass":"MasterClass 课程","matrix":"Matrix 通讯",
 "mdn":"MDN 开发文档","medium":"Medium 博客","midea":"美的","mihoyo":"米哈游","mihoyo-cn":"米哈游",
 "miniso":"名创优品","misskey":"Misskey 社交","mit":"麻省理工学院","mixi":"mixi 社交",
 "mobile01":"Mobile01 论坛","mongodb":"MongoDB 数据库","momo":"陌陌","msn":"MSN 门户",
 "mubi":"MUBI 电影","muji":"无印良品","musixmatch":"Musixmatch 歌词","nationalgeographic":"国家地理",
 "neowin":"Neowin 科技新闻","netcup":"netcup 云服务器","netlify":"Netlify 云平台","neuralink":"Neuralink 脑机",
 "newegg":"新蛋","newgrounds":"Newgrounds 创作社区","nginx":"Nginx 服务器","ngrok":"ngrok 内网穿透",
 "nhk":"NHK 日本放送","nixos":"NixOS 系统","nodejs":"Node.js","nodeseek":"NodeSeek 社区",
 "nordvpn":"NordVPN","nowcoder":"牛客网","nyaa":"Nyaa 资源站","oculus":"Oculus VR",
 "okjike":"即刻","ookla-speedtest":"Speedtest 测速","openstreetmap":"OpenStreetMap 地图",
 "openweather":"OpenWeather 天气","openwrt":"OpenWrt 路由系统","oschina":"开源中国",
 "osu":"osu! 音游","ozon":"Ozon 电商","panasonic":"松下","pastebin":"Pastebin 文本分享",
 "pearson":"培生教育","perl":"Perl 编程","perplexity":"Perplexity AI","petrochina":"中国石油",
 "pgyer":"蒲公英分发","pingcap":"PingCAP 数据库","pixhost":"Pixhost 图床","playboy":"花花公子",
 "plex":"Plex 媒体服务器","plutotv":"Pluto TV 电视","pocketcasts":"Pocket Casts 播客","poe":"Poe AI",
 "postimages":"Postimages 图床","proquest":"ProQuest 学术","ptt":"PTT 台湾论坛","pubg":"PUBG 游戏",
 "qcc":"企查查","qcloud":"腾讯云","qianxin":"奇安信","qihoo360":"360","qimao":"七猫小说",
 "qingtingfm":"蜻蜓FM","qiniu":"七牛云","qnap":"威联通","quora":"Quora 问答","qwant":"Qwant 搜索",
 "qweather":"和风天气","radiko":"radiko 广播","readthedocs":"Read the Docs 文档","redhat":"红帽",
 "redis":"Redis 数据库","renren":"人人网","reuters":"路透社","rumble":"Rumble 视频","rust":"Rust 编程",
 "rutracker":"RuTracker 资源站","safepal":"SafePal 钱包","sakurafrp":"SakuraFrp 内网穿透",
 "sberbank":"俄罗斯联邦储蓄银行","scala":"Scala 编程","sci-hub":"Sci-Hub 学术","sciencedirect":"ScienceDirect 学术",
 "scmp":"南华早报","segmentfault":"SegmentFault 思否","sentry":"Sentry 监控","setapp":"Setapp 应用订阅",
 "shanbay":"扇贝单词","shuqi":"书旗小说","signal":"Signal 聊天","sinopec":"中国石化",
 "skillshare":"Skillshare 课程","sky":"Sky 电视","skyworth":"创维","snapcraft":"Snapcraft 软件包",
 "snk":"SNK 游戏","softbank":"软银","sogou":"搜狗","spacex":"SpaceX","spotify":"Spotify 音乐",
 "springer":"施普林格学术","squareup":"Square 支付","sslcom":"SSL.com 证书","stackexchange":"Stack Exchange 问答",
 "standardchartered":"渣打银行","steamunlocked":"SteamUnlocked 游戏","sto-express":"申通快递",
 "streamable":"Streamable 视频","subscene":"Subscene 字幕","suishouji":"随手记","swift":"Swift 编程",
 "taboola":"Taboola 广告","taihe":"太合音乐","tailscale":"Tailscale 组网","take-two":"Take-Two 游戏",
 "target":"Target 塔吉特","taylorfrancis":"泰勒-弗朗西斯学术","teamspeak":"TeamSpeak 语音",
 "tencent-dev":"腾讯开发者","tencent-games":"腾讯游戏","termux":"Termux 终端","tex":"TeX 排版",
 "tgbus":"电玩巴士","theguardian":"卫报","theinitium":"端传媒","thesun":"太阳报","thetimes":"泰晤士报",
 "tianyancha":"天眼查","tinyurl":"TinyURL 短链接","tor":"Tor 匿名网络","torproject":"Tor 项目",
 "trae":"Trae 编辑器","trello":"Trello 看板","trustwallet":"Trust Wallet 钱包","tubi":"Tubi 视频",
 "tutanota":"Tuta 邮箱","twilio":"Twilio 通讯","uber":"Uber 优步","ubiquiti":"Ubiquiti 网络设备",
 "udemy":"Udemy 课程","udn":"联合新闻网","umeng":"友盟","unitychina":"Unity 中国","upai":"又拍云",
 "v2ray":"V2Ray","vaptcha":"VAPTCHA 验证","vercel":"Vercel 云平台","vgtime":"VGtime 游戏时光",
 "viber":"Viber 聊天","viu":"Viu 视频","vmware":"VMware 虚拟化","vodafone":"沃达丰",
 "volcengine":"火山引擎","volvo":"沃尔沃","vpngate":"VPN Gate","vrchat":"VRChat","vultr":"Vultr 云服务器",
 "wallhaven":"Wallhaven 壁纸","walmart":"沃尔玛","wangsu":"网宿科技","wanmei":"完美世界",
 "wargaming":"Wargaming 游戏","wasu":"华数传媒","webex":"Webex 会议","webflow":"Webflow 建站",
 "weiphone":"威锋网","wenshushu":"文叔叔文件传输","wholefoodsmarket":"全食超市","wikidot":"Wikidot 维基",
 "wikihow":"wikiHow 指南","wildberries":"Wildberries 电商","windsurf":"Windsurf 编辑器",
 "windy":"Windy 天气","wink":"Wink 智能家居","winline":"Winline 博彩","wise":"Wise 汇款",
 "wjx":"问卷星","wps":"WPS 办公","wsj":"华尔街日报","wwe":"WWE 摔角","x":"X 社交","xai":"xAI",
 "xda":"XDA 开发者论坛","xhamster":"xHamster","xiaoheihe":"小黑盒","xiaomi-ai":"小米 AI",
 "xiaomi-iot":"小米 IoT","xiaoyuzhou":"小宇宙播客","ximalaya":"喜马拉雅","xnxx":"XNXX",
 "xvideos":"XVideos","yahoo":"雅虎","ycombinator":"Y Combinator","ynet":"Ynet 新闻",
 "yostar":"悠星","youporn":"YouPorn","yuewen":"阅文集团","yuketang":"雨课堂","yundaex":"韵达快递",
 "yy":"YY 直播","z-library":"Z-Library 图书","zaobao":"联合早报","zeplin":"Zeplin 设计协作",
 "zhihu":"知乎","zhubajie":"猪八戒网","ziroom":"自如租房","zoom":"Zoom 会议","zotero":"Zotero 文献管理",
 "zscaler":"Zscaler 安全","zte":"中兴","zto-express":"中通快递","zuoyebang":"作业帮","zynga":"Zynga 游戏",
 "ACG":"动漫游戏","AndroidDownload":"Android 应用下载","Antivirus":"杀毒与安全软件",
 "AppleAPNs":"Apple APNs 推送","AppleCDN":"Apple CDN","AppleDirect":"Apple 直连",
 "Brave":"Brave 浏览器","BuBeiDanCi":"不背单词","ChinaGame":"中国游戏",
 "Communication":"通信服务","Container":"容器与云原生","DDNS":"动态域名解析",
 "DoH":"加密 DNS","ECommerce":"电子商务","GlobalAI":"全球 AI",
 "GlobalCDN":"全球 CDN 服务","GlobalGame":"全球游戏","GlobalNetDisk":"全球网盘服务",
 "IPFS":"IPFS 分布式存储","MicrosoftProxy":"Microsoft 代理","Novel":"网络小说",
 "PasswordManager":"密码管理","RemoteControl":"远程控制",
 "SocialMediaGlobal":"全球社交媒体","URLShortener":"URL 短链接",
 "VoIP":"VoIP 通信","WebArchive":"网络存档","WikiCN":"中文百科",
 "agilebits":"1Password 密码管理","lkcoffee":"瑞幸咖啡","ddmaicai":"叮咚买菜",
 "now":"Now TV 电视","xai":"Grok / xAI","IPTVMainland":"IPTV 中国大陆地区",
 "IPTVOther":"IPTV 全球","bytedance-ai-!cn":"字节跳动国际 AI",
 "showtimeanytime":"Showtime 流媒体","singtaonewscorp":"星岛日报",
 "华住会":"华住会去广告",
}

_SUFFIX_ZH = [("Cloud","云服务"),("Music","音乐"),("Video","视频"),("TV","电视"),
 ("Game","游戏"),("Games","游戏"),("News","新闻"),("Mail","邮箱"),("Drive","云盘"),
 ("Pay","支付"),("Bank","银行"),("Chat","聊天"),("Live","直播"),("Reader","阅读"),
 ("Player","播放器"),("Browser","浏览器"),("Search","搜索"),("Maps","地图"),
 ("Map","地图"),("Wallet","钱包"),("Store","商店"),("Shop","购物"),("Home","家居"),
 ("Health","健康"),("Finance","金融"),("Travel","旅行"),("Food","美食"),
 ("Education","教育"),("Media","媒体"),("Social","社交"),("AI","AI")]

def _humanize(name: str) -> str:
    s = name.replace("_", " ").replace("-", " ").strip()
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", s)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if s == s.lower():
        s = " ".join(w if w.isdigit() else w[:1].upper()+w[1:]
                     for w in s.split(" "))
    return s or name

def subtitle(name: str) -> str:
    """Annotation shown under every card name."""
    clean = _clean(name)
    if clean in SUBTITLES:
        return SUBTITLES[clean]
    if clean in ZH_NAMES:
        return ZH_NAMES[clean]
    if name in SUBTITLES:
        return SUBTITLES[name]
    if re.search(r"[\u4e00-\u9fff]", clean):
        return clean
    low = clean.lower()
    for suf, zh in (("ads", "去广告"), ("simplify", "净化"),
                    ("filter", "过滤"), ("block", "拦截")):
        if low.endswith(suf) and len(clean) > len(suf):
            base = clean[:len(clean)-len(suf)].strip("_- ")
            return subtitle(base) + " " + zh
    for suf, zh in _SUFFIX_ZH:
        if clean.endswith(suf) and len(clean) > len(suf) + 1:
            base = clean[:-len(suf)]
            b = SUBTITLES.get(base) or ZH_NAMES.get(base)
            if b:
                return b.rstrip("云服务") + zh if zh == "云服务" else b + zh
    return _humanize(clean)

# Icon overrides: cached matches that are the wrong product
# (Yandex matched Yandex Mail) or generic names that matched a
# random app (Proxy/Direct/China/Global) -> letter instead.
ICON_OVERRIDES = {
    "Yandex": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/3c/31/a1/3c31a178-bb8d-7b8a-2a95-f8d4f8e19658/AppIcon-0-0-1x_U007emarketing-0-6-0-0-85-220.png/100x100bb.jpg",
    "Proxy": "", "Direct": "", "China": "", "Global": "", "Lan": "",
    # Wrong favicons derived from CDN/infrastructure domains.
    "blockAppleUpdate": "", "ssrcloud": "", "comfy-ui-launcher": "",
    "feishu": "https://www.feishu.cn/favicon.ico",
    "lark-global": "https://www.larksuite.com/favicon.ico",
    "debian": "https://www.debian.org/favicon.ico",
    "oschina": "https://www.oschina.net/favicon.ico",
    # 2kgames.com/favicon.ico redirects to homepage HTML (letter
    # fallback); official 2k.com homepage icon instead.
    "2KGames": "https://assets.2k.com/1a6ngf98576c/6kwxRrfZJukhNb1IVQQ1ej/6cadad09ca1cb84e5c2e138851387cc7/favicon-96x96.png",
    "SingBox": "https://sing-box.sagernet.org/assets/icon.svg",
    "Stash": "https://stash.ws/icon.png",
    # Wrong favicons from lookalike domains (guard.me / easy.me /
    # china.com / apple-dns.net are not these projects) and
    # generic names that matched Apple Mail / China Mobile.
    "AdGuardSDNSFilter": "https://adguard.com/favicon.ico",
    "EasyPrivacy": "",
    "ChinaMax": "", "ChinaMaxNoIP": "", "ChinaMaxNoMedia": "",
    "ChinaNoMedia": "",
    "Mail": "", "Mailru": "https://mail.ru/favicon.ico",
    "mailcom": "",
    "iCloudPrivateRelay": "https://www.icloud.com/favicon.ico",
    "apple-intelligence": "https://www.apple.com/favicon.ico",
    # Own YouTube enhancement card -> official YouTube artwork.
    "RuleHub-YouTube": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/01/77/e7/0177e7c3-4911-c8e3-3a9f-c3b4c25ccad0/logo_youtube_2024_q4_color-0-0-1x_U007emarketing-0-0-0-7-0-0-0-85-220.png/100x100bb.jpg",
    # Official Huazhu artwork (from the upstream module header).
    "华住会": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/f9/29/b7/f929b755-1557-1574-6109-6cc4b48e8b3e/AppIcon-0-1x_U007ephone-0-11-0-85-220-0.png/100x100bb.jpg",
    # xingjiu29 (杏九) apps: official artwork from module headers.
    "亚朵": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/58/78/a0/5878a08c-7029-db0b-12f6-b578c6562680/AppIcon-0-0-1x_U007ephone-0-1-0-85-220.png/100x100bb.jpg",
    "星巴克": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/de/51/8f/de518f37-1ede-e760-37f8-8d9108d487ba/AppIcon-0-0-1x_U007ephone-0-1-0-sRGB-85-220.png/100x100bb.jpg",
    "沃尔玛": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/d0/60/15/d06015f7-a134-6d33-9b58-96d5cb40778d/AppIconHolidays-0-0-1x_U007epad-0-1-0-85-220.png/100x100bb.jpg",
    "海底捞": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a9/13/e0/a913e089-473d-275f-7b8c-fb7a886485a3/AppIcon-0-0-1x_U007emarketing-0-8-0-85-220.png/100x100bb.jpg",
    "挖煤姬": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/a5/00/d2/a500d2d7-8be6-c418-e1ed-cba7a66de0ac/AppIcon-0-0-1x_U007epad-0-9-0-85-220.png/100x100bb.jpg",
    "拍机堂": "https://is1-ssl.mzstatic.com/image/thumb/Purple211/v4/72/39/3d/72393d27-57da-5f9e-81c3-a52b48348502/OPTAppStore-0-0-1x_U007ephone-0-1-0-85-220.png/100x100bb.jpg",
    "foodpanda": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/8d/55/cc/8d55cc68-daf8-569c-0684-05158e5fb87a/AppIcon-0-0-1x_U007ephone-0-1-0-85-220.png/100x100bb.jpg",
    "3HK": "https://is1-ssl.mzstatic.com/image/thumb/Purple221/v4/7d/1c/c2/7d1cc281-fd2e-7e9f-cec0-0d7701db434b/AppIcon-0-0-1x_U007emarketing-0-11-0-0-0-85-220.png/100x100bb.jpg",
    # Aggregate categories: no single app icon, letter fallback
    # instead of a random same-named app.
    "ACG": "", "AndroidDownload": "", "Antivirus": "",
    "AppleAPNs": "", "AppleCDN": "", "AppleDirect": "",
    "ChinaGame": "", "Communication": "", "Container": "",
    "DDNS": "", "DoH": "", "ECommerce": "", "GlobalAI": "",
    "GlobalCDN": "", "GlobalGame": "", "GlobalNetDisk": "",
    "MicrosoftProxy": "", "Novel": "", "PasswordManager": "",
    "RemoteControl": "", "SocialMediaGlobal": "",
    "URLShortener": "", "VoIP": "", "WebArchive": "", "WikiCN": "",
}

_TYPE_MAP = {"DOMAIN": "HOST", "DOMAIN-SUFFIX": "HOST-SUFFIX",
             "DOMAIN-KEYWORD": "HOST-KEYWORD", "IP-CIDR6": "IP6-CIDR",
             "IP6-CIDR": "IP6-CIDR", "HOST": "HOST",
             "HOST-SUFFIX": "HOST-SUFFIX", "HOST-KEYWORD": "HOST-KEYWORD",
             "IP-CIDR": "IP-CIDR", "IP-ASN": "IP-ASN",
             "URL-REGEX": "URL-REGEX", "USER-AGENT": "USER-AGENT",
             "PROCESS-NAME": "PROCESS-NAME", "GEOIP": "GEOIP",
             "MATCH": "MATCH", "FINAL": "FINAL"}
_TYPE_ORDER = ["HOST", "HOST-SUFFIX", "HOST-KEYWORD", "IP-CIDR",
               "IP6-CIDR", "IP-ASN", "URL-REGEX", "USER-AGENT",
               "PROCESS-NAME", "GEOIP", "MATCH", "FINAL"]


_ARRS_TYPES = {"0": "IP-CIDR", "1": "IP6-CIDR", "2": "HOST-SUFFIX",
               "3": "HOST-KEYWORD", "4": "PROCESS-NAME"}
_JSON_TYPES = {"domain": "HOST", "domain_suffix": "HOST-SUFFIX",
               "domain_keyword": "HOST-KEYWORD",
               "domain_regex": "URL-REGEX", "ip_cidr": "IP-CIDR"}
_YAML_SET_TYPES = {"domain_set": "HOST",
                   "domain_suffix_set": "HOST-SUFFIX",
                   "domain_keyword_set": "HOST-KEYWORD",
                   "ip_cidr_set": "IP-CIDR"}


def rule_types(path: Path) -> list:
    """Rule-type tags present in a list file (HOST/IP-CIDR/...),
    whatever the platform format: TYPE,value lines, Anywhere
    .arrs type IDs, SingBox JSON keys, Egern *_set keys."""
    found = set()
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    if suffix == ".json":
        try:
            doc = json.loads(text)
        except ValueError:
            doc = {}
        for rule in doc.get("rules", []):
            if isinstance(rule, dict):
                for key, values in rule.items():
                    if key in _JSON_TYPES and values:
                        found.add(_JSON_TYPES[key])
        return [t for t in _TYPE_ORDER if t in found]
    for line in text.splitlines():
        s = line.strip().lstrip("- ").strip().strip("'\"")
        if not s or s.startswith(("#", "//")):
            continue
        if suffix in (".arrs", ".amrs"):
            head = s.split(",", 1)[0].strip()
            if head in _ARRS_TYPES:
                found.add(_ARRS_TYPES[head])
            continue
        key = s.split(":", 1)[0].strip()
        if key in _YAML_SET_TYPES:
            found.add(_YAML_SET_TYPES[key])
            continue
        head = s.split(",", 1)[0].strip().upper()
        if head in _TYPE_MAP:
            found.add(_TYPE_MAP[head])
    return [t for t in _TYPE_ORDER if t in found]


def zh_name(root: Path, name: str) -> str:
    if name in SUBTITLES:
        return SUBTITLES[name]
    if name in ZH_NAMES:
        return ZH_NAMES[name]
    for platform in DISK_PLATFORMS:
        readme = root / "rule" / platform / name / "README.md"
        if readme.is_file():
            try:
                head = readme.read_text(encoding="utf-8",
                                        errors="replace")[:300]
            except OSError:
                continue
            m = re.search(r"^#\s*(.+)$", head, re.M)
            if m:
                title = re.sub(r"^[^\w\u4e00-\u9fff]+", "",
                               m.group(1)).strip()
                if re.search(r"[\u4e00-\u9fff]", title):
                    return title
    return subtitle(name)

_GENERIC_SUFFIX = {"messenger", "mobile", "app", "music", "shopping",
                   "video", "videos", "tv", "plus", "official", "lite",
                   "go", "play", "client", "browser", "mail", "drive",
                   "cloud", "pay", "wallet", "reader", "player", "live",
                   "streaming", "and", "podcasts", "podcast", "free",
                   "for", "ios", "iphone", "ipad", "hd", "one", "home",
                   "connect", "account", "the", "with", "your", "online",
                   "selling", "by", "anthropic", "&"}


def count_rules(path: Path) -> int:
    """Count actual rules, per format -- structural lines are not
    rules (Anywhere name=, YAML payload:/*_set: keys, SingBox
    JSON braces/keys used to inflate derived-platform counts).
    - .json (SingBox): sum of the rule arrays.
    - .yaml: payload/set items ("- ...") only.
    - .arrs/.amrs (Anywhere): "<type-id>, ..." lines only.
    - everything else: non-empty, non-comment lines, minus
      [section] headers and hostname= module lines."""
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    if suffix == ".json":
        try:
            doc = json.loads(text)
        except ValueError:
            return 0
        n = 0
        for rule in doc.get("rules", []):
            if isinstance(rule, dict):
                n += sum(len(v) for v in rule.values()
                         if isinstance(v, list))
        return n
    n = 0
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "//")):
            continue
        if suffix in (".yaml", ".yml"):
            if s.startswith("- "):
                n += 1
        elif suffix in (".arrs", ".amrs"):
            if re.match(r"\d+\s*,", s):
                n += 1
        elif s.startswith("[") and s.endswith("]"):
            continue
        elif re.match(r"hostname\s*=", s, re.I):
            continue
        else:
            n += 1
    return n


def service_files(root: Path, svc_dir: Path) -> list:
    files = []
    for f in sorted(svc_dir.iterdir()):
        if not f.is_file() or f.name == "README.md":
            continue
        files.append({
            "path": f.relative_to(root).as_posix(),
            "rules": count_rules(f),
        })
    return files


def scan_rules(root: Path) -> list:
    """One entry per service, files grouped by platform."""
    by_name: dict = {}
    rule_dir = root / "rule"

    def add(name, platform, extra, files):
        # Case-insensitive: HiNet (main) and hinet (Extra) are one
        # service; two same-name cards only confuse. The non-Extra
        # spelling wins as the display name.
        entry = by_name.setdefault(name.lower(),
                                   {"name": name, "extra": extra,
                                    "files": {}})
        if not extra:
            entry["name"] = name
        entry["extra"] = entry["extra"] and extra
        entry_platform = "Mihomo" if platform in (
            "Clash", "Mihomo") else platform
        entry["files"].setdefault(entry_platform, []).extend(files)

    for platform in DISK_PLATFORMS:
        plat_dir = rule_dir / platform
        if plat_dir.is_dir():
            for f in sorted(plat_dir.iterdir()):
                # Top-level AdBlock.* in every format (.yaml/.json/
                # .arrs derived copies were invisible to the index).
                if f.is_file() and f.suffix in (
                        ".list", ".txt", ".yaml", ".json", ".arrs"):
                    if f.stem == "Example":
                        continue  # commented template, 0 rules
                    add(f.stem, platform, False, [{
                        "path": f.relative_to(root).as_posix(),
                        "rules": count_rules(f)}])
            top_names = {d.name for d in plat_dir.iterdir() if d.is_dir()}
            for svc_dir in sorted(plat_dir.iterdir()):
                if svc_dir.is_dir():
                    files = service_files(root, svc_dir)
                    if files:
                        add(svc_dir.name, platform, False, files)
                    # Nested category services (Cloud/*, Game/*,
                    # Assassin'sCreed/*) were invisible on the site.
                    # Skip variants that duplicate a top-level
                    # service (AdGuardSDNSFilter/Direct) and test
                    # variants (ChinaIPs/ChinaIPsTest).
                    for sub in sorted(svc_dir.iterdir()):
                        if not sub.is_dir():
                            continue
                        if sub.name in top_names or \
                                sub.name.endswith("Test"):
                            continue
                        sub_files = service_files(root, sub)
                        if sub_files:
                            add(sub.name, platform, False, sub_files)
        extra_dir = rule_dir / "Extra" / platform
        if extra_dir.is_dir():
            for bucket_dir in sorted(extra_dir.iterdir()):
                if not bucket_dir.is_dir():
                    continue
                for svc_dir in sorted(bucket_dir.iterdir()):
                    if svc_dir.is_dir():
                        files = service_files(root, svc_dir)
                        if files:
                            add(svc_dir.name, platform, True, files)
    services = sorted(by_name.values(),
                      key=lambda s: (s["extra"], s["name"].lower()))
    for s in services:
        # Drop zero-rule files (ChinaASN/MOOMusic on clients that
        # cannot express IP-ASN/USER-AGENT): an empty download is
        # worse than hiding that client for the service. Also
        # drop byte-identical duplicates under the same basename
        # (Assassin'sCreed nested under both Assassin'sCreed/ and
        # Game/ showed as two identical variant chips).
        for platform, files in list(s["files"].items()):
            kept, seen = [], {}
            for f in files:
                if not f["rules"]:
                    continue
                if any(k["path"] == f["path"] for k in kept):
                    continue
                base = f["path"].rsplit("/", 1)[-1]
                if base in seen:
                    def body(rel):
                        try:
                            return [ln.strip() for ln in
                                    (root / rel).read_text(
                                        encoding="utf-8",
                                        errors="replace").splitlines()
                                    if ln.strip() and not
                                    ln.strip().startswith("#")]
                        except OSError:
                            return None
                    # Same rules, only header dates differ.
                    if body(f["path"]) == body(seen[base]):
                        continue
                seen.setdefault(base, f["path"])
                kept.append(f)
            if kept:
                s["files"][platform] = kept
            else:
                del s["files"][platform]
        s["files"] = {p: s["files"][p] for p in PLATFORMS
                      if p in s["files"]}
        s["zh"] = zh_name(root, s["name"])
        primary = None
        for p in PLATFORMS:
            files = s["files"].get(p) or []
            primary = next((f for f in files
                            if f["path"].endswith(".list")),
                           files[0] if files else None)
            if primary:
                break
        s["types"] = rule_types(root / primary["path"]) if primary else []
    return services


_DESC_KEYWORDS = ("广告", "净化", "去除", "移除", "解锁", "重定向",
                  "增强", "简化", "开屏", "弹窗", "会员", "水印")

# Descriptions the header inference gets wrong (enhancement entries
# whose script mechanism reads as purification, an app whose name
# contains 水印 but whose rule blocks an ad endpoint).
_DESC_OVERRIDES = {
    "cookies": "获取cookie&token合集",
    "微信解除链接限制": "解除微信链接限制",
    "UnblockURLinWeChat": "解除微信链接限制",
    "今日水印相机": "拦截广告请求",
    "TFDownload": "解决国区TF无法下载某些应用",
}


def _short_desc(text: str, limit: int = 30) -> str:
    text = re.sub(r"\s+", " ", text).strip(" 。")
    if len(text) <= limit:
        return text
    cut = text[:limit]
    if "（" in cut and "）" not in cut[cut.rindex("（"):]:
        cut = cut[:cut.rindex("（")]
    for sep in ("，", "、", "；", ","):
        if sep in cut[12:]:
            return cut[:cut.rindex(sep)]
    return cut.rstrip() + "…"


def rewrite_desc(path: Path) -> str:
    """One-line function description for a rewrite snippet, taken
    from its header comments (@Function / #!desc / @ScriptName);
    when the header says nothing, inferred from section comments,
    the file name and the rule actions inside."""
    if path.stem in _DESC_OVERRIDES:
        return _DESC_OVERRIDES[path.stem]
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "重写规则"
    head = text[:6000]
    m = re.search(r"@Function\s+(.+)", head)
    if m and "共享表格" not in m.group(1) and \
            re.search(r"[一-鿿]", m.group(1)):
        return _short_desc(m.group(1))
    m = re.search(r"^#!desc\s*=\s*(.+)", head, re.M)
    if m and any(k in m.group(1) for k in _DESC_KEYWORDS):
        return _short_desc(m.group(1))
    m = re.search(r"^#!name\s*=\s*(.+)", head, re.M)
    if m and any(k in m.group(1) for k in _DESC_KEYWORDS):
        return _short_desc(m.group(1))
    m = re.search(r"@(?:ScriptName|Name)\s+(.+)", head)
    if m:
        name = re.sub(r"\[(?:墨鱼版|墨鱼整理版)\]", "", m.group(1)).strip()
        if name and name.lower() != path.stem.lower() and \
                re.search(r"[一-鿿]", name):
            return _short_desc(name)
    comments = "\n".join(
        line for line in text.splitlines()
        if line.strip().startswith(("#", "//")))
    tags = []
    if re.search(r"伪装.{0,8}(?:VIP|Premium|会员)|解锁(?:会员|VIP)", comments):
        tags.append("解锁会员")
    if "开屏" in comments:
        tags.append("去开屏广告")
    if "信息流" in comments:
        tags.append("信息流广告")
    if "弹窗" in comments:
        tags.append("去弹窗")
    if "水印" in comments:
        tags.append("去水印")
    if "净化" in comments or "Simplify" in path.stem:
        tags.append("界面净化")
    # A 302 alongside reject/script rules is ad blocking by
    # redirect (横店电影小程序/知乎), not a redirect feature.
    if (re.search(r"url (?:302|307) ", text)
            and "reject" not in text and "script-" not in text) \
            or "重定向" in comments:
        tags.append("重定向")
    if "Ads" in path.stem or "广告" in comments:
        tags.append("去广告")
    tags = list(dict.fromkeys(tags))[:3]
    if tags:
        return " · ".join(tags)
    # Script wins over reject: a mixed script+reject entry is a
    # purification rewrite, not plain ad blocking (it sits in the
    # rewrite tab for exactly that reason).
    kinds = re.findall(r"\burl(?:-and-header)?\s+([a-z0-9-]+)", text)
    has_script = any(k.startswith(("script-", "jsonjq-",
                                    "response-body", "echo-response",
                                    "request-body", "request-header"))
                     for k in kinds)
    if has_script and "reject" in text:
        return "脚本净化"
    if re.search(r"^(?:host(?:-suffix|-keyword)?|IP6?-CIDR),.*reject",
                 text, re.M | re.I):
        return "拦截广告域名"
    if "url reject" in text:
        return "拦截广告请求"
    if "script-" in text:
        return "脚本净化"
    if re.search(r"url (?:jsonjq-)?(?:response|request)-(?:body|header)",
                 text):
        return "改写响应内容"
    if count_rules(path) == 0:
        return "暂无规则"
    return "重写规则"


def scan_flat(root: Path, sub: str, suffixes: tuple,
              desc: bool = False) -> list:
    """rewrite/ and filter/: one entry per file."""
    out = []
    folder = root / sub
    if folder.is_dir():
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.suffix in suffixes:
                if count_rules(f) == 0:
                    continue  # zero-rule file: no empty card on site
                entry = {
                    "name": f.stem,
                    "path": f.relative_to(root).as_posix(),
                    "rules": count_rules(f),
                    "files": flat_platform_files(root, sub, f),
                }
                if desc:
                    entry["desc"] = rewrite_desc(f)
                entry["types"] = rule_types(f)
                entry["zh"] = subtitle(f.stem)
                out.append(entry)
    out.sort(key=lambda s: s["name"].lower())
    return out


def flat_platform_files(root: Path, sub: str, src: Path) -> dict:
    """Per-client files for a rewrite/filter entry. QX is the
    canonical flat file; other clients live in <sub>/<Entry>/.
    filter/adblock maps to the existing rule/<Platform>/AdBlock.*
    instead of a duplicated generated copy."""
    try:
        dropped_map = json.loads(
            (root / "tools" / "client-convert-stats.json")
            .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dropped_map = {}
    ext_map = REWRITE_EXT if sub == "rewrite" else FILTER_EXT
    files = {"QuantumultX": {
        "path": src.relative_to(root).as_posix(),
        "rules": count_rules(src), "dropped": 0}}
    if sub == "filter" and src.stem != "adblock":
        # 定版: 去广告非 QX 只留上游原版. filter/*.list is QX-only
        # upstream (ddgksf2013); self-converted per-client copies
        # (incl. partial/不可表达 ones) must not be shown. Entries
        # with upstream-native files arrive via rewrite/ (mitm ad
        # entries, fmz200 split); adblock maps to rule/AdBlock.*.
        return files
    for entry, ext in ext_map.items():
        if sub == "filter" and src.stem == "adblock":
            disk = {"Mihomo": "Mihomo"}.get(entry, entry)
            cand = [root / "rule" / disk / f"AdBlock{e}"
                    for e in (".list", ".yaml", ".json", ".txt",
                              ".arrs")]
            cand = [c for c in cand if c.is_file()]
            if cand:
                files[entry] = {
                    "path": cand[0].relative_to(root).as_posix(),
                    "rules": count_rules(cand[0]), "dropped": 0}
            continue
        dest = root / sub / entry / (src.stem + ext)
        if sub == "rewrite" and dest.is_file():
            # 定版: non-QX rewrite only when upstream has a native
            # file for that client (fmz200 split). Self-converted
            # files must not masquerade; QX-only otherwise.
            try:
                head = dest.read_text(encoding="utf-8",
                                      errors="replace")[:200]
            except OSError:
                head = ""
            if "upstream-native" not in head:
                continue
        if dest.is_file():
            rel = dest.relative_to(root).as_posix()
            files[entry] = {"path": rel,
                            "rules": count_rules(dest),
                            "dropped": dropped_map.get(rel, 0)}
    return files


# 分类定版 (2026-12-16, by function, unified across clients):
# 去广告/净化类 -> 去广告 tab, whether it blocks by host/url
# reject or purifies by script/body rewrite. 重写 tab keeps only
# non-ad enhancement: redirects, subtitle conversion, feature
# unlocks. The same entry sits in the same tab for every client;
# per-client mechanism differences never split an entry.
#
# Signals, in order:
# - ddgksf2013 source folder in the generated header: AdBlock/
#   is ad purification, Function/ and Html/ are enhancement.
# - Named fmz200 enhancement snippets (the fmz200 rewrite.snippet
#   collection is otherwise an ad-purification collection, so its
#   split apps default to 去广告).
# - A pure 302/307 redirect with no reject/script rule is a
#   redirect feature, not ad blocking.
_ENHANCEMENT_NAMES = {"cookies", "微信解除链接限制"}


def is_ad_entry(root: Path, entry: dict) -> bool:
    """True when the entry's function is ad removal/purification
    (去广告 tab), False for non-ad enhancement (重写 tab)."""
    if entry["name"] in _ENHANCEMENT_NAMES:
        return False
    try:
        text = (root / entry["path"]).read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return True
    m = re.search(r"ddgksf2013/Rewrite (\w+)/", text[:300])
    if m:
        return m.group(1) == "AdBlock"
    kinds = re.findall(r"\burl(?:-and-header)?\s+([a-z0-9-]+)", text)
    if kinds and all(k in ("302", "307") for k in kinds):
        return False
    return True


def needs_mitm(root: Path, entry: dict) -> bool:
    """True when using the entry needs MITM decryption: the QX
    file has URL rules, or a native module declares a MITM
    section. Host/IP-reject-only entries need no MITM and must
    not carry the MITM tag."""
    try:
        text = (root / entry["path"]).read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return False
    if re.search(r"\burl(?:-and-header)?\s+[a-z0-9-]+", text):
        return True
    for platform, f in entry.get("files", {}).items():
        if platform == "QuantumultX":
            continue
        try:
            native = (root / f["path"]).read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            continue
        if re.search(r"\[MITM\]|^\s*mitm:", native, re.M | re.I):
            return True
    return False


# --- Official App Store artwork -------------------------------------------

def _norm(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def _clean(name: str) -> str:
    return re.sub(r"[（(].*?[)）]", "", name).strip().strip("_- ")


def _match_score(term: str, track: str) -> int:
    n, t = _norm(term), _norm(track)
    if not n or not t:
        return 0
    if n == t:
        return 100
    if t.startswith(n):
        if re.match(re.escape(term) + r"\s*[:：\-–—]", track, re.I):
            return 80
        rest = track[len(term):].strip(" -–—:：·+")
        words = [w for w in re.split(r"[\s\-–—:：·/]+", rest.lower()) if w]
        if not rest or all(w in _GENERIC_SUFFIX for w in words):
            return 80
    return 0


def _itunes_search(term: str, country: str) -> list:
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
        {"term": term, "entity": "software", "limit": 5,
         "country": country})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp).get("results", [])


def lookup_icon(name: str):
    """Artwork URL, '' for a confident no-match, None on transient
    failure (not cached, retried next run)."""
    term = ICON_ALIASES.get(name, _clean(name))
    countries = (["cn", "us"] if re.search(r"[一-鿿]", term)
                 else ["us", "cn"])
    best, best_score = "", 0
    for country in countries:
        try:
            results = _itunes_search(term, country)
        except Exception:
            return None
        for r in results:
            score = _match_score(term, r.get("trackName", ""))
            if score > best_score:
                best, best_score = r.get("artworkUrl100", ""), score
        if best_score >= 80:
            break
    return best if best_score >= 80 else ""


def resolve_icons(root: Path, names: list, cap: int) -> dict:
    cache_path = root / "tools" / "app-icons.json"
    cache = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cache = {}
    todo = [n for n in names if n not in cache][:cap]
    for i in range(0, len(todo), 100):
        chunk = todo[i:i + 100]
        with ThreadPoolExecutor(max_workers=16) as pool:
            for name, url in zip(chunk, pool.map(lookup_icon, chunk)):
                if url is not None:
                    cache[name] = url
        cache_path.write_text(
            json.dumps(cache, ensure_ascii=False, sort_keys=True,
                       indent=0) + "\n", encoding="utf-8")
    return cache



# Icon gallery sets (policy-group icons). Only clients with an
# icon-set import entry show the tab: Quantumult X, Loon, Surge,
# Stash, Egern. JSON mirrored under icons/ in this repo
# (daily sync from upstream, see tools/generate.py sync_icons);
# cards copy the mirror link. Counts are
# as fetched 2026-12-17. Two sets ship trailing commas (invalid
# strict JSON) upstream; clients tolerate it, keep original link.
ICON_SETS = [
    {"name": "Ordiluna 图标聚合", "author": "mingforge", "count": 5356,
     "desc": "18 合集聚合订阅", "upstream": "",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/catalog.json"},
    {"name": "Qure Color (All)", "author": "Koolson", "count": 310,
     "desc": "彩色策略组图标", "upstream": "https://raw.githubusercontent.com/Koolson/Qure/master/Other/QureColor-All.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/QureColor-All.json"},
    {"name": "Qure mini", "author": "Koolson", "count": 347,
     "desc": "mini 风格图标", "upstream": "https://raw.githubusercontent.com/Koolson/Qure/master/Other/Quremini.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/Quremini.json"},
    {"name": "mini Color", "author": "Orz-3", "count": 60,
     "desc": "彩色 mini 图标", "upstream": "https://raw.githubusercontent.com/Orz-3/mini/master/miniColor.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/miniColor.json"},
    {"name": "mini icons", "author": "Orz-3", "count": 86,
     "desc": "透明 mini 图标", "upstream": "https://raw.githubusercontent.com/Orz-3/mini/master/mini.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/mini.json"},
    {"name": "face icons", "author": "Orz-3", "count": 24,
     "desc": "表情图标", "upstream": "https://raw.githubusercontent.com/Orz-3/face/master/face.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/face.json"},
    {"name": "Hand Painted Icon", "author": "Semporia", "count": 379,
     "desc": "手绘图标", "upstream": "https://raw.githubusercontent.com/Semporia/Hand-Painted-icon/master/Semporia.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/Semporia.json"},
    {"name": "fmz200 图标库", "author": "fmz200", "count": 2291,
     "desc": "APP/机场/LPL 大合集", "upstream": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/icons/icons-all.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/icons-all.json"},
    {"name": "蜡笔小新", "author": "Toperlock", "count": 100,
     "desc": "蜡笔小新图标", "upstream": "https://raw.githubusercontent.com/Toperlock/Quantumult/main/Shin-icons.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/Shin-icons.json"},
    {"name": "灰太狼", "author": "Toperlock", "count": 100,
     "desc": "灰太狼图标", "upstream": "https://raw.githubusercontent.com/Toperlock/Quantumult/main/Wolffy-icons.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/Wolffy-icons.json"},
    {"name": "哆啦A梦", "author": "Toperlock", "count": 100,
     "desc": "哆啦A梦图标", "upstream": "https://raw.githubusercontent.com/Toperlock/Quantumult/main/D-icons.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/D-icons.json"},
    {"name": "植物大战僵尸", "author": "shoujiqiyuan", "count": 136,
     "desc": "PVSZ 图标", "upstream": "https://raw.githubusercontent.com/shoujiqiyuan/PVSZforQuanX/master/PVSZ.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/PVSZ.json"},
    {"name": "数码宝贝", "author": "shoujiqiyuan", "count": 56,
     "desc": "Digimon 图标", "upstream": "https://raw.githubusercontent.com/shoujiqiyuan/DigimonforQuanX/master/Digimon.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/Digimon.json"},
    {"name": "宝可梦", "author": "shoujiqiyuan", "count": 131,
     "desc": "Pokemon Go 图标", "upstream": "https://raw.githubusercontent.com/shoujiqiyuan/PokemonGOforQuanX/master/PokemonGo.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/PokemonGo.json"},
    {"name": "Catcat", "author": "Yuanxsxs", "count": 41,
     "desc": "猫咪图标", "upstream": "https://raw.githubusercontent.com/Yuanxsxs/QtumultX/master/Icon/Catcat.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/Catcat.json"},
    {"name": "离歌图标包", "author": "lige47", "count": 1055,
     "desc": "应用/国旗/机场图标", "upstream": "https://raw.githubusercontent.com/lige47/QuanX-icon-rule/main/ligeicon.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/ligeicon.json"},
    {"name": "拿她练技术", "author": "LovedGM", "count": 40,
     "desc": "人物图标", "upstream": "https://raw.githubusercontent.com/LovedGM/Quantumult-X-TuBiao/main/zishi-cs.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/zishi-cs.json"},
    {"name": "EDC Country Icon", "author": "erdongchanyo", "count": 23,
     "desc": "国家/地区图标", "upstream": "https://raw.githubusercontent.com/erdongchanyo/icon/main/edc-country-icon-gallery.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/edc-country-icon-gallery.json"},
    {"name": "chxm1023 图标库", "author": "chxm1023", "count": 79,
     "desc": "自用图标库", "upstream": "https://raw.githubusercontent.com/chxm1023/Script_X/main/icon/icons.json",
     "url": "https://raw.githubusercontent.com/mingforge/ios-rules/main/icons/chxm1023-icons.json"},

]

# Site logo: three ribbons converging on one pivot (routing hub).
# 192px quantized PNG embedded so root-site sync (index.html only)
# carries it without an extra asset request.
LOGO_DATA_URI = (
    "data:image/png;base64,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"
)

INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<link rel="icon" type="image/png" href="__LOGO_DATA_URI__">
<link rel="apple-touch-icon" href="__LOGO_DATA_URI__">
<title>Ordiluna</title>
<meta property="og:title" content="Ordiluna">
<meta property="og:description" content="规则资源来自于网络">
<meta name="application-name" content="Ordiluna">
<meta name="description" content="Ordiluna — 规则资源来自于网络">
<script>
(function(){try{var t=localStorage.getItem("ios-rules-theme")||"system";
if(["system","light","dark"].indexOf(t)<0){t="system";localStorage.removeItem("ios-rules-theme");}
var dark=t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);
document.documentElement.dataset.theme=dark?"dark":"light";
document.documentElement.dataset.themeMode=t;}catch(e){}})();
</script>
<style>
:root{--bg:#eef3f4;--panel:rgba(255,255,255,.72);--card:rgba(255,255,255,.82);
--text:#10222a;--muted:#5b7078;--faint:#546e78;--line:rgba(16,60,72,.10);
--accent:#0b7f8c;--accent2:#5b5bd6;--soft:rgba(11,127,140,.10);--ok:#0a9d6e;
--shadow:0 1px 2px rgba(16,50,60,.05),0 10px 30px -12px rgba(16,50,60,.14);
--shadow-h:0 2px 4px rgba(16,50,60,.06),0 24px 48px -16px rgba(11,127,140,.28);
--ease:cubic-bezier(.22,1,.36,1)}
html[data-theme="dark"]{--bg:#070d11;--panel:rgba(16,26,32,.66);--card:rgba(18,30,37,.78);
--text:#e8f2f4;--muted:#93a9b1;--faint:#8299a2;--line:rgba(160,210,220,.11);
--accent:#2dd4bf;--accent2:#8b8bf5;--soft:rgba(45,212,191,.12);--ok:#34d399;
--shadow:0 1px 2px rgba(0,0,0,.4),0 14px 34px -14px rgba(0,0,0,.6);
--shadow-h:0 2px 6px rgba(0,0,0,.45),0 28px 56px -18px rgba(45,212,191,.22)}
*{box-sizing:border-box}html{scrollbar-color:var(--line) transparent}
::selection{background:var(--soft);color:var(--accent)}
body{margin:0;background:var(--bg);color:var(--text);
font-family:Inter,-apple-system,BlinkMacSystemFont,"SF Pro Display","PingFang SC","Microsoft YaHei",sans-serif;
-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;letter-spacing:-.011em}
body::before{content:"";position:fixed;inset:0;z-index:-1;pointer-events:none;
background:
radial-gradient(900px 520px at 8% -10%,rgba(45,212,191,.20),transparent 60%),
radial-gradient(820px 500px at 92% -6%,rgba(99,102,241,.18),transparent 60%),
radial-gradient(700px 600px at 55% 115%,rgba(14,165,183,.12),transparent 60%)}
html[data-theme="dark"] body::before{background:
radial-gradient(900px 520px at 8% -10%,rgba(45,212,191,.13),transparent 60%),
radial-gradient(820px 500px at 92% -6%,rgba(99,102,241,.16),transparent 60%),
radial-gradient(700px 600px at 55% 115%,rgba(14,165,183,.08),transparent 60%)}
.wrap{width:100%;display:grid;grid-template-columns:288px minmax(0,1fr);min-height:100vh}
aside{position:sticky;top:0;height:100dvh;padding:24px 24px 20px;display:flex;flex-direction:column;gap:18px;overflow:hidden;
background:var(--panel);-webkit-backdrop-filter:blur(28px) saturate(1.7);backdrop-filter:blur(28px) saturate(1.7);
border-right:1px solid var(--line)}
.brand .logo{display:inline-flex;filter:drop-shadow(0 10px 22px rgba(6,61,82,.45))}
.brand .logo img{display:block;width:46px;height:46px}
h1{font-size:30px;font-weight:780;letter-spacing:-.04em;margin:16px 0 0;line-height:1.05}
h1 .grad{background:linear-gradient(92deg,var(--accent),var(--accent2));
-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{color:var(--muted);font-size:13.5px;margin-top:9px;letter-spacing:.02em}
.side-label{font-size:11px;font-weight:700;letter-spacing:.16em;color:var(--faint);text-transform:uppercase;margin:0 4px 7px}
.top-tabs{max-width:520px;margin:0 0 16px}
.top-tabs .seg{border-radius:16px;padding:4px}
.top-tabs button{font-size:14.5px;padding:10px 6px;border-radius:12px}
.tabs .seg{display:flex;flex-direction:row;gap:4px;background:color-mix(in srgb,var(--text) 5%,transparent);border:1px solid var(--line);border-radius:14px;padding:3px}
.tabs button{display:flex;align-items:center;justify-content:center;gap:3px;flex:1;min-width:0;text-align:center;background:none;border:1px solid transparent;
color:var(--muted);cursor:pointer;font-size:13px;font-weight:600;padding:8px 2px;border-radius:11px;white-space:nowrap;transition:.18s var(--ease)}
.tabs button .n{font-size:11px;font-weight:650;color:var(--faint);
background:color-mix(in srgb,var(--text) 6%,transparent);border-radius:999px;padding:1px 6px;font-variant-numeric:tabular-nums}
.tabs button:hover{color:var(--text);background:color-mix(in srgb,var(--text) 4%,transparent)}
.tabs button.on{color:var(--text);background:linear-gradient(120deg,var(--soft),color-mix(in srgb,var(--accent2) 10%,transparent));
border-color:color-mix(in srgb,var(--accent) 26%,transparent);box-shadow:var(--shadow)}
.tabs button.on .n{color:var(--accent);background:var(--soft)}
.plat-wrap{display:flex;flex-direction:column;flex:1 1 auto;min-height:0}
#platforms{display:flex;flex-direction:column;gap:2px;overflow-y:auto;min-height:0;flex:1 1 auto;scrollbar-width:thin;justify-content:space-between}
#platforms::-webkit-scrollbar{display:none}
#platforms button{display:flex;align-items:center;gap:11px;background:none;border:none;cursor:pointer;color:var(--muted);
font-size:14px;font-weight:550;padding:6px 12px;flex:1 1 auto;min-height:36px;border-radius:12px;white-space:nowrap;transition:.16s;text-align:left}
#platforms button img{width:24px;height:24px;flex:none;border-radius:22%;object-fit:contain;background:color-mix(in srgb,var(--text) 6%,transparent)}
#platforms button .pletter{width:23px;height:23px;flex:none;color:var(--accent);display:flex;align-items:center;justify-content:center;font-weight:750;font-size:16px}
#platforms button:hover{opacity:1;color:var(--text);background:color-mix(in srgb,var(--text) 4%,transparent)}
#platforms button.on{color:var(--text);font-weight:680;opacity:1;background:color-mix(in srgb,var(--text) 5%,transparent)}
.side-foot{margin-top:auto;flex:none;display:flex;flex-direction:column;gap:9px}
.line{display:flex;background:color-mix(in srgb,var(--text) 5%,transparent);border:1px solid var(--line);border-radius:12px;padding:3px}
.line button{flex:1;background:none;border:none;color:var(--muted);font-size:12.5px;padding:7px 10px;cursor:pointer;border-radius:9px;transition:.15s}
.line button.on{background:var(--card);color:var(--text);font-weight:650;box-shadow:0 2px 8px rgba(0,0,0,.10)}
#themeBtn{background:none;border:1px solid var(--line);color:var(--muted);border-radius:12px;padding:10px;font-size:13px;cursor:pointer;transition:.15s}
#themeBtn:hover{color:var(--accent);border-color:var(--accent)}
.content{padding:44px 44px 80px;min-width:0}
.hero{font-size:15px;color:var(--muted);margin:0 2px 18px}
.hero b{color:var(--text);font-weight:700}
.sticky{position:sticky;top:18px;z-index:50}
.search{position:relative}
.search svg{position:absolute;left:22px;top:50%;transform:translateY(-50%);color:var(--muted);transition:color .15s}
.search:focus-within svg{color:var(--accent)}
#q{width:100%;height:62px;padding:0 60px 0 56px;font-size:17px;border:1px solid var(--line);border-radius:20px;
background:var(--panel);-webkit-backdrop-filter:blur(24px) saturate(1.6);backdrop-filter:blur(24px) saturate(1.6);
color:var(--text);outline:none;box-shadow:var(--shadow);transition:border-color .18s,box-shadow .18s}
#q:focus{border-color:color-mix(in srgb,var(--accent) 55%,transparent);
box-shadow:0 0 0 5px var(--soft),var(--shadow-h)}
#q::placeholder{color:var(--faint)}
#q::-webkit-search-cancel-button,#q::-webkit-search-decoration{-webkit-appearance:none;appearance:none;display:none}
.kbd{position:absolute;right:20px;top:50%;transform:translateY(-50%);color:var(--faint);font-size:12.5px;
border:1px solid var(--line);border-bottom-width:2px;border-radius:7px;padding:2px 8px}
#clear{position:absolute;right:14px;top:50%;transform:translateY(-50%);background:none;border:none;
color:var(--muted);font-size:20px;cursor:pointer;display:none;padding:4px 8px}
#meta{color:var(--faint);font-size:13px;margin:26px 2px 0;font-variant-numeric:tabular-nums}
#list{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:18px;margin-top:16px}
@keyframes rise{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}
.card{position:relative;background:var(--card);border:1px solid var(--line);border-radius:22px;padding:22px;
min-height:142px;cursor:pointer;text-align:left;color:var(--text);font:inherit;display:flex;flex-direction:column;gap:10px;
width:100%;min-width:0;box-shadow:var(--shadow);content-visibility:auto;contain-intrinsic-size:auto 142px;
animation:rise .5s var(--ease) both;
transition:transform .24s var(--ease),border-color .24s,box-shadow .24s var(--ease)}
.card::before{content:"";position:absolute;inset:0;border-radius:22px;pointer-events:none;
background:linear-gradient(160deg,rgba(255,255,255,.20),transparent 42%)}
html[data-theme="dark"] .card::before{background:linear-gradient(160deg,rgba(255,255,255,.06),transparent 42%)}
.card:nth-child(2){animation-delay:.03s}.card:nth-child(3){animation-delay:.06s}
.card:nth-child(4){animation-delay:.09s}.card:nth-child(5){animation-delay:.12s}
.card:nth-child(6){animation-delay:.15s}.card:nth-child(7){animation-delay:.18s}
.card:nth-child(8){animation-delay:.21s}.card:nth-child(9){animation-delay:.24s}
.card:hover{transform:translateY(-4px);border-color:color-mix(in srgb,var(--accent) 38%,transparent);box-shadow:var(--shadow-h)}
.card:active{transform:scale(.985)}
.card:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.card .row{display:flex;align-items:center;gap:14px;min-width:0}
.card img.icon{width:50px;height:50px;flex:none;border-radius:22%;object-fit:contain}
.card .letter{width:50px;height:50px;flex:none;display:flex;align-items:center;justify-content:center;
font-size:26px;font-weight:780;background:linear-gradient(135deg,var(--accent),var(--accent2));
-webkit-background-clip:text;background-clip:text;color:transparent}
.card .name{flex:1;min-width:0;font-size:16.5px;font-weight:650;letter-spacing:-.015em;
white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card .copy{color:var(--faint);flex:none;display:flex;opacity:0;transform:translate(3px,-3px);transition:.18s var(--ease)}
.card:hover .copy{opacity:1;transform:none;color:var(--accent)}
.card.done{border-color:var(--ok)}.card.done .copy{opacity:1;transform:none;color:var(--ok)}
.card .zh{color:var(--muted);font-size:13px;margin-top:-6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.card .types{display:flex;gap:6px;flex-wrap:wrap}
.card .types .tt{font-size:11px;font-weight:600;letter-spacing:.02em;color:var(--muted);
background:color-mix(in srgb,var(--text) 5%,transparent);border-radius:8px;padding:3px 9px}
.card .info .upd{color:var(--accent);font-weight:650}
.card .desc{color:var(--muted);font-size:13px;line-height:1.55;display:-webkit-box;
-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.card .desc:empty{display:none}
.card .info{color:var(--faint);font-size:12px;font-weight:550;display:flex;gap:6px;align-items:center;
flex-wrap:wrap;margin-top:auto;font-variant-numeric:tabular-nums}
.card .info .tag{background:color-mix(in srgb,var(--text) 5%,transparent);border-radius:999px;padding:3px 10px}
.card .info .tag.mitm{background:var(--soft);color:var(--accent)}
.chip{border:1px solid var(--line);border-radius:999px;padding:2px 10px;font-size:11.5px;
color:var(--muted);background:none;cursor:pointer;transition:.15s}
.chip:hover{color:var(--accent);border-color:var(--accent)}
.empty{grid-column:1/-1;text-align:center;color:var(--muted);padding:80px 0;font-size:15px}
.iconhero{grid-column:1/-1;border:1px solid var(--line);border-radius:22px;padding:28px 30px;
background:linear-gradient(135deg,var(--card),transparent 70%)}
.iconhero h2{font-size:24px;margin:0 0 8px;letter-spacing:.01em}
.iconhero p{color:var(--muted);font-size:14px;line-height:1.75;margin:0;max-width:640px}
.iconhero .sub{display:flex;gap:12px;align-items:center;margin-top:20px;flex-wrap:wrap}
.iconhero .url{flex:1;min-width:240px;font-size:12.5px;color:var(--accent);word-break:break-all;
border:1px dashed var(--line);border-radius:12px;padding:11px 14px}
.iconhero .copybtn{border:none;border-radius:12px;padding:12px 22px;font-size:14px;font-weight:650;
background:var(--accent);color:#fff;cursor:pointer;transition:.15s}
.iconhero .copybtn:hover{opacity:.88}
html[data-theme="dark"] .iconhero .copybtn{color:#04211d}
.iconhero .stats .tag{background:color-mix(in srgb,var(--text) 5%,transparent);border-radius:999px;padding:5px 12px;font-size:12.5px;color:var(--muted);font-weight:600}
.card:focus-visible .copy{opacity:1;transform:none;color:var(--accent)}
@media(max-width:900px){.chip{padding:8px 16px;min-height:38px}.card .copy{opacity:.55;transform:none}}
.iconhero .stats{display:flex;gap:8px;margin-top:16px;flex-wrap:wrap}
.credits{grid-column:1/-1;border:1px solid var(--line);border-radius:18px;padding:22px 24px}
.credits h2{font-size:17px;margin:0 0 4px}
.credits p{color:var(--muted);font-size:13px;line-height:1.7;margin:0 0 14px}
.credits ul{list-style:none;margin:0;padding:0}
.credits li{padding:9px 0;border-top:1px solid var(--line);font-size:13.5px}
.credits li:first-child{border-top:none}
.credits .who{font-weight:650}
.credits a{color:var(--accent);text-decoration:none;word-break:break-all}
.credits a:hover{text-decoration:underline}
#toast{position:fixed;left:50%;bottom:calc(32px + env(safe-area-inset-bottom));
transform:translate(-50%,14px) scale(.97);background:rgba(10,24,30,.90);color:#e8f2f4;
-webkit-backdrop-filter:blur(16px);backdrop-filter:blur(16px);padding:12px 24px;border-radius:999px;
font-size:14px;font-weight:550;opacity:0;pointer-events:none;transition:.24s var(--ease);z-index:60;
max-width:88vw;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;box-shadow:0 16px 40px rgba(0,0,0,.30)}
html[data-theme="dark"] #toast{background:rgba(232,242,244,.93);color:#0a181e}
#toast.show{opacity:1;transform:translate(-50%,0) scale(1)}
@media(max-width:1180px){#list{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:900px){
.wrap{grid-template-columns:minmax(0,1fr);min-height:0}
aside{position:static;height:auto;overflow:visible;padding:22px 18px 14px;gap:14px;border-right:none;border-bottom:1px solid var(--line);align-self:start}
.side-foot{margin-top:0}
#platforms{padding-bottom:2px}
#platforms button{padding:7px 10px}
.content .hero{display:none}
.brand{display:flex;align-items:center;gap:16px}.brand h1{margin:0;font-size:30px}.brand .sub{margin-top:4px}
.tabs .seg{flex-direction:row}.tabs button{justify-content:center}.tabs button .n{margin-left:2px}
#platforms{flex-direction:row;overflow-x:auto;overflow-y:hidden;flex:none;justify-content:flex-start;scrollbar-width:none}#platforms button{flex:none;min-height:0}.plat-wrap{flex:none}.side-foot{flex-direction:row}.side-foot>*{flex:1}
.side-label{display:none}
.content{padding:26px 20px 64px}.sticky{top:12px}}
@media(max-width:560px){#list{grid-template-columns:minmax(0,1fr);gap:12px}.card{padding:17px;min-height:0}
.chip{padding:10px 18px;font-size:13.5px;min-height:42px}.card .info{gap:8px}
.card .copy{opacity:.55;transform:none}
#q{height:54px;font-size:16px}
.card img.icon,.card .letter{width:40px;height:40px}.card .name{font-size:15px}
.tabs button{padding:10px 4px;font-size:13.5px;white-space:nowrap;gap:5px}.tabs button .n{padding:1px 6px;font-size:11px}}
@media(prefers-reduced-motion:reduce){.card{animation:none}*{transition:none!important}}
</style>
</head>
<body>
<div class="wrap">
<aside>
<div class="brand"><span class="logo"><img src="__LOGO_DATA_URI__" alt="" width="46" height="46"></span>
<div><h1>Ordi<span class="grad">luna</span></h1><div class="sub">规则资源来自于网络</div></div></div>
<div class="plat-wrap"><p class="side-label">客户端</p><div id="platforms"></div></div>
<div class="side-foot">
<div class="line" id="line"><button data-line="raw" class="on">raw</button><button data-line="cdn">jsDelivr</button></div>
<button id="themeBtn" title="昼夜模式">跟随系统</button>
</div>
</aside>
<main class="content">
<p class="hero">搜索，点卡片，<b>复制直链</b>。</p>
<nav class="tabs top-tabs" id="tabs"></nav>
<div class="sticky"><div class="search">
<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
<input id="q" type="search" autocomplete="off" aria-label="搜索规则" placeholder="搜索分流规则">
<span class="kbd" id="kbd">/</span><button id="clear" aria-label="清空">×</button>
</div></div>
<p id="meta" aria-live="polite">加载中…</p>
<div id="list"></div>
<div id="sentinel"></div>
</main>
</div>
<div id="toast" role="status" aria-live="polite"></div>
<script>
// Standalone guard, registered before the main script: if the main
// script fails to parse (e.g. a corrupt embedded index), its own
// error handler never registers and the page would sit on 加载中
// forever. This guard survives that and offers a reload instead.
window.__rhGuard=setTimeout(function(){
 var m=document.getElementById("meta");
 if(m&&m.textContent.indexOf("加载中")===0)
  m.innerHTML="加载失败。<button onclick='location.reload(true)'>重新加载</button>";},5000);
window.addEventListener("error",function(){
 var m=document.getElementById("meta");
 if(m&&m.textContent.indexOf("加载中")===0)
  m.innerHTML="页面脚本出错。<button onclick='location.reload(true)'>重新加载</button>";});
</script>
<script>
const $=id=>document.getElementById(id);
const COPY='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>';
const CHECK='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>';
let DATA=null,tab="rule",platform="QuantumultX",line="raw",shown=0,results=[];
const queries={rule:"",rewrite:"",filter:"",icons:""};
const PLACEHOLDER={rule:"搜索分流规则",rewrite:"搜索重写片段",filter:"搜索去广告规则",icons:"搜索图标合集"};
const LABEL={rule:"分流",rewrite:"重写",filter:"去广告",icons:"图标"};
try{var _p=localStorage.getItem("ios-rules-platform");
var _l=localStorage.getItem("ios-rules-line");
if(typeof _p==="string"&&/^[A-Za-z0-9_-]{1,32}$/.test(_p))platform=_p;
else if(_p)localStorage.removeItem("ios-rules-platform");
if(_l==="raw"||_l==="cdn")line=_l;
else if(_l)localStorage.removeItem("ios-rules-line");}catch(e){}
const norm=s=>s.toLowerCase().replace(/[\\s\\-_·.'’&+]+/g,"");
const esc=s=>s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function iconHTML(item){
 const ch=esc(([...item.name][0]||"?").toUpperCase());
 if(item.icon)return '<img class="icon" loading="lazy" alt="" data-ch="'+ch+
  '" onerror="iconFail(this)" src="'+esc(item.icon)+'">';
 return '<span class="letter">'+ch+'</span>';}
function iconFail(img){
 const src=img.getAttribute("src")||"";
 if(src.endsWith("/favicon.ico")){
  img.src=src.replace(/[/]favicon[.]ico$/,"/apple-touch-icon.png");return;}
 const s=document.createElement("span");s.className="letter";
 s.textContent=img.dataset.ch||"?";img.replaceWith(s);}
function urlFor(path){
 return (line==="raw"?DATA.raw_base:DATA.cdn_base)+"/"+
  path.split("/").map(encodeURIComponent).join("/");}
function primaryFile(item){
 const files=item.files[platform]||[];
 if(platform==="Mihomo")
  return files.find(f=>f.path.includes("/Mihomo/")&&
   f.path.endsWith(".yaml"))||files[0];
 return files.find(f=>f.path.endsWith(".list"))||files[0];}
function relTime(ts){
 if(!ts)return "";
 const diff=Math.max(0,Date.now()/1000-ts);
 if(diff<3600)return Math.max(1,Math.floor(diff/60))+" 分钟前更新";
 if(diff<86400)return Math.floor(diff/3600)+" 小时前更新";
 return Math.floor(diff/86400)+" 天前更新";}
function cardHTML(item){
 if(tab==="icons"){
  return '<article class="card" tabindex="0" role="button" data-url="'+esc(item.url)+
   '" title="'+esc(item.name)+'"><span class="row">'+iconHTML(item)+
   '<span class="name">'+esc(item.name)+'</span><span class="copy">'+COPY+
   '</span></span><span class="zh">'+esc(item.author)+'</span>'+
   '<span class="desc">'+esc(item.desc||"")+'</span>'+
   '<span class="info"><span class="tag">图标合集</span>'+
   '<span class="tag">共 '+item.count.toLocaleString()+' 个</span>'+
   '<span class="tag">JSON</span></span></article>';}
 let info="",path="";
 if(tab==="rule"){
  const f=primaryFile(item);path=f.path;
  info='<span class="tag">'+esc(platformLabel())+'</span><span class="tag">共 '+f.rules.toLocaleString()+' 条</span>';
  const extra=(item.files[platform]||[]).filter(x=>x!==f);
  for(const x of extra){
   const base=x.path.split("/").pop();
   let label=base.startsWith(item.name+"_")
    ?base.slice(item.name.length+1).replace(/_/g,"·").replace(/\\.(?=[^.]+$)/,"·")
    :base.split(".").pop();
   if(platform==="Mihomo")
    label=(x.path.includes("/Mihomo/")?"Mihomo·":"")+(label==="list"?"list":label==="yaml"?"yaml·classical":label);
   info+='<button class="chip" data-path="'+esc(x.path)+'">'+
    esc(label)+'</button>';}
  if(item.extra)info+='<span class="tag">Extra</span>';
 }else{
  const variants=item.files[platform]||
   [{path:item.path,rules:item.rules}];
  const f=variants[0];path=f.path;
  info='<span class="tag">'+esc(platformLabel())+'</span>'+
   '<span class="tag">共 '+f.rules.toLocaleString()+' 条</span>'+
   (variants.length<2&&(platform==="QuantumultX"||!["snippet","conf"].includes(f.path.split(".").pop()))
     ?'<span class="tag">'+esc(f.path.split(".").pop())+'</span>':"")+
   (item.mitm===1&&["QuantumultX","Surge","Loon","Shadowrocket","Stash"].includes(platform)
     ?'<span class="tag mitm">MITM · 需开重写</span>':"")+
   (!f.rules?'<span class="tag">上游已停用此模块</span>':"");
  // Merged same-name card: every variant is its own copy chip
  // (.snippet purification / .list domain intercept on QX).
  // Chip label carries the variant's author/source (embedded in
  // the index by build_site from the file header); the suffix
  // fallback only covers indexes built before authors existed.
  if(variants.length>1)
   for(const x of variants){
    const author=x.author||
     (x.path.includes("-xingjiu29.")?"杏九":
      x.path.includes("-ZenmoFeiShi.")?"怎么肥事":"");
    info+='<button class="chip" data-path="'+esc(x.path)+'">'+
     esc(author?author+" .":".")+
     esc(x.path.split(".").pop())+' · '+x.rules.toLocaleString()+
     ' 条</button>';}
 }
 const desc='<span class="desc" title="'+esc(item.desc||"")+'">'+
  esc(item.desc||"")+'</span>';
 const zh=(item.zh&&item.zh!==item.name)?'<span class="zh">'+esc(item.zh)+'</span>':"";
 const types=(item.types&&item.types.length)?
  '<span class="types">'+[...new Set(item.types.map(typeLabel))].map(t=>'<span class="tt">'+esc(t)+'</span>').join("")+'</span>':"";
 return '<article class="card" tabindex="0" role="button" data-path="'+esc(path)+'" title="'+esc(item.name)+'">'+
  '<span class="row">'+iconHTML(item)+'<span class="name">'+esc(item.name)+
  '</span><span class="copy">'+COPY+'</span></span>'+zh+desc+types+
  '<span class="info">'+info+'</span></article>';}
function typeLabel(t){
 if(platform==="QuantumultX")return t;
 const m={"HOST":"DOMAIN","HOST-SUFFIX":"DOMAIN-SUFFIX",
  "HOST-KEYWORD":"DOMAIN-KEYWORD","IP6-CIDR":"IP-CIDR6"};
 if(platform==="SingBox")return {"HOST":"domain","HOST-SUFFIX":"domain_suffix",
  "HOST-KEYWORD":"domain_keyword","IP-CIDR":"ip_cidr","IP6-CIDR":"ip_cidr"}[t]||t;
 if(platform==="Egern")return {"HOST":"domain_set","HOST-SUFFIX":"domain_suffix_set",
  "HOST-KEYWORD":"domain_keyword_set","IP-CIDR":"ip_cidr_set","IP6-CIDR":"ip_cidr_set"}[t]||t;
 if(platform==="Anywhere")return {"HOST":"suffix","HOST-SUFFIX":"suffix",
  "HOST-KEYWORD":"keyword","IP-CIDR":"IPv4 CIDR","IP6-CIDR":"IPv6 CIDR"}[t]||t;
 if(platform==="AdGuard")return "||domain^";
 return m[t]||t;}
function platformLabel(){
 const p=DATA.platforms.find(p=>p.id===platform);return p?p.label:platform;}
function currentItems(){
 let items=DATA[tab]||[];
 if(tab!=="icons")items=items.filter(i=>i.files[platform]);
 const q=norm(queries[tab]);
 if(!q)return items;
 const scored=[];
 for(const i of items){
  const n=norm(i.name),idx=n.indexOf(q);
  if(idx>=0)scored.push([n===q?0:idx===0?1:2,idx,i]);
  else if((i.desc&&norm(i.desc).includes(q))||
          (i.zh&&norm(i.zh).includes(q)))scored.push([3,0,i]);}
 scored.sort((a,b)=>a[0]-b[0]||a[1]-b[1]||
  a[2].name.localeCompare(b[2].name));
 return scored.map(s=>s[2]);}
function iconsHTML(){
 const all=DATA.icons||[],agg=all.find(i=>!i.upstream)||all[0]||{};
 const sets=all.filter(i=>i.upstream);
 const q=norm(queries.icons);
 const shownSets=q?sets.filter(i=>norm(i.name).includes(q)||
  norm(i.author).includes(q)||norm(i.desc||"").includes(q)):sets;
 const rows=shownSets.map(i=>
  '<li><span class="who">'+esc(i.name)+'</span> · '+esc(i.author)+
  ' · '+i.count.toLocaleString()+' 个'+
  '<br><a href="'+esc(i.upstream)+'" target="_blank" rel="noopener">'+
  esc(i.upstream)+'</a></li>').join("");
 return '<section class="iconhero"><h2>一处订阅，整套图标</h2>'+
  '<p>散落在各处的公开图标合集，已汇成这一份。把它添进客户端，'+
  '策略组的模样便随手可换；合集每日与源头同步，链接添一次就够。</p>'+
  '<div class="sub"><span class="url">'+esc(line==="cdn"&&agg.url?agg.url.replace(DATA.raw_base,DATA.cdn_base):(agg.url||""))+'</span>'+
  '<button class="copybtn" data-copyurl="'+esc(line==="cdn"&&agg.url?agg.url.replace(DATA.raw_base,DATA.cdn_base):(agg.url||""))+'">复制订阅</button></div>'+
  '<div class="stats"><span class="tag">共 '+(agg.count||0).toLocaleString()+' 个图标</span>'+
  '<span class="tag">汇自 '+sets.length+' 个合集</span>'+
  '<span class="tag">每日同步</span></div></section>'+
  '<section class="credits"><h2>源头与致谢</h2>'+
  '<p>这份聚合站在许多作者的肩膀上。每一套图标都出自他们的手，'+
  'Ordiluna 只做汇集与镜像；原作的地址列在下面，喜欢哪一套，不妨去源头看看。</p>'+
  (rows?'<ul>'+rows+'</ul>':'<p>没有匹配的合集。</p>')+'</section>';}
function render(reset){
 if(tab==="icons"){
  results=currentItems();shown=results.length;
  $("list").innerHTML=iconsHTML();
  const agg=(DATA.icons||[]).find(i=>!i.upstream)||{};
  $("meta").textContent=(agg.count||0).toLocaleString()+" 个图标（"+platformLabel()+"）";
  return;}
 if(reset){results=currentItems();shown=0;$("list").innerHTML="";}
 const next=results.slice(shown,shown+96);
 $("list").insertAdjacentHTML("beforeend",
  next.map(cardHTML).join("")||
  (shown?"":'<div class="empty">没有匹配的规则</div>'));
 shown+=next.length;
 $("meta").textContent=results.length.toLocaleString()+" 个"+
  (tab==="rule"?"服务":"文件")+
  "（"+platformLabel()+"）"+
  (DATA.updated?" · "+relTime(DATA.updated):"");}
const NO_MITM=["Mihomo","SingBox","Surfboard","AdGuard","Egern","Anywhere"];
const ICON_PLATFORMS=["QuantumultX","Loon","Surge","Stash","Egern"];
function renderTabs(){
 // No-MITM clients cannot run rewrites: hide the tab entirely
 // (host lists must not masquerade as rewrites). Filter stays.
 if(NO_MITM.includes(platform)&&tab==="rewrite"){
  tab="filter";$("q").value=queries[tab];
  $("q").placeholder=PLACEHOLDER[tab];syncClear();}
 // Icon-set import exists only on these clients; elsewhere the
 // tab would mislead (same rule as rewrite on no-MITM clients).
 if(!ICON_PLATFORMS.includes(platform)&&tab==="icons"){
  tab="rule";$("q").value=queries[tab];
  $("q").placeholder=PLACEHOLDER[tab];syncClear();}
 // Sidebar shows totals; the meta line shows the platform-filtered
 // count with its platform name (1733 total vs 1730 on QX).
 const counts={rule:DATA.rule.filter(i=>i.files[platform]).length,
  rewrite:DATA.rewrite.filter(i=>i.files[platform]).length,
  filter:DATA.filter.filter(i=>i.files[platform]).length,
  icons:(DATA.icons||[]).length};
 $("tabs").innerHTML='<div class="seg">'+Object.keys(LABEL).filter(k=>(k!=="rewrite"||!NO_MITM.includes(platform))&&(k!=="icons"||ICON_PLATFORMS.includes(platform))).map(k=>
  '<button data-tab="'+k+'" aria-pressed="'+(k===tab)+'" class="'+(k===tab?"on":"")+'">'+LABEL[k]+
  '<span class="n">'+counts[k].toLocaleString()+'</span></button>'
 ).join("")+'</div>';}
function platIconFail(img){const s=document.createElement("span");s.className="pletter";s.textContent=img.dataset.ch||"?";img.replaceWith(s);}
function renderPlatforms(){
 $("platforms").innerHTML=DATA.platforms.map(p=>
  '<button data-platform="'+p.id+'" aria-pressed="'+(p.id===platform)+'" class="'+(p.id===platform?"on":"")+'">'+
  (p.icon?'<img alt="" data-ch="'+esc(p.label[0])+'" onerror="platIconFail(this)" src="'+esc(p.icon)+'">':
   '<span class="pletter">'+esc(p.label[0])+'</span>')+
  esc(p.label)+'</button>').join("");}
function renderLine(){
 for(const b of $("line").children)
  b.classList.toggle("on",b.dataset.line===line);}
let toastTimer;
function toast(msg){
 const t=$("toast");t.textContent=msg;t.classList.add("show");
 clearTimeout(toastTimer);
 toastTimer=setTimeout(()=>t.classList.remove("show"),1500);}
let copyTimer;
async function copy(card,path,name){
 const url=card.dataset.url||urlFor(path);
 let ok=true;
 try{await navigator.clipboard.writeText(url);}
 catch(e){
  const ta=document.createElement("textarea");ta.value=url;
  document.body.appendChild(ta);ta.select();
  try{ok=document.execCommand("copy");}catch(_){ok=false;}
  ta.remove();}
 if(!ok){toast("复制失败，请长按链接手动复制");return;}
 card.classList.add("done");
 card.querySelector(".copy").innerHTML=CHECK;
 toast("已复制 "+name);
 clearTimeout(copyTimer);
 copyTimer=setTimeout(()=>{card.classList.remove("done");
  const c=card.querySelector(".copy");if(c)c.innerHTML=COPY;},1500);}
$("list").addEventListener("keydown",e=>{
 if(e.key!=="Enter"&&e.key!==" ")return;
 const card=e.target.closest(".card");if(!card||e.target.closest(".chip"))return;
 e.preventDefault();copy(card,card.dataset.path,card.title);});
$("list").addEventListener("click",e=>{
 const cb=e.target.closest("[data-copyurl]");
 if(cb){const hero=cb.closest(".iconhero");
  if(hero){hero.dataset.url=cb.dataset.copyurl;
   if(!hero.querySelector(".copy")){const s=document.createElement("span");
    s.className="copy";s.style.display="none";hero.appendChild(s);}
   copy(hero,null,"订阅链接");}
  return;}
 const card=e.target.closest(".card");if(!card)return;
 const chip=e.target.closest(".chip");
 if(chip&&/· 0 条$/.test(chip.textContent)){
  toast("上游已停用此模块");return;}
 copy(card,chip?chip.dataset.path:card.dataset.path,
  card.title+(chip?"（"+chip.textContent.trim()+"）":""));});
$("tabs").addEventListener("click",e=>{
 const b=e.target.closest("[data-tab]");if(!b)return;
 tab=b.dataset.tab;$("q").value=queries[tab];
 $("q").placeholder=PLACEHOLDER[tab];syncClear();
 renderTabs();renderPlatforms();render(true);});
$("platforms").addEventListener("click",e=>{
 const b=e.target.closest("[data-platform]");if(!b)return;
 platform=b.dataset.platform;
 try{localStorage.setItem("ios-rules-platform",platform);}catch(err){}
 renderTabs();renderPlatforms();render(true);});
$("line").addEventListener("click",e=>{
 const b=e.target.closest("[data-line]");if(!b)return;
 line=b.dataset.line;
 try{localStorage.setItem("ios-rules-line",line);}catch(err){}
 renderLine();});
let debounce;
function syncClear(){
 const has=$("q").value.length>0;
 $("clear").style.display=has?"block":"none";
 $("kbd").style.display=has?"none":"block";}
$("q").addEventListener("input",()=>{
 queries[tab]=$("q").value;syncClear();
 clearTimeout(debounce);debounce=setTimeout(()=>render(true),60);});
$("clear").addEventListener("click",()=>{
 $("q").value="";queries[tab]="";syncClear();render(true);$("q").focus();});
document.addEventListener("keydown",e=>{
 if(e.isComposing)return;
 if((e.key==="/"&&document.activeElement!==$("q"))||
    ((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==="k")){
  e.preventDefault();$("q").focus();$("q").select();}
 if(e.key==="Escape"&&document.activeElement===$("q")){
  if($("q").value)$("clear").click();else $("q").blur();}});
new IntersectionObserver(es=>{
 if(es[0].isIntersecting&&DATA&&shown<results.length)render(false);
}).observe($("sentinel"));
const THEMES=[["system","跟随系统"],["light","浅色"],["dark","深色"]];
function applyTheme(mode){
 const dark=mode==="dark"||(mode==="system"&&
  matchMedia("(prefers-color-scheme: dark)").matches);
 document.documentElement.dataset.theme=dark?"dark":"light";
 document.documentElement.dataset.themeMode=mode;
 const th=THEMES.find(t=>t[0]===mode)||THEMES[0];mode=th[0];
 $("themeBtn").textContent=th[1];
 try{localStorage.setItem("ios-rules-theme",mode);}catch(e){}}
$("themeBtn").addEventListener("click",()=>{
 const cur=document.documentElement.dataset.themeMode||"system";
 const next=THEMES[(THEMES.findIndex(t=>t[0]===cur)+1)%3][0];
 applyTheme(next);});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change",()=>{
 if(document.documentElement.dataset.themeMode==="system")
  applyTheme("system");});
applyTheme(document.documentElement.dataset.themeMode||"system");
function decode(d){
 if(!d||!Array.isArray(d.rule)||!d.rule.length)throw new Error("数据格式旧");
 d.rewrite=d.rewrite||[];d.filter=d.filter||[];d.icons=d.icons||[];
 if(!Array.isArray(d.platforms)||!d.platforms.length)
  d.platforms=[{id:"QuantumultX",label:"Quantumult X"}];
 if(d.v!==3&&d.v!==4)throw new Error("数据格式旧");
 if(!d.raw_base||!d.cdn_base)throw new Error("数据缺链接基址");
 d.icons=d.icons.filter(i=>i&&i.name&&typeof i.count==="number");
 const bucket=n=>/[a-z]/i.test(n[0])?n[0].toUpperCase():"0-9";
 d.rule=d.rule.map(([name,extra,icon,per,zh,types])=>{
  const files={};
  per.forEach((fs,i)=>{
   if(!fs)return;
   const p=d.platforms[i].id;
   const base=extra?"rule/Extra/"+p+"/"+bucket(name)+"/"+name+"/"+name
                    :"rule/"+p+"/"+name+"/"+name;
   files[p]=fs.map(([suf,rules])=>({
    path:suf[0]==="!"?suf.slice(1):base+suf,rules}));});
  const o={name,extra:!!extra,files};if(icon)o.icon=icon;
  if(zh)o.zh=zh;if(types&&types.length)o.types=types;return o;});
 const FEXT={AdGuard:"txt",Anywhere:"arrs",Mihomo:"yaml",Egern:"yaml",
  Loon:"list",Shadowrocket:"list",SingBox:"json",Stash:"yaml",
  Surfboard:"list",Surge:"list"};
 const REXT={AdGuard:"txt",Anywhere:"amrs",Mihomo:"yaml",Egern:"yaml",
  Loon:"lpx",Shadowrocket:"srmodule",SingBox:"json",Stash:"stoverride",
  Surfboard:"list",Surge:"sgmodule"};
 for(const k of["rewrite","filter"])
  d[k]=d[k].map(([name,ext,rules,desc,icon,mitm,zh,types,per])=>{
   const src=mitm?"rewrite":k;
   const o={name,path:src+"/"+name+"."+ext,rules,files:{}};
   (per||[]).forEach((v,i)=>{
    if(!v)return;const pid=d.platforms[i].id;
    const native=src+"/"+pid+"/"+name+"."+(src==="rewrite"?REXT:FEXT)[pid];
    const adblock=()=>{const disk=pid==="Mihomo"?"Mihomo":pid;
     const e={AdGuard:"txt",Anywhere:"arrs",Mihomo:"yaml",
      Egern:"yaml",SingBox:"json",Stash:"yaml"}[pid]||"list";
     return "rule/"+disk+"/AdBlock."+e;};
    if(d.v===3){ // legacy single-file shape
     let path;
     if(pid==="QuantumultX")path=o.path;
     else if(k==="filter"&&name==="adblock"&&!mitm)path=adblock();
     else path=native;
     o.files[pid]=[{path,rules:v[0]}];return;}
    o.files[pid]=v.map(([code,rules,author])=>({rules,author,path:
     code==="f"?"filter/"+name+".list":
     code==="r"?"rewrite/"+name+"."+ext:
     code==="n"?native:
     code==="a"?adblock():
     code.slice(1)}));});
   if(desc)o.desc=desc;if(icon)o.icon=icon;if(mitm)o.mitm=mitm;
   if(zh)o.zh=zh;if(types&&types.length)o.types=types;return o;});
 // Counts always derived from the arrays themselves, so the sidebar
 // can never disagree with the list length (stale index.json files
 // carried a counts field that no longer matched their arrays).
 d.counts={rule:d.rule.length,rewrite:d.rewrite.length,
  filter:d.filter.length};
 return d;}
function refresh(){
 // Best-effort freshness: embedded index already rendered, so a
 // failed/slow fetch changes nothing. Root site copy is only
 // re-pushed manually; this keeps it current between pushes.
 const urls=["https://mingforge.github.io/ios-rules/index.json",
  "__CDN_BASE__/docs/index.json"];
 urls.forEach(u=>{
  const c=new AbortController();
  setTimeout(()=>c.abort(),8000);
  fetch(u,{signal:c.signal,cache:"no-cache"})
   .then(r=>r.ok?r.json():Promise.reject())
   .then(j=>{
    const d=decode(j);
    // Only ever upgrade: the two refresh URLs race, and CDN/Pages
    // caches can serve an older index (no type tags, stale counts).
    // Accepting it made tags flash then vanish and counts jump.
    if((d.updated||0)>(DATA.updated||0)){
     const y=scrollY,keep=Math.max(shown,96);
     DATA=d;
     if(!DATA.platforms.some(p=>p.id===platform))
      platform="QuantumultX";
     renderTabs();renderPlatforms();render(true);
     while(shown<keep&&shown<results.length)render(false);
     scrollTo(0,y);}})
   .catch(()=>{});});}
window.addEventListener("error",function(ev){
 if(!DATA)$("meta").innerHTML="页面脚本出错（"+esc(String(ev.message||"未知"))+
  "）。<button onclick='location.reload(true)'>重新加载</button>";});
setTimeout(function(){if(!DATA&&$("meta").textContent.indexOf("加载中")===0)
 $("meta").innerHTML="加载超时。<button onclick='location.reload(true)'>重新加载</button>";},4000);
function boot(){
  DATA=decode(__INDEX_JSON__);
  if(platform==="Clash")platform="Mihomo";
  if(!DATA.platforms.some(p=>p.id===platform))platform="QuantumultX";
  renderTabs();renderPlatforms();renderLine();render(true);
  clearTimeout(window.__rhGuard);
  refresh();}
function start(){
 try{boot();
 }catch(e){
  try{["ios-rules-theme","ios-rules-platform","ios-rules-line"]
   .forEach(k=>localStorage.removeItem(k));}catch(_){}
  platform="QuantumultX";line="raw";
  try{boot();return;}catch(_){}
  $("meta").innerHTML="数据解析失败（"+esc(e.message)+
   "）。<button onclick='location.reload(true)'>重新加载</button>";}}
start();
</script>
</body>
</html>"""



def _bucket(name: str) -> str:
    return name[0].upper() if name[:1].isalpha() else "0-9"


def _compact(index: dict) -> dict:
    """Shrink index.json: rule file paths are derivable from
    name/platform/extra, so store only the suffix after
    rule/<platform>/<name>/<name> (or the Extra equivalent);
    non-derivable paths are stored whole with a "!" prefix.
    923KB -> ~220KB, which matters on slow networks."""
    rule = []
    for s in index["rule"]:
        per_platform = []
        for platform in PLATFORMS:
            files = s["files"].get(platform)
            if not files:
                per_platform.append(None)
                continue
            if s["extra"]:
                base = (f"rule/Extra/{platform}/{_bucket(s['name'])}/"
                        f"{s['name']}/{s['name']}")
            else:
                base = f"rule/{platform}/{s['name']}/{s['name']}"
            per_platform.append([
                [f["path"][len(base):] if f["path"].startswith(base)
                 else "!" + f["path"], f["rules"]] for f in files])
        rule.append([s["name"], 1 if s["extra"] else 0,
                     s.get("icon", ""), per_platform,
                     s.get("zh", ""), s.get("types", [])])

    def flat(items, sub):
        # v4: per-client value is a variant list [[code, rules], ...]
        # (merged same-name cards carry .list + .snippet on QX).
        # Codes keep paths derivable: f=filter/<name>.list,
        # r=rewrite/<name>.<ext>, n=rewrite/<client>/<name>.<native>,
        # a=rule/<client>/AdBlock.*, "!<path>" = stored whole.
        # Multi-variant chips also carry the author/source as a
        # third element ([code, rules, author]); older pages
        # destructure only [code, rules] and ignore it.
        out = []
        for it in items:
            ext = it["path"].rsplit(".", 1)[-1]
            per = []
            for entry in PLATFORMS:
                variants = it.get("files", {}).get(entry)
                if not variants:
                    per.append(None)
                    continue
                coded = []
                for f in variants:
                    path = f["path"]
                    if path == f"filter/{it['name']}.list":
                        code = "f"
                    elif path == f"rewrite/{it['name']}.{ext}":
                        code = "r"
                    elif path == (f"rewrite/{entry}/{it['name']}"
                                  + REWRITE_EXT.get(entry, "")):
                        code = "n"
                    elif "/AdBlock." in path:
                        code = "a"
                    else:
                        code = "!" + path
                    if f.get("author"):
                        coded.append([code, f["rules"], f["author"]])
                    else:
                        coded.append([code, f["rules"]])
                per.append(coded)
            out.append([it["name"], ext, it["rules"],
                        it.get("desc", ""), it.get("icon", ""),
                        int(it.get("mitm") or 0),
                        it.get("zh", ""), it.get("types", []), per])
        return out

    return {"v": 4, "updated": index.get("updated", 0),
            "repo": index["repo"],
            "raw_base": index["raw_base"], "cdn_base": index["cdn_base"],
            "platforms": index["platforms"], "counts": index["counts"],
            "rule": rule, "rewrite": flat(index["rewrite"], "rewrite"),
            "filter": flat(index["filter"], "filter"),
            "icons": index.get("icons", [])}


# Same-app aliases across upstreams: normalized stem -> display
# name. fmz200 splits by Chinese app name, ddgksf2013 ships
# English *Ads.conf, ZenmoFeiShi ships pinyin/English stems with a
# -ZenmoFeiShi suffix; without this map the same app shows as
# two/three cards. Display name is the card name.
APP_ALIASES = {
    "didichuxing": "滴滴出行", "滴滴出行": "滴滴出行",
    "hp": "虎扑", "虎扑": "虎扑",
    "mt": "美团", "美团": "美团",
    "pinduoduo": "拼多多", "拼多多": "拼多多",
    "sf": "顺丰快递", "顺丰快递": "顺丰快递",
    "smzdm": "什么值得买", "什么值得买": "什么值得买",
    "tb": "百度贴吧", "tieba": "百度贴吧", "百度贴吧": "百度贴吧",
    "th": "途虎养车", "途虎养车": "途虎养车",
    "wb": "微博", "weibo": "微博", "微博去广告净化": "微博",
    "youtube": "YouTube",
    "keep": "Keep", "soul": "Soul", "reddit": "Reddit",
    "amap": "高德地图", "高德地图": "高德地图",
    "caiyun": "彩云天气", "彩云天气": "彩云天气",
    "cainiao": "菜鸟裹裹", "菜鸟裹裹": "菜鸟裹裹",
    "chelaile": "车来了", "车来了": "车来了",
    "chinaunicom": "中国联通", "中国联通": "中国联通",
    "goofish": "闲鱼", "闲鱼": "闲鱼",
    "mojiweather": "墨迹天气", "墨迹天气": "墨迹天气",
    "qishuiMusic".lower(): "汽水音乐", "汽水音乐": "汽水音乐",
    "taopiaopiao": "淘票票", "淘票票": "淘票票",
    "xiaoyuzhou": "小宇宙", "小宇宙": "小宇宙",
    "bilibilicomics": "哔哩哔哩漫画", "哔哩哔哩漫画": "哔哩哔哩漫画",
    "bing": "Bing", "bingsimplify": "Bing",
    "netease": "网易云音乐", "网易云音乐": "网易云音乐",
    "neteasemail": "网易邮箱", "网易邮箱": "网易邮箱",
    "ximalaya": "喜马拉雅", "喜马拉雅": "喜马拉雅",
    "wechat": "微信公众号", "微信公众号": "微信公众号",
    # ZenmoFeiShi-only apps: readable card names.
    "txvideoad": "腾讯视频", "biliviewadrewrite": "哔哩哔哩",
    "helloobike": "哈啰", "hlwxxremoveads": "黑料不打烊",
    "txsportsadclean": "腾讯体育", "xheyadclean": "今日水印相机",
    "tilingsalesadremove": "瓜子影视", "wxpuredominion": "微信小程序净化",
    "t3": "T3出行",
    # xingjiu29 (杏九) app names vs existing same-app cards.
    "山姆": "山姆会员商店", "山姆会员商店": "山姆会员商店",
    "亚朵开屏": "亚朵", "亚朵": "亚朵",
    "星巴克中国": "星巴克",
}


def _app_key(name: str) -> str:
    """Canonical same-app key for a flat entry name."""
    stem = re.sub(r"-(ZenmoFeiShi|xingjiu29|nekosayax)$", "", name)
    stem = re.sub(r"(Ads|Ad)$", "", stem)
    norm = re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", stem.lower())
    return APP_ALIASES.get(norm, norm)


def _freshness_dates(root) -> dict:
    if root is None:
        return {}
    try:
        data = json.loads((Path(root) / "tools" / "freshness.json")
                          .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: (v.get("date") or "") for k, v in data.items()
            if isinstance(v, dict)}


def merge_flat(entries: list, root=None) -> list:
    """Merge same-app flat entries into one card, newest wins.

    去广告 had same-name pairs (filter/<name>.list domain intercept
    + rewrite/<name>.snippet script purification) and same-app
    duplicates across the three upstreams (fmz200 / ddgksf2013 /
    ZenmoFeiShi, often under different names). One card per app:
    the QX snippet/conf variant shown is the newest by
    tools/freshness.json (last content change; an upstream that
    updates faster wins, a stale duplicate is hidden from the
    site but stays in the repo). The .list domain-intercept chip
    is complementary, not a duplicate, and is kept. Non-QX native
    modules (fmz200 split, the only upstream originals) are kept
    from whichever entry carries them. files[platform] is a list
    of variants for every flat entry."""
    dates = _freshness_dates(root)
    by_app: dict = {}
    for e in entries:
        by_app.setdefault(_app_key(e["name"]), []).append(e)
    out = []
    for key, group in by_app.items():
        rewrite_entries = [e for e in group
                           if e["path"].startswith("rewrite/")]
        # Newest rewrite variant is primary; ties keep fmz200-style
        # plain names over suffixed/Ads names for stability.
        def rank(e):
            return (dates.get(e["path"], ""),
                    0 if e["name"].endswith(
                        ("-ZenmoFeiShi", "-xingjiu29")) else 1,
                    0 if e["name"].endswith("Ads") else 1)
        primary_src = (max(rewrite_entries, key=rank)
                       if rewrite_entries else group[0])
        primary = dict(primary_src)
        if key in APP_ALIASES.values():
            primary["name"] = key
        else:
            primary["name"] = re.sub(
                r"-(ZenmoFeiShi|xingjiu29|nekosayax)$", "", primary["name"])
        files: dict = {}
        types: list = []
        for e in group:
            is_primary = e is primary_src
            for platform, f in e.get("files", {}).items():
                if platform == "QuantumultX" and not is_primary \
                        and e["path"].startswith("rewrite/"):
                    continue  # stale duplicate snippet/conf: hidden
                variants = files.setdefault(platform, [])
                if all(v["path"] != f["path"] for v in variants):
                    variants.append(f)
                    if is_primary or e["path"].startswith("filter/"):
                        for t in e.get("types", []):
                            if t not in types:
                                types.append(t)
        for variants in files.values():
            # Fuller variant first: clicking a card copies
            # variants[0] and the card shows its rule count, so
            # the variant covering the most rules must lead
            # (58汽车 filter .list 31 over rewrite .snippet 2,
            # not the other way round). Ties keep the upstream
            # preference: xingjiu29 native (actively maintained
            # fourth upstream), then rewrite/, then filter/ .list.
            variants.sort(key=lambda f: (
                -f.get("rules", 0),
                0 if "-xingjiu29." in f["path"] else
                1 if f["path"].startswith("rewrite/") else 2))
        primary["files"] = files
        primary["types"] = types
        primary["zh"] = subtitle(primary["name"])
        mitms = [int(e.get("mitm") or 0) for e in group]
        primary["mitm"] = 1 if 1 in mitms else (2 if 2 in mitms else 0)
        if not primary.get("desc"):
            primary["desc"] = next(
                (e["desc"] for e in group if e.get("desc")), "")
        out.append(primary)
    out.sort(key=lambda e: e["name"].lower())
    return out

def scan_native_only(root: Path) -> list:
    """xingjiu29 Loon/Surge native modules (rewrite/<client>/
    <app>-xingjiu29.lpx/.sgmodule) as flat entries. Apps with
    no QX original still get a card on the client(s) the
    upstream actually ships; merge_flat folds them into the
    same-app card when one exists."""
    out = []
    for client, ext in (("Loon", ".lpx"), ("Surge", ".sgmodule"),
                        ("Egern", ".yaml")):
        folder = root / "rewrite" / client
        if not folder.is_dir():
            continue
        natives = sorted(folder.glob(f"*-xingjiu29{ext}")) + \
            sorted(folder.glob(f"*-nekosayax{ext}"))
        for f in natives:
            if count_rules(f) == 0:
                continue
            name = re.sub(r"-(xingjiu29|nekosayax)$", "", f.stem)
            rel = f.relative_to(root).as_posix()
            out.append({
                "name": name, "path": rel,
                "rules": count_rules(f),
                "files": {client: {"path": rel,
                                   "rules": count_rules(f),
                                   "dropped": 0}},
                "desc": rewrite_desc(f),
                "types": rule_types(f),
                "zh": subtitle(name),
            })
    return out


# Display name per upstream, matched against the generated file
# header (first lines carry the source repo, e.g.
# "# Soul (rewrite, split from fmz200/wool_scripts ...)",
# "# Sources: ddgksf2013/Filter/WeChat.list",
# "# 亚朵开屏 (Surge, upstream-native fmz200/wool_scripts)").
# Earliest marker in the header wins, so a multi-source header
# credits its first-listed source. The -xingjiu29/-ZenmoFeiShi
# filename suffixes (generate.py guarantees them for those two
# upstreams) are checked first and need no file read.
_AUTHOR_MARKERS = (("xingjiu29/", "杏九"),
                   ("ZenmoFeiShi", "怎么肥事"),
                   ("nekosayax", "nekosayax"),
                   ("ddgksf2013", "ddgksf2013"),
                   ("fmz200", "fmz200"),
                   ("Hey-sayiwanna", "Hey-sayiwanna"))


def variant_author(root: Path, path: str) -> str:
    """Author/source display name for a flat variant file, from
    its filename suffix or generated header. "" when the header
    names no known upstream (chip then shows no author rather
    than a guessed one)."""
    if "-xingjiu29." in path:
        return "杏九"
    if "-ZenmoFeiShi." in path:
        return "怎么肥事"
    if "-nekosayax." in path:
        return "nekosayax"
    try:
        head = (root / path).read_text(
            encoding="utf-8", errors="replace")[:600]
    except OSError:
        return ""
    hits = [(head.find(marker), name)
            for marker, name in _AUTHOR_MARKERS if marker in head]
    return min(hits)[1] if hits else ""


def build_site(root: Path, icons_cap: int = 120) -> dict:
    rule = scan_rules(root)
    rewrite = scan_flat(root, "rewrite", (".snippet", ".conf"),
                        desc=True)
    filter_ = scan_flat(root, "filter", (".list",))
    # By function: ad removal/purification (blocking or script)
    # goes to 去广告, unified across clients; 重写 keeps only
    # non-ad enhancement. mitm=1 marks entries that need MITM
    # decryption (card tag); mitm=2 marks rewrite/-sourced
    # entries that do not (host/IP reject only) -- the compact
    # decoder uses either value to resolve paths under rewrite/.
    ad_rewrite = [e for e in rewrite if is_ad_entry(root, e)]
    ad_rewrite += scan_native_only(root)
    rewrite = [e for e in rewrite if not is_ad_entry(root, e)]
    for e in ad_rewrite:
        e["mitm"] = 1 if needs_mitm(root, e) else 2
    for e in filter_:
        if not e.get("desc"):
            e["desc"] = ("去广告域名集" if e["name"] == "adblock"
                         else "拦截广告域名")
    filter_ = merge_flat(filter_ + ad_rewrite, root)
    rewrite = merge_flat(rewrite, root)
    # Multi-variant cards render one chip per variant; each chip
    # is labeled with its author/source so same-format variants
    # (杏九 .sgmodule vs fmz200 .sgmodule on 亚朵/Surge) and
    # cross-format pairs (.snippet vs .list on QX) are told apart
    # by who wrote them, not just by extension.
    for entry in rewrite + filter_:
        for variants in entry.get("files", {}).values():
            if len(variants) > 1:
                for v in variants:
                    v["author"] = variant_author(root, v["path"])
    _main = sorted({s["name"] for s in rule if not s["extra"]})
    _flat = sorted({_clean(s["name"]) for s in rewrite + filter_})
    _extra = sorted({s["name"] for s in rule if s["extra"]})
    _famous = [n for n in ICON_ALIASES
               if n in set(_main + _flat + _extra)]
    names = list(dict.fromkeys(
        DISK_PLATFORMS + _famous + _main + _flat + _extra))
    icons = resolve_icons(root, names, icons_cap)
    icons.update(ICON_OVERRIDES)
    for entry in rule:
        if icons.get(entry["name"]):
            entry["icon"] = icons[entry["name"]]
    for entry in rewrite + filter_:
        if icons.get(_clean(entry["name"])):
            entry["icon"] = icons[_clean(entry["name"])]
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    index = {
        "updated": int(time.time()),
        "repo": "mingforge/ios-rules",
        "raw_base": RAW_BASE,
        "cdn_base": CDN_BASE,
        "platforms": [{
            "id": p,
            "label": PLATFORM_LABELS.get(p, p),
            "icon": icons.get("Mihomo" if p == "Mihomo" else p, ""),
        } for p in PLATFORMS],
        "counts": {"rule": len(rule), "rewrite": len(rewrite),
                   "filter": len(filter_), "icons": len(ICON_SETS)},
        "rule": rule,
        "rewrite": rewrite,
        "filter": filter_,
        "icons": ICON_SETS,
    }
    text = json.dumps(_compact(index), ensure_ascii=False, separators=(",", ":"))
    (docs / "index.json").write_text(text + "\n", encoding="utf-8")
    embedded = text.replace("</", "<\\/").replace("<!--", "<\\!--")
    html = (INDEX_HTML.replace("__RAW_BASE__", RAW_BASE)
            .replace("__CDN_BASE__", CDN_BASE)
            .replace("__LOGO_DATA_URI__", LOGO_DATA_URI)
            .replace("__INDEX_JSON__", embedded))
    if "__LOGO_DATA_URI__" in html or html.count(LOGO_DATA_URI) != 3:
        raise ValueError("logo placeholder not replaced in icon/touch/sidebar")
    # A malformed embedded index kills the whole page script at
    # parse time (stuck on 加载中, no error handler). Fail the
    # build instead of shipping that.
    if "__INDEX_JSON__" in html or html.count("DATA=decode(") != 1:
        raise ValueError("embedded index placeholder not replaced once")
    if ("DATA=decode(" + embedded + ");") not in html:
        raise ValueError("embedded index does not round-trip into html")
    json.loads(text)
    (docs / "index.html").write_text(html, encoding="utf-8")
    stats = {
        "rule": len(rule), "rewrite": len(rewrite),
        "filter": len(filter_),
        "icons": sum(1 for v in icons.values() if v),
        "index_bytes": len(text.encode("utf-8")),
    }
    print(f"site: rule {stats['rule']}, rewrite {stats['rewrite']}, "
          f"filter {stats['filter']}, icons {stats['icons']}, "
          f"index.json {stats['index_bytes']} bytes -> docs/")
    return stats


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".",
                        help="repo root (default: .)")
    parser.add_argument("--icons-cap", type=int, default=120,
                        help="max new icon lookups per run")
    args = parser.parse_args(argv)
    build_site(Path(args.root), args.icons_cap)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
