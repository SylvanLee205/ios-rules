#!/usr/bin/env python3
"""Build the ios-rules search site (docs/index.html + docs/index.json).

Scans rule/ (flat main layer) and rule/Extra/ (v2fly long-tail
layer) and emits a compact JSON index -- service name, platform,
Extra flag, file paths and rule counts only, never rule contents --
plus a single self-contained static search page. The page lets
anyone find a service by name and copy its raw / jsDelivr
subscription links without browsing GitHub directories (which
truncate at 1000 entries).

Usage: python3 tools/build_site.py [--root DIR]
Deterministic: sorted output, no timestamps.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

PLATFORMS = ["QuantumultX", "Surge", "Clash", "Loon", "Shadowrocket",
             "AdGuard"]
RAW_BASE = "https://raw.githubusercontent.com/mingforge/ios-rules/main"
CDN_BASE = "https://cdn.jsdelivr.net/gh/mingforge/ios-rules@main"


def count_rules(path: Path) -> int:
    """Count rule lines: non-empty, not comments (# or //)."""
    n = 0
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if s and not s.startswith("#") and not s.startswith("//"):
                    n += 1
    except OSError:
        return 0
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


def scan(root: Path) -> list:
    services = []
    rule_dir = root / "rule"
    for platform in PLATFORMS:
        plat_dir = rule_dir / platform
        if not plat_dir.is_dir():
            continue
        # Platform-root list files (AdBlock, Example, ...).
        for f in sorted(plat_dir.iterdir()):
            if f.is_file() and f.suffix in (".list", ".txt"):
                services.append({
                    "name": f.stem,
                    "platform": platform,
                    "extra": False,
                    "files": [{
                        "path": f.relative_to(root).as_posix(),
                        "rules": count_rules(f),
                    }],
                })
        # Main-layer services: rule/<Platform>/<Service>/.
        for svc_dir in sorted(plat_dir.iterdir()):
            if not svc_dir.is_dir():
                continue
            files = service_files(root, svc_dir)
            if files:
                services.append({
                    "name": svc_dir.name,
                    "platform": platform,
                    "extra": False,
                    "files": files,
                })
        # Extra layer: rule/Extra/<Platform>/<Bucket>/<Service>/.
        extra_dir = rule_dir / "Extra" / platform
        if extra_dir.is_dir():
            for bucket_dir in sorted(extra_dir.iterdir()):
                if not bucket_dir.is_dir():
                    continue
                for svc_dir in sorted(bucket_dir.iterdir()):
                    if not svc_dir.is_dir():
                        continue
                    files = service_files(root, svc_dir)
                    if files:
                        services.append({
                            "name": svc_dir.name,
                            "platform": platform,
                            "extra": True,
                            "files": files,
                        })
    services.sort(key=lambda s: (s["name"].lower(), s["platform"],
                                 s["extra"]))
    return services


INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ios-rules 分流规则搜索</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#111418;color:#e6e9ee;
 font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
header{padding:20px 16px 8px;max-width:960px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}
.sub{color:#9aa4b2;font-size:13px;margin:0 0 14px}
.sub a{color:#f2a93b;text-decoration:none}
#q{width:100%;padding:12px 14px;font-size:16px;border-radius:10px;
 border:1px solid #2c333d;background:#1a1f26;color:#e6e9ee;outline:none}
#q:focus{border-color:#f2a93b}
.tabs{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}
.tabs button{padding:6px 14px;border-radius:999px;border:1px solid #2c333d;
 background:#1a1f26;color:#c8d0da;font-size:14px;cursor:pointer}
.tabs button.on{background:#f2a93b;border-color:#f2a93b;color:#191204;
 font-weight:600}
#meta{color:#9aa4b2;font-size:13px;margin:8px 0}
main{max-width:960px;margin:0 auto;padding:0 16px 40px}
.card{background:#1a1f26;border:1px solid #262d37;border-radius:12px;
 padding:12px 14px;margin:10px 0;cursor:pointer}
.card:hover{border-color:#3a434f}
.name{font-size:16px;font-weight:600;word-break:break-all}
.badge{display:inline-block;font-size:11px;padding:1px 7px;border-radius:999px;
 background:#2c333d;color:#c8d0da;margin-left:8px;vertical-align:2px}
.badge.extra{background:#3d2f14;color:#f2c14e}
.info{color:#9aa4b2;font-size:13px;margin-top:3px}
.files{display:none;margin-top:10px;border-top:1px solid #262d37;
 padding-top:10px;cursor:default}
.card.open .files{display:block}
.file{margin:8px 0}
.fname{font-size:13px;color:#c8d0da;word-break:break-all}
.btns{display:flex;gap:8px;margin-top:5px;flex-wrap:wrap}
.btns button{padding:5px 12px;border-radius:8px;border:1px solid #2c333d;
 background:#232a33;color:#e6e9ee;font-size:13px;cursor:pointer}
.btns button:active{background:#f2a93b;color:#191204}
#more{display:block;margin:18px auto;padding:10px 28px;border-radius:10px;
 border:1px solid #2c333d;background:#1a1f26;color:#e6e9ee;font-size:15px;
 cursor:pointer}
footer{max-width:960px;margin:0 auto;padding:0 16px 30px;color:#9aa4b2;
 font-size:13px}
footer a{color:#f2a93b;text-decoration:none}
</style>
</head>
<body>
<header>
<h1>ios-rules 分流规则</h1>
<p class="sub">自有规则库：bm7 底子 + v2fly 等多源每日合并。
仓库：<a href="https://github.com/mingforge/ios-rules">mingforge/ios-rules</a></p>
<input id="q" type="search" placeholder="搜服务名，如 Netflix、OpenAI、Telegram…"
 autocomplete="off">
<div class="tabs" id="tabs"></div>
<div id="meta">加载中…</div>
</header>
<main id="list"></main>
<button id="more" hidden>显示更多</button>
<footer>主目录为常用服务（与 blackmatrix7 相同的平铺找法）；
标「Extra」的是 v2fly 长尾服务，放在 rule/Extra/ 分层里，
订阅直链一样可用。点卡片展开文件，复制 raw 或 jsDelivr 直链订阅。</footer>
<script>
"use strict";
const RAW="__RAW_BASE__/", CDN="__CDN_BASE__/";
const PAGE=60;
let all=[], platform="QuantumultX", query="", shown=PAGE;
const $=id=>document.getElementById(id);
function esc(s){return s.replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",
 ">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function filtered(){
 const q=query.trim().toLowerCase();
 return all.filter(s=>s.platform===platform &&
  (!q||s.name.toLowerCase().includes(q)));
}
function render(){
 const rows=filtered();
 $("meta").textContent=platform+" 共 "+rows.length+" 个服务"+
  (query?"（搜索「"+query+"」）":"");
 const html=rows.slice(0,shown).map(s=>{
  const total=s.files.reduce((a,f)=>a+f.rules,0);
  const files=s.files.map(f=>{
   const fname=f.path.split("/").pop();
   return '<div class="file"><div class="fname">'+esc(f.path)+
    " · "+f.rules+' 条</div><div class="btns">'+
    '<button data-url="'+esc(RAW+f.path)+'">复制 raw 直链</button>'+
    '<button data-url="'+esc(CDN+f.path)+'">复制 jsDelivr 直链</button>'+
    "</div></div>"}).join("");
  return '<div class="card"><div class="name">'+esc(s.name)+
   (s.extra?'<span class="badge extra">Extra</span>':"")+
   '</div><div class="info">'+s.files.length+" 个文件 · 共 "+total+
   ' 条规则</div><div class="files">'+files+"</div></div>"}).join("");
 $("list").innerHTML=html||'<p class="info">没找到，换个名字试试。</p>';
 $("more").hidden=rows.length<=shown;
 document.querySelectorAll(".card").forEach(c=>{
  c.addEventListener("click",e=>{
   if(e.target.tagName==="BUTTON")return;
   c.classList.toggle("open")})});
 document.querySelectorAll(".btns button").forEach(b=>{
  b.addEventListener("click",async()=>{
   try{await navigator.clipboard.writeText(b.dataset.url);
    b.textContent="已复制 ✓"}
   catch(e){prompt("复制这个链接：",b.dataset.url)}
   setTimeout(()=>{b.textContent=b.textContent.replace("已复制 ✓",
    b.dataset.url.startsWith(CDN)?"复制 jsDelivr 直链":"复制 raw 直链")},
    1500)})});
}
function buildTabs(platforms){
 $("tabs").innerHTML=platforms.map(p=>
  '<button data-p="'+esc(p)+'"'+(p===platform?' class="on"':"")+">"+
  esc(p)+"</button>").join("");
 document.querySelectorAll("#tabs button").forEach(b=>{
  b.addEventListener("click",()=>{
   platform=b.dataset.p;shown=PAGE;buildTabs(platforms);render()})});
}
$("q").addEventListener("input",e=>{query=e.target.value;shown=PAGE;render()});
$("more").addEventListener("click",()=>{shown+=PAGE;render()});
fetch("index.json").then(r=>r.json()).then(d=>{
 all=d.services;buildTabs(d.platforms);render();
}).catch(()=>{$("meta").textContent="索引加载失败，请刷新重试。"});
</script>
</body>
</html>
"""


def build_site(root: Path) -> dict:
    services = scan(root)
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    index = {
        "repo": "mingforge/ios-rules",
        "raw_base": RAW_BASE,
        "cdn_base": CDN_BASE,
        "platforms": PLATFORMS,
        "services": services,
    }
    text = json.dumps(index, ensure_ascii=False, separators=(",", ":"))
    (docs / "index.json").write_text(text + "\n", encoding="utf-8")
    html = (INDEX_HTML.replace("__RAW_BASE__", RAW_BASE)
            .replace("__CDN_BASE__", CDN_BASE))
    (docs / "index.html").write_text(html, encoding="utf-8")
    stats = {
        "services": len(services),
        "extra": sum(1 for s in services if s["extra"]),
        "index_bytes": len(text.encode("utf-8")),
    }
    print(f"site: {stats['services']} service entries "
          f"({stats['extra']} Extra), index.json "
          f"{stats['index_bytes']} bytes -> docs/")
    return stats


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".",
                        help="repo root (default: .)")
    args = parser.parse_args(argv)
    build_site(Path(args.root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
