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


def primary_domain(root: Path, name: str, files: list) -> str:
    """Best-guess main domain of a service, for its site icon."""
    domains = []
    for f in files[:1]:
        try:
            text = (root / f["path"]).read_text(
                encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("//"):
                continue
            parts = s.split(",")
            if len(parts) >= 2 and parts[0].strip().upper() in (
                    "DOMAIN-SUFFIX", "HOST-SUFFIX", "DOMAIN", "HOST"):
                d = parts[1].strip().lower().lstrip(".")
                if "." in d and "*" not in d:
                    domains.append(d)
    if not domains:
        return ""
    key = "".join(c for c in name.lower() if c.isalnum())
    named = [d for d in domains
             if key and key in d.replace("-", "").replace(".", "")]
    pool = named or domains
    # Prefer registrable-looking domains: fewest labels, then shortest.
    exact = [d for d in pool
             if d.split(".")[0].replace("-", "") == key]
    if exact:
        pool = exact
    return min(pool, key=lambda d: (d.count("."),
                                    0 if d.endswith(".com") else 1,
                                    len(d)))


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
    cache = {}
    for s in services:
        if s["name"] not in cache:
            cache[s["name"]] = primary_domain(root, s["name"], s["files"])
        if cache[s["name"]]:
            s["domain"] = cache[s["name"]]
    return services


INDEX_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 64 64%27%3E%3Crect width=%2764%27 height=%2764%27 rx=%2714%27 fill=%27%23e8930c%27/%3E%3Ctext x=%2732%27 y=%2744%27 font-size=%2730%27 font-weight=%27800%27 fill=%27%23fff8ec%27 text-anchor=%27middle%27 font-family=%27sans-serif%27%3EiR%3C/text%3E%3C/svg%3E">
<title>ios-rules 分流规则搜索</title>
<meta name="description" content="自有 iOS 分流规则库：QuantumultX / Surge / Clash / Loon / Shadowrocket / AdGuard，每日多源合并更新，搜索服务名复制订阅直链。">
<style>
:root{color-scheme:light;--bg:#fdf6ea;--panel:#fffdf8;--panel2:#ffffff;
 --line:#f0e2c8;--text:#3d3225;--muted:#9a8a72;--amber:#e8930c;
 --amber2:#c77400;--soft:#fbeed3}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
 font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",
 "Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--amber2);text-decoration:none}
a:hover{text-decoration:underline}
.hero{position:relative;overflow:hidden;padding:56px 20px 34px;
 text-align:center;
 background:radial-gradient(760px 320px at 50% -100px,
 rgba(242,169,59,.35),transparent 65%),
 linear-gradient(180deg,#fff3da,#fdf6ea)}
.logo{width:54px;height:54px;margin:0 auto 16px;border-radius:15px;
 background:linear-gradient(140deg,#ffb340,#e07b1f);
 display:flex;align-items:center;justify-content:center;
 font-size:27px;font-weight:800;color:#fff8ec;
 box-shadow:0 10px 26px rgba(224,123,31,.35)}
h1{font-size:36px;margin:0;letter-spacing:.5px;color:#43331c}
h1 .amber{color:var(--amber)}
.tagline{color:var(--muted);font-size:15px;margin:10px auto 0;
 max-width:560px;line-height:1.65}
.stats{display:flex;gap:10px;justify-content:center;flex-wrap:wrap;
 margin:22px 0 4px}
.stat{background:rgba(255,255,255,.75);border:1px solid var(--line);
 border-radius:12px;padding:9px 18px;min-width:104px;
 box-shadow:0 3px 12px rgba(180,130,50,.08)}
.stat b{display:block;font-size:19px;color:var(--amber2)}
.stat span{font-size:12px;color:var(--muted)}
.searchwrap{max-width:680px;margin:26px auto 0;position:relative}
.searchwrap svg{position:absolute;left:18px;top:50%;
 transform:translateY(-50%);opacity:.45}
#q{width:100%;padding:17px 20px 17px 50px;font-size:17px;
 border-radius:999px;border:1px solid #ecd9b4;background:#fffdf8;
 color:var(--text);outline:none;
 box-shadow:0 12px 30px rgba(180,130,50,.16)}
#q::placeholder{color:#bfae93}
#q:focus{border-color:var(--amber);
 box-shadow:0 0 0 3px rgba(242,169,59,.25),0 12px 30px rgba(180,130,50,.16)}
.hot{margin:15px auto 0;color:var(--muted);font-size:13px}
.hot button{margin:0 3px;padding:4px 12px;border-radius:999px;
 border:1px solid var(--line);background:rgba(255,255,255,.7);
 color:#7a6a50;font-size:13px;cursor:pointer}
.hot button:hover{border-color:var(--amber);color:var(--amber2)}
.wrap{max-width:1040px;margin:0 auto;padding:0 18px}
.tabs{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;
 margin:30px 0 6px}
.tabs button{padding:8px 18px;border-radius:999px;
 border:1px solid var(--line);background:var(--panel);
 color:#7a6a50;font-size:14.5px;cursor:pointer;transition:.15s;
 box-shadow:0 2px 8px rgba(180,130,50,.06)}
.tabs button:hover{border-color:#e3c88f}
.tabs button.on{background:var(--amber);border-color:var(--amber);
 color:#2a1a00;font-weight:700}
.tabs button .n{opacity:.65;font-size:12px;margin-left:5px}
#meta{color:var(--muted);font-size:13.5px;text-align:center;
 margin:14px 0 4px}
#list{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));
 gap:13px;padding:14px 0 8px}
.card{background:var(--panel);border:1px solid var(--line);
 border-radius:15px;padding:16px 17px 14px;transition:.15s;
 box-shadow:0 3px 14px rgba(180,130,50,.07)}
.card:hover{border-color:#e8cf9c;background:var(--panel2);
 transform:translateY(-1px);box-shadow:0 8px 22px rgba(180,130,50,.13)}
.card .top{display:flex;align-items:center;gap:8px;min-height:24px}
.avatar{position:relative;overflow:hidden;flex:none;width:38px;height:38px;border-radius:11px;
 display:flex;align-items:center;justify-content:center;
 font-size:17px;font-weight:750;color:#fff;text-shadow:0 1px 2px rgba(0,0,0,.18)}
.card .top .name{flex:1;min-width:0}
.avatar-letter{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}
.avatar img{position:relative;z-index:1;width:100%;height:100%;object-fit:cover;border-radius:11px;background:transparent}
.name{font-size:16.5px;font-weight:650;word-break:break-all}
.badge{flex:none;font-size:11px;padding:2px 8px;border-radius:999px;
 background:var(--soft);color:#a07c3f}
.badge.extra{background:#fde8c4;color:var(--amber2)}
.info{color:var(--muted);font-size:13px;margin-top:6px}
.btns{display:flex;gap:8px;margin-top:13px;flex-wrap:wrap}
.btns button{flex:1;padding:8px 6px;border-radius:9px;
 border:1px solid #ecd9b4;background:#fffaf0;color:#6b5a3e;
 font-size:13px;cursor:pointer;white-space:nowrap;transition:.15s}
.btns button:hover{border-color:var(--amber);color:var(--amber2)}
.btns button.done{background:var(--amber);border-color:var(--amber);
 color:#fff8ec;font-weight:700}
.morefiles{margin-top:11px;border-top:1px dashed var(--line);
 padding-top:11px;display:none}
.card.open .morefiles{display:block}
.file{margin:9px 0}
.fname{font-size:12.5px;color:#7a6a50;word-break:break-all}
.toggle{margin-top:11px;background:none;border:none;color:var(--muted);
 font-size:13px;cursor:pointer;padding:0}
.toggle:hover{color:var(--amber2)}
.empty{grid-column:1/-1;text-align:center;color:var(--muted);
 padding:52px 0;font-size:15px}
#more[hidden]{display:none}
#more{display:block;margin:20px auto 6px;padding:11px 34px;
 border-radius:999px;border:1px solid var(--line);
 background:var(--panel);color:var(--text);font-size:15px;cursor:pointer}
#more:hover{border-color:var(--amber);color:var(--amber2)}
footer{max-width:1040px;margin:34px auto 0;padding:22px 18px 40px;
 border-top:1px solid var(--line);color:var(--muted);
 font-size:13.5px;line-height:1.8}
@media(max-width:560px){h1{font-size:29px}.hero{padding-top:40px}
 #list{grid-template-columns:1fr}}

@media(prefers-color-scheme:dark){
:root:not([data-theme="light"]){color-scheme:dark;--bg:#14110d;
 --panel:#201b15;--panel2:#27211a;--line:#38301f;--text:#f0e8da;
 --muted:#a89a82;--amber:#f2a93b;--amber2:#ffc25e;--soft:#332a1a}
:root:not([data-theme="light"]) .hero{
 background:radial-gradient(760px 320px at 50% -100px,
 rgba(242,169,59,.24),transparent 65%),
 linear-gradient(180deg,#211a11,#14110d)}
:root:not([data-theme="light"]) h1{color:#f5ecdc}
:root:not([data-theme="light"]) .stat{background:rgba(255,255,255,.05)}
:root:not([data-theme="light"]) #q{background:#211c15;
 border-color:#453a26;box-shadow:0 12px 30px rgba(0,0,0,.45)}
:root:not([data-theme="light"]) #q::placeholder{color:#7d7059}
:root:not([data-theme="light"]) .hot button{background:rgba(255,255,255,.05);
 color:#cbbfa5}
:root:not([data-theme="light"]) .tabs button{color:#cbbfa5;
 box-shadow:none}
:root:not([data-theme="light"]) .card{box-shadow:0 3px 14px rgba(0,0,0,.3)}
:root:not([data-theme="light"]) .btns button{background:#2a2318;
 border-color:#453a26;color:#e5d9c2}
:root:not([data-theme="light"]) .fname{color:#cbbfa5}
}
:root[data-theme="dark"]{color-scheme:dark;--bg:#14110d;
 --panel:#201b15;--panel2:#27211a;--line:#38301f;--text:#f0e8da;
 --muted:#a89a82;--amber:#f2a93b;--amber2:#ffc25e;--soft:#332a1a}
:root[data-theme="dark"] .hero{
 background:radial-gradient(760px 320px at 50% -100px,
 rgba(242,169,59,.24),transparent 65%),
 linear-gradient(180deg,#211a11,#14110d)}
:root[data-theme="dark"] h1{color:#f5ecdc}
:root[data-theme="dark"] .stat{background:rgba(255,255,255,.05)}
:root[data-theme="dark"] #q{background:#211c15;border-color:#453a26;
 box-shadow:0 12px 30px rgba(0,0,0,.45)}
:root[data-theme="dark"] #q::placeholder{color:#7d7059}
:root[data-theme="dark"] .hot button{background:rgba(255,255,255,.05);
 color:#cbbfa5}
:root[data-theme="dark"] .tabs button{color:#cbbfa5;box-shadow:none}
:root[data-theme="dark"] .card{box-shadow:0 3px 14px rgba(0,0,0,.3)}
:root[data-theme="dark"] .btns button{background:#2a2318;
 border-color:#453a26;color:#e5d9c2}
:root[data-theme="dark"] .fname{color:#cbbfa5}
#theme{position:absolute;top:18px;right:18px;width:42px;height:42px;
 border-radius:50%;border:1px solid var(--line);background:var(--panel);
 color:var(--text);font-size:18px;cursor:pointer;line-height:1}
#theme:hover{border-color:var(--amber)}
:root[data-theme="dark"] .tabs button.on{color:#2a1a00}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]) .tabs button.on{color:#2a1a00}}
</style>
</head>
<body>
<div class="hero">
 <button id="theme" title="切换白天/夜间">◐</button>
 <div class="logo">iR</div>
 <h1>ios<span class="amber">-</span>rules</h1>
 <p class="tagline">规则资源来自于网络 · 搜服务名，复制订阅直链</p>
 <div class="stats">
  <div class="stat"><b id="st-services">…</b><span>服务总数</span></div>
  <div class="stat"><b>6</b><span>客户端</span></div>
  <div class="stat"><b>每日</b><span>自动更新</span></div>
 </div>
 <div class="searchwrap">
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none"
   stroke="#3d3225" stroke-width="2.4" stroke-linecap="round">
   <circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/></svg>
  <input id="q" type="search" placeholder="搜索服务，如 Netflix、OpenAI、Telegram…"
   autocomplete="off" autofocus>
 </div>
 <div class="hot">热门：
  <button data-k="Netflix">Netflix</button>
  <button data-k="YouTube">YouTube</button>
  <button data-k="Telegram">Telegram</button>
  <button data-k="OpenAI">OpenAI</button>
  <button data-k="Spotify">Spotify</button>
  <button data-k="Disney">Disney+</button>
  <button data-k="Apple">Apple</button>
  <button data-k="Google">Google</button>
 </div>
</div>
<div class="wrap">
 <div class="tabs" id="tabs"></div>
 <div id="meta">加载中…</div>
 <main id="list"></main>
 <button id="more" hidden>显示更多</button>
</div>
<footer>规则资源来自于网络，每日自动合并更新。仓库：<a href="https://github.com/mingforge/ios-rules">github.com/mingforge/ios-rules</a></footer>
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
 const rows=all.filter(s=>s.platform===platform &&
  (!q||s.name.toLowerCase().includes(q)));
 if(q)rows.sort((a,b)=>{
  const an=a.name.toLowerCase(),bn=b.name.toLowerCase();
  const as=an.startsWith(q)?0:1,bs=bn.startsWith(q)?0:1;
  return as-bs||an.length-bn.length||an.localeCompare(bn)});
 return rows;
}
function avatar(s){
 let h=0;for(const c of s.name)h=(h*31+c.charCodeAt(0))%360;
 const letter=(s.name.match(/[A-Za-z0-9]/)||["?"])[0].toUpperCase();
 const bg="linear-gradient(140deg,hsl("+h+",62%,58%),hsl("+
  ((h+36)%360)+",62%,44%))";
 const slug=s.name.toLowerCase().replace(/[^a-z0-9]+/g,"-")
  .replace(/^-|-$/g,"");
 const urls=["https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg/"+
  slug+".svg",
  "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/"+
  slug+".png"];
 if(s.domain){
  urls.push("https://icons.duckduckgo.com/ip3/"+s.domain+".ico");
  urls.push("https://www.google.com/s2/favicons?domain="+s.domain+"&sz=64")}
 return '<span class="avatar" style="background:'+bg+'">'+
  '<img class="svc-icon" loading="lazy" alt="" data-urls="'+
  esc(urls.join(" "))+'" src="'+esc(urls[0])+'">'+
  '<span class="avatar-letter">'+letter+"</span></span>"}
function btns(f){
 return '<div class="btns">'+
  '<button data-url="'+esc(RAW+f.path)+'">复制 raw 直链</button>'+
  '<button data-url="'+esc(CDN+f.path)+'">复制 jsDelivr 直链</button>'+
  "</div>"}
function render(){
 const rows=filtered();
 $("meta").textContent=platform+" 共 "+rows.length+" 个服务"+
  (query?" · 搜索「"+query+"」":"");
 const html=rows.slice(0,shown).map(s=>{
  const total=s.files.reduce((a,f)=>a+f.rules,0);
  const first=s.files[0];
  const rest=s.files.slice(1).map(f=>
   '<div class="file"><div class="fname">'+esc(f.path)+" · "+f.rules+
   " 条</div>"+btns(f)+"</div>").join("");
  return '<div class="card"><div class="top">'+avatar(s)+'<span class="name">'+
   esc(s.name)+"</span>"+
   (s.extra?'<span class="badge extra">Extra</span>':
    '<span class="badge">常用</span>')+
   '</div><div class="info">'+total+" 条规则"+
   (s.files.length>1?" · "+s.files.length+" 个文件":"")+"</div>"+
   btns(first)+
   (rest?'<button class="toggle">展开其余 '+(s.files.length-1)+
    ' 个文件 ▾</button><div class="morefiles">'+rest+"</div>":"")+
   "</div>"}).join("");
 $("list").innerHTML=html||
  '<div class="empty">没找到「'+esc(query)+'」，换个名字试试。</div>';
 $("more").hidden=rows.length<=shown;
 document.querySelectorAll(".toggle").forEach(t=>{
  t.addEventListener("click",()=>{
   const card=t.closest(".card");
   card.classList.toggle("open");
   t.textContent=card.classList.contains("open")?"收起 ▴":
    t.textContent.replace("收起 ▴","展开其余文件 ▾")})});
 document.querySelectorAll(".btns button").forEach(b=>{
  b.addEventListener("click",async()=>{
   const label=b.textContent;
   try{await navigator.clipboard.writeText(b.dataset.url);
    b.textContent="已复制 ✓";b.classList.add("done")}
   catch(e){prompt("复制这个链接：",b.dataset.url)}
   setTimeout(()=>{b.textContent=label;b.classList.remove("done")},
    1500)})});
}
function buildTabs(platforms){
 $("tabs").innerHTML=platforms.map(p=>{
  const n=all.filter(s=>s.platform===p).length;
  return '<button data-p="'+esc(p)+'"'+(p===platform?' class="on"':"")+
   ">"+esc(p)+'<span class="n">'+n+"</span></button>"}).join("");
 document.querySelectorAll("#tabs button").forEach(b=>{
  b.addEventListener("click",()=>{
   platform=b.dataset.p;shown=PAGE;buildTabs(platforms);render()})});
}
const themeBtn=$("theme");
function applyTheme(mode){
 if(mode==="auto")document.documentElement.removeAttribute("data-theme");
 else document.documentElement.dataset.theme=mode;
 themeBtn.textContent=mode==="auto"?"◐":mode==="dark"?"☾":"☀";
 themeBtn.title="主题："+(mode==="auto"?"跟随系统":
  mode==="dark"?"夜间":"白天")+"（点击切换）";
 try{localStorage.setItem("ios-rules-theme",mode)}catch(e){}}
let themeMode="auto";
try{themeMode=localStorage.getItem("ios-rules-theme")||"auto"}catch(e){}
applyTheme(themeMode);
themeBtn.addEventListener("click",()=>{
 themeMode=themeMode==="auto"?"dark":themeMode==="dark"?"light":"auto";
 applyTheme(themeMode)});
$("q").addEventListener("input",e=>{query=e.target.value;shown=PAGE;render()});
$("more").addEventListener("click",()=>{shown+=PAGE;render()});
document.querySelectorAll(".hot button").forEach(b=>{
 b.addEventListener("click",()=>{
  $("q").value=b.dataset.k;query=b.dataset.k;shown=PAGE;render();
  window.scrollTo({top:document.querySelector(".tabs").offsetTop-20,
   behavior:"smooth"})})});
function iconNext(img){
 const urls=img.dataset.urls.split(" ");
 const i=urls.indexOf(img.src);
 if(i>=0&&i<urls.length-1)img.src=urls[i+1];
 else img.remove()}
document.addEventListener("error",e=>{
 const img=e.target;
 if(img.classList&&img.classList.contains("svc-icon"))iconNext(img)},true);
document.addEventListener("load",e=>{
 const img=e.target;
 if(!img.classList||!img.classList.contains("svc-icon"))return;
 if(img.naturalWidth<=16&&img.src.includes("duckduckgo")){
  iconNext(img);return}
 const letter=img.parentElement.querySelector(".avatar-letter");
 if(letter)letter.style.display="none";
 img.parentElement.style.background="#fff"},true);
fetch("index.json").then(r=>r.json()).then(d=>{
 all=d.services;
 const names=new Set(all.map(s=>s.name.toLowerCase()));
 $("st-services").textContent=names.size.toLocaleString();
 buildTabs(d.platforms);render();
}).catch(()=>{$("meta").textContent="索引加载失败，请刷新重试。"});
</script>
</body>
</html>"""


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
