#!/usr/bin/env python3
"""Generate the self-owned ios-rules repository.

This is the living project's generator. It builds four areas from
MULTIPLE upstreams, so no single source can strangle the repo:

  rule/     per-service ROUTING rules, 6 platforms. Frozen base is
            blackmatrix7/ios_rule_script (archived 2026-10-27, 8,844
            files, QX 669 services) -- committed once, never re-fetched
            by the daily job. Freshness comes from v2fly /
            domain-list-community (+ ddranic/ios-proxy-rules, which is
            v2fly-derived): new domains are ADDED to the matching
            service file, hand-tuned content is never deleted.
            Categories with no bm7 service go to the Extra layer
            (rule/Extra/<Platform>/<Bucket>/<name>/), keeping the
            flat main directories below GitHub's 1000-entry listing
            limit while retaining every long-tail service.
  rewrite/  QX REWRITE rules, split by app, from fmz200/wool_scripts
            and ddgksf2013/Rewrite. Script URLs are rewritten to this
            repo's own scripts/ raw addresses. Every snippet gets a
            [mitm] section with the hostnames it needs.
  filter/   AD-BLOCKING filter lists (QX format). Per-app lists come
            from fmz200 (filter.list, split by its `# > AppName`
            markers) and ddgksf2013/Filter (already one file per app).
            The generic master list filter/adblock.list merges the
            generic ad sources (anti-AD, ACL4SSR, AdRules) after
            converting them to QX format.
  scripts/  JS scripts referenced by the rewrite rules, mirrored from
            fmz200, ddgksf2013 and the third-party repos the rewrite
            rules point at, laid out flat by app (source recorded
            in each file's header comment). Files containing
            hardcoded secrets are EXCLUDED, never mirrored.

Upstream acquisition (no per-file GitHub API calls -- that would hit
rate limits and be slow): the daily workflow shallow-clones the big
repos (`git clone --depth 1`) into an upstream directory and the
generator reads the local clones. Single-file upstreams (anti-AD,
ACL4SSR, AdRules) are fetched over plain HTTPS. A failed fetch or
clone is a WARNING, never fatal: the previous output is kept.

Failure policy (non-negotiable): an upstream failure must never wipe
output. If a source cannot be read, it is skipped with a warning and
the last good output stays in place.

Determinism: all emitted rule lines are sorted; no wall-clock
timestamps are written into rule files, so running twice against the
same upstream snapshot produces byte-identical output (idempotent).

Usage:
  python3 tools/generate.py [--root DIR] [--upstream-dir DIR]
      [--skip-base] [--skip-upstream] [--skip-freshness]
  --root          repo root (default: .)
  --upstream-dir  directory holding shallow clones of the upstreams
                  (default: upstream). Missing clones are fetched with
                  `git clone --depth 1` (1 retry); if that fails the
                  source is skipped with a warning.
  --skip-base     do not (re)fetch the blackmatrix7 frozen base
                  (the base is committed; the daily job always passes
                  this -- the base never changes)
  --skip-upstream do not fetch live upstreams (offline test mode)
  --skip-freshness
                  do not run the v2fly/ddranic per-service freshness
                  merge (used when those clones are unavailable)
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

# ---------------------------------------------------------------------------
# Identity / upstream locations
# ---------------------------------------------------------------------------

OUR_RAW_BASE = (
    "https://raw.githubusercontent.com/mingforge/ios-rules/main"
)

ANTI_AD_QUANX = (
    "https://raw.githubusercontent.com/privacy-protection-tools/anti-AD/"
    "master/anti-ad-quanx.txt"
)
ACL4SSR_BASE = (
    "https://raw.githubusercontent.com/ACL4SSR/ACL4SSR/master/Clash/"
)
ACL4SSR_FILES = ["BanAD.list", "BanEasyList.list", "BanProgramAD.list"]
ADRULES_URL = (
    "https://raw.githubusercontent.com/Cats-Team/AdRules/main/"
    "mod/rules/adblock-rules.txt"
)
# blackmatrix7 frozen base (archived 2026-10-27; the tarball never changes).
BM7_TARBALL = (
    "https://github.com/blackmatrix7/ios_rule_script/archive/"
    "0b6897dc17e0c513d25449c935a9694818e32f0c.tar.gz"
)
BM7_TARBALL_PREFIX = (
    "ios_rule_script-0b6897dc17e0c513d25449c935a9694818e32f0c/rule/"
)
BM7_BASE_MARKER = Path("rule/QuantumultX/Apple/Apple.list")

# Shallow-clone sources (repo URL, local dir name under --upstream-dir).
CLONE_SOURCES = {
    "fmz200": "https://github.com/fmz200/wool_scripts.git",
    "ddgksf2013-Filter": "https://github.com/ddgksf2013/Filter.git",
    "ddgksf2013-Rewrite": "https://github.com/ddgksf2013/Rewrite.git",
    "ddgksf2013-Scripts": "https://github.com/ddgksf2013/Scripts.git",
    # ddgksf2013's own site (ddgksf2013.top) holds his QX config and
    # some filter lists; the Profile repo on GitHub is mostly a
    # pointer to it. Both are fetched (site failure never blocks).
    "ddgksf2013-Profile": "https://github.com/ddgksf2013/Profile.git",
    "v2fly": "https://github.com/v2fly/domain-list-community.git",
    # ddranic is v2fly-derived and heavy (geoip ~188M); sparse checkout
    # of geosite/surge + geosite/clash only (see ensure_upstream).
    "ddranic": "https://github.com/ddranic/ios-proxy-rules.git",
    # ZenmoFeiShi/Qx: ad-blocking/purification snippets only
    # (auto-discovered; check-in and unlock items never imported).
    "zenmo": "https://github.com/ZenmoFeiShi/Qx.git",
    # nekosayax (Codeberg, modules branch): Tieba/Douyu purification
    # only (allowlist in NEKO_APPS); unlock/check-in never imported.
    "nekosayax": "https://codeberg.org/nekosayax/neko.hub.git",
    # nekosayax TiebaLite (GitHub): native QX/Surge/Loon/Egern
    # Tieba purification, supersedes the neko.hub Tieba module.
    "nekosayax-tiebalite": "https://github.com/nekosayax/TiebaLite.git",
    # Refinement sources: per-service lists overlaid onto the main
    # services in merge_freshness (see REFINEMENT_SOURCES).
    "acl4ssr": "https://github.com/ACL4SSR/ACL4SSR.git",
    "lmfirefly": "https://github.com/LM-Firefly/Rules.git",
    "semporia": "https://github.com/Semporia/Quantumult-X.git",
    "quixotic": "https://github.com/QuixoticHeart/rule-set.git",
    # AI refinement sources (per-service lists; see
    # REFINEMENT_SOURCES). VPSDance's aggregate all.list feeds
    # Copilot (the same mapping MagicRule uses, which is where
    # its 420-line Copilot comes from); jinxinkai ships Clash
    # YAML payloads at the repo root.
    "vpsdance": "https://github.com/VPSDance/ai-proxy-rules.git",
    "jinxinkai": "https://github.com/jinxinkai/clash-ai-rules.git",
    # Long-tail services (see LONGTAIL_SERVICES): AppleCDN /
    # AppleDirect lists.
    "jard1n": "https://github.com/Jard1n/VPN_Tool.git",
    # xingjiu29 (杏九) is NOT here: he ships one repo per app, so
    # ensure_xingjiu() enumerates his repos via the GitHub API and
    # shallow-clones each into upstream/xingjiu29/<repo>/.
}

# Refinement overlay: (clone dir, subdirs with per-service .list
# files, line format). A file feeds the main-layer service whose
# normalized name matches its stem (or REFINEMENT_ALIASES); files
# with no matching main service are ignored, so aggregate lists
# (BanAD, ChinaDomain, ProxyGFWlist, ...) never land anywhere.
# Aggregate/meta services are excluded even when a same-named file
# exists: Semporia's Advertising/Global/Proxy are 300k/36k/7.5k
# line catch-alls, not per-service refinement.
# (clone dir, subdirs, line format[, glob]) -- glob defaults to
# "*.list"; jinxinkai's payloads are root-level *.yaml and the
# fmz200 AI aggregate is a single named file.
REFINEMENT_SOURCES = [
    ("acl4ssr", ["Clash/Ruleset", "Clash"], "canonical"),
    ("lmfirefly", ["Global-Services", "Domestic-Services", "PROXY",
                   "AI-Oversea"], "canonical"),
    ("semporia", ["Filter"], "qx"),
    ("quixotic", ["custom"], "canonical"),
    ("vpsdance", ["rules/surge"], "canonical"),
    ("jinxinkai", ["."], "clash", "*.yaml"),
    ("fmz200", ["Loon/rule"], "canonical", "AI.list"),
]
# Stems that must never overlay anything: VPSDance's cn/global/
# media/model/coding aggregates and jinxinkai's Meta.yaml (571
# Facebook-family domains, not Meta AI) are catch-alls, not
# per-service refinement.
REFINEMENT_EXCLUDE_STEMS = {
    "cn", "cncoding", "cnmedia", "cnmodel", "globalcoding",
    "globalmodel", "media", "model", "coding", "meta",
}
REFINEMENT_EXCLUDE = {
    "Advertising", "AdvertisingLite", "Global", "GlobalMedia",
    "Proxy", "ProxyLite", "Direct", "China", "Lan", "Privacy",
    "ChinaASN",
}
REFINEMENT_ALIASES = {
    "58": "58TongCheng", "claudeai": "Claude",
    "disneyplus": "Disney", "jd": "JingDong", "mi": "XiaoMi",
    "moo": "MOOMusic", "kakao": "KakaoTalk",
    "kugoukuwo": "KugouKuwo", "netflixip": "Netflix",
    # AI sources: VPSDance all.list is the whole AI aggregate;
    # it feeds Copilot (MagicRule's mapping) while fmz200's
    # AI.list and LM-Firefly's AIServices-Oversea feed Ai.
    "all": "Copilot", "ai": "Ai",
    "aiservicesoversea": "Ai", "googleai": "Gemini",
    "googledeepmind": "Gemini", "githubcopilot": "Copilot",
}
# v2fly categories whose name does not normalize to the main
# service they refine. category-dev is the bulk of Developer
# (709 domains; MagicRule's 756 = bm7 base + category-dev +
# ACL4SSR Developer), category-cryptocurrency likewise for
# Cryptocurrency, google-gemini for Gemini.
V2FLY_ALIASES = {
    "category-dev": "Developer",
    "category-cryptocurrency": "Cryptocurrency",
    "category-games": "Game",
    "category-ai-!cn": "Ai",
    "google-gemini": "Gemini",
    "github-copilot": "Copilot",
}
# Kinds the overlay may add. IP-ASN / PROCESS-NAME are dropped:
# QX emission has no form for them here and a stray one would
# crash the merge; DOMAIN-REGEX likewise has no canonical kind.
REFINEMENT_KINDS = {
    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-WILDCARD",
    "IP-CIDR", "IP-CIDR6", "USER-AGENT", "URL-REGEX",
}

# Long-tail services with no bm7 main service and no plain v2fly
# category of their own name (2026-12-18 audit vs MagicRule's 44
# unique cards: 16 were already here under v2fly names -- agilebits
# = 1Password, lkcoffee = LuckinCoffee, ddmaicai = DingDong,
# now = NowTV, xai = Grok, CAS, IPTVMainland/Other, CloudGlobal,
# BesTV, Npmjs, showtimeanytime, singtaonewscorp, wholefoodsmarket,
# yundaex, bytedance-ai-!cn; the 28 below were genuinely missing).
# Most are v2fly category-* aggregates, which is_v2fly_meta keeps
# out of the Extra layer; they become main-layer services here,
# rebuilt wholesale every run like Ai. Source specs:
# ("v2fly", category) | ("file", clone, relpath, format) |
# ("static", [domains]) for the two tiny curated lists with no
# maintained upstream file (Brave's official domains, BuBeiDanCi).
LONGTAIL_SERVICES = {
    "ACG": [("v2fly", "category-acg")],
    # F-Droid is an Android app store too; v2fly keeps it out of
    # category-android-app-download, so union it in explicitly.
    "AndroidDownload": [("v2fly", "category-android-app-download"),
                        ("v2fly", "f-droid")],
    "Antivirus": [("v2fly", "category-antivirus")],
    "AppleAPNs": [("file", "quixotic", "custom/apns.list",
                   "canonical")],
    # Jard1n splits Apple CDN into the global list and the
    # non-China-CDN list; either alone is thinner than the
    # combined CDN surface, so union both.
    "AppleCDN": [("file", "jard1n", "Surge/Rule/Apple/AppleCDN.list",
                  "canonical"),
                 ("file", "jard1n",
                  "Surge/Rule/Apple/AppleNoChinaCDN.list",
                  "canonical")],
    "AppleDirect": [("file", "jard1n", "Surge/Rule/AppleDirect.list",
                     "canonical")],
    "Brave": [("static", ["basicattentiontoken.org", "brave.app",
                          "brave.com", "brave.io", "brave.software",
                          "bravesoftware.com"])],
    "BuBeiDanCi": [("static", ["bbdc.cn", "beingfine.cn",
                               "learnywhere.cn"])],
    "ChinaGame": [("v2fly", "category-games-cn")],
    "Communication": [("v2fly", "category-communication")],
    "Container": [("v2fly", "category-container")],
    "DDNS": [("v2fly", "category-ddns")],
    "DoH": [("v2fly", "category-doh")],
    "ECommerce": [("v2fly", "category-ecommerce")],
    "GlobalAI": [("file", "vpsdance", "rules/surge/all.list",
                  "canonical"),
                 ("v2fly", "category-ai-!cn"),
                 ("file", "lmfirefly",
                  "AI-Oversea/AIServices-Oversea.list", "canonical"),
                 ("file", "fmz200", "Loon/rule/AI.list",
                  "canonical")],
    "GlobalCDN": [("v2fly", "category-cdn-!cn")],
    "GlobalGame": [("v2fly", "category-games-!cn")],
    "GlobalNetDisk": [("v2fly", "category-netdisk-!cn")],
    "IPFS": [("v2fly", "category-ipfs")],
    # ACL4SSR's Microsoft list misses Xbox/Windows/Visual Studio
    # domains that Jard1n's Microsoft list carries; union both.
    "MicrosoftProxy": [("file", "acl4ssr", "Clash/Microsoft.list",
                        "canonical"),
                       ("file", "jard1n", "Surge/Rule/Microsoft.list",
                        "canonical")],
    "Novel": [("v2fly", "category-novel")],
    "PasswordManager": [("v2fly", "category-password-management")],
    "RemoteControl": [("v2fly", "category-remote-control")],
    "SocialMediaGlobal": [("v2fly", "category-social-media-!cn")],
    "URLShortener": [("v2fly", "category-urlshortner")],
    "VoIP": [("v2fly", "category-voip")],
    "WebArchive": [("v2fly", "category-web-archive")],
    "WikiCN": [("v2fly", "category-wiki-cn")],
}

# ZenmoFeiShi/Qx: ad-blocking / purification snippets only, auto-
# discovered from the upstream clone so new snippets are picked up
# by the daily job without a code change (自动追新). Check-in
# (task_local) and unlock/VIP items are excluded by the heuristics
# in zenmo_snippets(); KuAn is excluded too (it fakes level/fans
# counts). Output files get a -ZenmoFeiShi suffix so same-app
# entries from fmz200/ddgksf2013 are never overwritten; the site
# dedupes same-app cards and shows only the newest variant
# (see build_site.merge_flat + tools/freshness.json).
ZENMO_EXCLUDE_STEMS = {"kuan"}
_ZENMO_UNLOCK_RE = re.compile(
    r"vip|unlock|解锁|无限|签到|check_?in|task_local", re.I)
# Rule-body assignments that fake membership/level/fans, e.g.
# jsonjq '.data.level = 20', '.info.VipLevel = 8'. Comment lines
# are ignored so a desc like 会员领券横条 never trips this.
_ZENMO_FAKE_RE = re.compile(
    r"(?i)(vip|svip|premium|level|fans)[\w.]*\s*=\s*\d")


def zenmo_snippets(zen_dir: Path) -> list:
    """Auto-discover ZenmoFeiShi ad/purification snippets.

    Every root *.snippet is a candidate; unlock/VIP, check-in and
    level/fans-faking items are excluded. Sorted for determinism."""
    out = []
    if not zen_dir.is_dir():
        return out
    for p in sorted(zen_dir.glob("*.snippet")):
        if p.stem.lower() in ZENMO_EXCLUDE_STEMS:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        head = "\n".join(text.splitlines()[:12])
        name_m = re.search(r"^#!?\s*(?:name|Name)\s*[=:：]\s*(.+)$",
                           head, re.M)
        label = p.stem + " " + (name_m.group(1) if name_m else "")
        if _ZENMO_UNLOCK_RE.search(label):
            continue
        body = "\n".join(
            ln for ln in text.splitlines()
            if not ln.lstrip().startswith(("#", "//")))
        if _ZENMO_FAKE_RE.search(body):
            continue
        out.append(p.name)
    return out


# xingjiu29 (杏九): fourth ad-blocking/purification upstream.
# One repo per app (20 repos at integration time, all actively
# maintained); most ship a Loon .plugin only, a few also Surge
# .sgmodule / QX .snippet. Auto-discovery: enumerate his repos
# daily, shallow-clone each, import purification modules in
# their upstream-native form only -- a Loon-only app stays
# Loon-only on the site, never self-converted to QX (定版:
# non-QX / cross-client only upstream originals). Check-in and
# unlock/VIP items are excluded with the same heuristics as
# ZenmoFeiShi. Output files get a -xingjiu29 suffix so same-app
# entries from the other upstreams are never overwritten; the
# site merges same-app cards (build_site.merge_flat) and shows
# the xingjiu29 native file as an extra variant button.
XINGJIU_USER = "xingjiu29"
# #!name app part -> card app name when they differ from the
# existing same-app card.
XINGJIU_APP_NAMES = {"星巴克中国": "星巴克"}
_XINGJIU_KINDS = {".snippet": "QuantumultX", ".plugin": "Loon",
                  ".sgmodule": "Surge"}


def _xingjiu_app_name(text: str, repo: str) -> str:
    """App display name from a module #!name (去广告 suffix
    stripped), falling back to the repo name."""
    head = "\n".join(text.splitlines()[:15])
    m = re.search(r"^#!\s*name\s*=\s*(.+)$", head, re.M | re.I)
    name = m.group(1).strip() if m else repo
    name = re.sub(r"(去广告|净化)$", "", name).strip() or repo
    return XINGJIU_APP_NAMES.get(name, name)


def xingjiu_modules(xj_dir: Path) -> list:
    """Auto-discover xingjiu29 purification modules.

    xj_dir holds one shallow clone per repo. Every root
    *.snippet / *.plugin / *.sgmodule (plus an extensionless
    Loon plugin, e.g. KFC) is a candidate; unlock/VIP,
    check-in and level/fans-faking items are excluded.
    Returns [{repo, app, platform, path}] sorted for
    determinism."""
    out = []
    if not xj_dir.is_dir():
        return out
    for repo_dir in sorted(xj_dir.iterdir()):
        if not repo_dir.is_dir() or repo_dir.name.startswith("."):
            continue
        for p in sorted(repo_dir.iterdir()):
            if not p.is_file():
                continue
            platform = _XINGJIU_KINDS.get(p.suffix.lower())
            if platform is None and p.suffix == "":
                platform = "Loon"  # extensionless plugin (KFC)
            if platform is None:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            if "#!" not in text[:2000]:
                continue
            app = _xingjiu_app_name(text, repo_dir.name)
            if _ZENMO_UNLOCK_RE.search(repo_dir.name + " " + app):
                continue
            body = "\n".join(
                ln for ln in text.splitlines()
                if not ln.lstrip().startswith(("#", "//")))
            if _ZENMO_FAKE_RE.search(body):
                continue
            out.append({"repo": repo_dir.name, "app": app,
                        "platform": platform, "path": p})
    return out


def ensure_xingjiu(upstream_dir: Path) -> Path:
    """Shallow-clone every xingjiu29 repo into
    upstream/xingjiu29/<repo>/ (auto-discovery: a new app repo
    is picked up by the daily job with no code change). Repo
    enumeration uses the unauthenticated GitHub API; on failure
    whatever clones already exist are kept. A single repo clone
    failure is a warning, never fatal."""
    dest_root = upstream_dir / "xingjiu29"
    dest_root.mkdir(parents=True, exist_ok=True)
    text = fetch_text(
        f"https://api.github.com/users/{XINGJIU_USER}"
        "/repos?per_page=100")
    repos = []
    if text:
        try:
            repos = [r["name"] for r in json.loads(text)
                     if isinstance(r, dict) and r.get("name")
                     and not r.get("fork")]
        except ValueError:
            repos = []
    if not repos:
        print("WARNING: xingjiu29 repo enumeration failed; "
              "keeping existing clones", file=sys.stderr)
        return dest_root
    for name in sorted(repos):
        dest = dest_root / name
        if dest.is_dir() and any(dest.iterdir()):
            continue
        url = f"https://github.com/{XINGJIU_USER}/{name}.git"
        if not _run_git(["clone", "--depth", "1", url, str(dest)]):
            print(f"WARNING: clone of xingjiu29/{name} failed",
                  file=sys.stderr)
            if dest.exists():
                import shutil
                shutil.rmtree(dest, ignore_errors=True)
    return dest_root


# nekosayax (Codeberg neko.hub, modules branch): fifth purification
# source, allowlist only -- Tieba/Douyu AdBlock modules. His
# Spotify.Unlock / *.Checkin modules are never imported. Surge /
# Loon / Egern ship upstream-native; QX is our adaptation (jq
# expressions carried over verbatim as jsonjq-response-body,
# arguments pinned to their default-off values, scripts mirrored
# under our names). ming approved 2026-12-19.
NEKO_APPS = {
    "Tieba": {"app": "百度贴吧", "script": ("tieba/proto.js",
              "ordiluna-tieba-proto.js")},
    "Douyu": {"app": "斗鱼直播", "script": ("douyu/config.js",
              "ordiluna-douyu-config.js")},
}
NEKO_NATIVE = (("Surge", ".sgmodule"), ("Loon", ".lpx"),
               ("Egern", ".yaml"))


def _neko_qx_from_surge(text: str, script_url: str) -> tuple:
    """Adapt a nekosayax Surge module to a QX snippet body.
    Returns (lines, mitm_hosts)."""
    lines, hosts, section = [], set(), ""
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].lower()
            continue
        if not line or line.startswith(("#", ";")):
            continue
        if section == "rule":
            parts = [p.strip() for p in line.split(",")]
            kind = parts[0].upper()
            if kind == "DOMAIN" and len(parts) >= 2:
                lines.append(f"host, {parts[1]}, reject")
            elif kind == "DOMAIN-SUFFIX" and len(parts) >= 2:
                lines.append(f"host-suffix, {parts[1]}, reject")
            elif kind in ("IP-CIDR", "IP-CIDR6") and len(parts) >= 2:
                lines.append(f"ip-cidr, {parts[1]}, reject")
            elif kind == "URL-REGEX" and len(parts) >= 2:
                lines.append(f"{parts[1]} url reject")
            # AND/DEST-PORT/PROTOCOL (STUN P2P block) has no QX
            # snippet form; skipped, domain rejects still apply.
        elif section == "map local":
            m = re.match(r"(\S+)\s+data-type=text\s+"
                         r'data="(.*)"\s+status-code=(\d+)', line)
            if m:
                mock = (f"{OUR_RAW_BASE}/scripts/"
                        "ordiluna-douyu-mock.js")
                lines.append(f"{m.group(1)} url "
                             f"script-echo-response {mock}")
        elif section == "body rewrite":
            m = re.match(r"http-response-jq\s+(\S+)\s+'(.*)'$",
                         line)
            if m:
                expr = re.sub(r"\{\{\{[^}]+\}\}\}", "0",
                              m.group(2))
                lines.append(f"{m.group(1)} url "
                             f"jsonjq-response-body '{expr}'")
        elif section == "script":
            m = re.search(r"pattern=([^,]+),", line)
            if m:
                lines.append(f"{m.group(1)} url "
                             f"script-response-body {script_url}")
        elif section == "mitm":
            m = re.match(r"hostname\s*=\s*(?:%APPEND%\s*)?(.+)",
                         line)
            if m:
                hosts |= {h.strip() for h in m.group(1).split(",")
                          if h.strip()}
    return lines, hosts


# TiebaLite (nekosayax, GitHub): native QX/Surge/Loon/Egern Tieba
# purification with in-app settings (18 switches, default all on),
# superseding the neko.hub Tieba module and our QX adaptation of it
# (ming approved 2026-12-21). Scripts mirrored under our names;
# the QX proto mirror keeps its existing name for link stability.
TIEBALITE_SCRIPTS = {
    "qx": {"proto": "ordiluna-tieba-proto.js",
           "settings": "ordiluna-tieba-settings.js"},
    "surge": {"proto": "ordiluna-tieba-surge-proto.js",
              "settings": "ordiluna-tieba-surge-settings.js"},
    "loon": {"proto": "ordiluna-tieba-loon-proto.js",
             "settings": "ordiluna-tieba-loon-settings.js"},
    "egern": {"proto": "ordiluna-tieba-egern-proto.js",
              "settings": "ordiluna-tieba-egern-settings.js"},
}


def build_tiebalite(root: Path, upstream_dir: Path,
                    supplement: dict | None = None) -> int:
    """Import nekosayax TiebaLite native modules as the 百度贴吧
    -nekosayax variants (QX snippet + Surge/Loon/Egern originals),
    scripts mirrored under our names. Returns files written."""
    src = upstream_dir / "nekosayax-tiebalite"
    qx_src = src / "Tieba.Lite.qxrewrite"
    if not qx_src.is_file():
        return 0
    rw_dir = root / "rewrite"
    written = 0
    for client, kinds in TIEBALITE_SCRIPTS.items():
        for kind, our_name in kinds.items():
            p = src / "scripts" / client / f"{kind}.js"
            if not p.is_file():
                continue
            data = p.read_text(encoding="utf-8", errors="replace")
            header = ("// 百度贴吧 purification script (Ordiluna)\n"
                      "// Source: nekosayax/TiebaLite "
                      f"scripts/{client}/{kind}.js\n"
                      "// https://github.com/nekosayax/TiebaLite\n")
            _write_if_changed(root / "scripts" / our_name,
                              header + data)
            written += 1

    def _mirror_urls(body: str) -> str:
        return re.sub(
            r"https://raw\.githubusercontent\.com/nekosayax/"
            r"TiebaLite/main/scripts/(qx|surge|loon|egern)/"
            r"(proto|settings)\.js",
            lambda m: (f"{OUR_RAW_BASE}/scripts/"
                       f"{TIEBALITE_SCRIPTS[m.group(1)][m.group(2)]}"),
            body)

    for client, ext, fname in (
            ("Surge", ".sgmodule", "Tieba.Lite.sgmodule"),
            ("Loon", ".lpx", "Tieba.Lite.lpx"),
            ("Egern", ".yaml", "Tieba.Lite.yaml")):
        p = src / fname
        if not p.is_file():
            continue
        body = _mirror_urls(p.read_text(encoding="utf-8",
                                        errors="replace"))
        header = (f"# 百度贴吧 ({client}, upstream-native "
                  "nekosayax/TiebaLite)\n")
        dest = rw_dir / client / f"百度贴吧-nekosayax{ext}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        _write_if_changed(dest, header + body)
        written += 1
    # QX native rewrite -> snippet (hostname line becomes [mitm]).
    body = _mirror_urls(qx_src.read_text(encoding="utf-8",
                                         errors="replace"))
    hosts = set()
    for ln in body.splitlines():
        m = re.match(r"hostname\s*=\s*(.+)$", ln.strip())
        if m:
            hosts |= {h.strip() for h in m.group(1).split(",")
                      if h.strip()}
    lines = [ln for ln in body.splitlines()
             if not re.match(r"hostname\s*=", ln.strip())]
    header = [
        "# 百度贴吧 (nekosayax/TiebaLite Tieba.Lite, "
        "upstream-native QX)",
        "# Source: https://github.com/nekosayax/TiebaLite",
        "# Author: nekosayax",
        "# Generated by tools/generate.py; do not edit by hand.",
    ]
    extra = [ln for ln in (supplement or {}).get("百度贴吧", [])
             if ln not in lines]
    if extra:
        lines += ["", "# fmz200 补充拦截 (wool_scripts)"] + extra
    # Append [mitm] directly: _ensure_mitm_section would also pull
    # the 180.76.76.200 reject target in as a MITM hostname.
    text_out = ("\n".join(header) + "\n" + "\n".join(lines).rstrip()
                + "\n\n[mitm]\nhostname = "
                + ", ".join(sorted(hosts)) + "\n")
    _write_if_changed(rw_dir / "百度贴吧-nekosayax.snippet", text_out)
    written += 1
    return written


def build_nekosayax(root: Path, upstream_dir: Path,
                    supplement: dict | None = None) -> int:
    """Import nekosayax Tieba/Douyu: native Surge/Loon/Egern
    originals as -nekosayax variants, QX adaptation snippet,
    mirrored scripts under our names. Tieba comes from TiebaLite
    when available. Returns files written."""
    rw_dir = root / "rewrite"
    written = build_tiebalite(root, upstream_dir, supplement)
    src = upstream_dir / "nekosayax"
    if not src.is_dir():
        return written
    for stem, spec in NEKO_APPS.items():
        if stem == "Tieba" and written:
            continue
        app = spec["app"]
        rel_script, our_script = spec["script"]
        script_src = src / "Surge" / "scripts" / rel_script
        if script_src.is_file():
            data = script_src.read_text(encoding="utf-8",
                                        errors="replace")
            header = (f"// {app} purification script (Ordiluna)\n"
                      "// Source: nekosayax/neko.hub "
                      f"Surge/scripts/{rel_script}\n"
                      "// https://codeberg.org/nekosayax/neko.hub\n")
            _write_if_changed(root / "scripts" / our_script,
                              header + data)
            written += 1
        script_url = f"{OUR_RAW_BASE}/scripts/{our_script}"
        # Native originals (script URL -> our mirror).
        for client, ext in NEKO_NATIVE:
            p = src / client / f"{stem}.AdBlock{ext}"
            if not p.is_file():
                continue
            body = p.read_text(encoding="utf-8", errors="replace")
            body = re.sub(
                r"https://codeberg\.org/nekosayax/neko\.hub/raw/"
                r'branch/modules/\w+/scripts/[^\s"\']+\.js',
                script_url, body)
            header = (f"# {app} ({client}, upstream-native "
                      "nekosayax/neko.hub)\n")
            dest = rw_dir / client / f"{app}-nekosayax{ext}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            _write_if_changed(dest, header + body)
            written += 1
        # QX adaptation from the Surge module.
        surge = src / "Surge" / f"{stem}.AdBlock.sgmodule"
        if surge.is_file():
            text = surge.read_text(encoding="utf-8",
                                   errors="replace")
            lines, hosts = _neko_qx_from_surge(text, script_url)
            if stem == "Douyu":
                mock = ('// 斗鱼广告接口空响应 (Ordiluna)\n'
                        '// Source: nekosayax/neko.hub Douyu '
                        'Map Local\n'
                        '$done({status: 200, headers: '
                        '{"Content-Type": "application/json"}, '
                        'body: "{\\"error\\":0,\\"data\\":[]}"});\n')
                _write_if_changed(
                    root / "scripts" / "ordiluna-douyu-mock.js",
                    mock)
            header = [
                f"# {app} (nekosayax/neko.hub {stem}.AdBlock, "
                "QX adaptation by Ordiluna)",
                "# Source: https://codeberg.org/nekosayax/neko.hub",
                "# Author: nekosayax",
                "# Generated by tools/generate.py; do not edit "
                "by hand.",
            ]
            extra = [ln for ln in (supplement or {}).get(app, [])
                     if ln not in lines]
            if extra:
                lines += ["", "# fmz200 补充拦截 (wool_scripts)"] + extra
                hosts |= extract_mitm_hostnames("\n".join(extra))
            text_out = "\n".join(header) + "\n" + "\n".join(lines)
            text_out = _ensure_mitm_section(text_out, hosts)
            _write_if_changed(rw_dir / f"{app}-nekosayax.snippet",
                              text_out)
            written += 1
    return written


# Platforms, in the order they are emitted.
PLATFORMS = ["Surge", "QuantumultX", "Loon", "Clash", "Shadowrocket", "AdGuard"]

# v2fly categories with no bm7 service live in the Extra layer
# (rule/Extra/<Platform>/<Bucket>/<name>/), NOT in the flat main
# directories: the main directories stay at bm7 scale (<1000 entries,
# so GitHub's web UI lists them fully with no truncation warning),
# while every long-tail service is still kept and subscribable.
# AdGuard is ad-blocking, not routing, so it gets no Extra layer.
EXTRA_PLATFORMS = [p for p in PLATFORMS if p != "AdGuard"]
AUTO_ADDED_MARKER = "v2fly/domain-list-community (auto-added)"
# Extra-layer files are signed mingforge with no upstream name, so
# their generated NOTE line is the marker the cleanup recognizes.
EXTRA_ADDED_MARKER = "kept in the Extra layer (rule/Extra/)"

# Canonical kinds we understand.
KINDS = {
    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-WILDCARD",
    "IP-CIDR", "IP-CIDR6", "URL-REGEX", "USER-AGENT",
    "IP-ASN", "PROCESS-NAME",
}

# Derived platforms: generated from the canonical Surge service
# files (which already carry the AUTO-MERGED freshness domains), so
# they can never drift from the main platforms. Formats verified
# against vendor docs 2026-12-16:
# - Mihomo/Stash: classical rule-provider YAML (payload: TYPE,value)
# - Surfboard: Surge-syntax RULE-SET file, lines without policy
# - SingBox: sing-box source rule-set JSON (version 2)
# - Egern: YAML *_set collections + no_resolve
# - Anywhere: .arrs (type IDs 0=IPv4 CIDR 1=IPv6 CIDR 2=domain
#   suffix 3=keyword 4=process; exact DOMAIN becomes suffix, the
#   only domain form Anywhere has)
DERIVED_PLATFORMS = ["Mihomo", "Stash", "Surfboard", "SingBox",
                     "Egern", "Anywhere"]
DERIVED_EXT = {"Mihomo": ".yaml", "Stash": ".yaml",
               "Surfboard": ".list", "SingBox": ".json",
               "Egern": ".yaml", "Anywhere": ".arrs"}
# Rule kinds each derived platform can express. A service whose
# rules are all inexpressible on a platform (ChinaASN IP-ASN,
# MOOMusic USER-AGENT) gets NO file there instead of an empty
# one. Anywhere merges DOMAIN into suffix, so its rendered count
# can be lower than the keep count; emptiness is unaffected.
DERIVED_KEEP = {
    "Mihomo": ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
               "DOMAIN-WILDCARD", "IP-CIDR", "IP-CIDR6", "IP-ASN",
               "PROCESS-NAME"),
    "Stash": ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
              "DOMAIN-WILDCARD", "IP-CIDR", "IP-CIDR6", "IP-ASN",
              "PROCESS-NAME"),
    "Surfboard": ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
                  "DOMAIN-WILDCARD", "IP-CIDR", "IP-CIDR6",
                  "USER-AGENT", "PROCESS-NAME"),
    "SingBox": ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
                "DOMAIN-WILDCARD", "IP-CIDR", "IP-CIDR6"),
    "Egern": ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
              "IP-CIDR", "IP-CIDR6"),
    "Anywhere": ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
                 "IP-CIDR", "IP-CIDR6", "PROCESS-NAME"),
}

# v2fly categories that are NOT services (geo/meta lists) -- never
# turned into per-app service files.
V2FLY_META_PREFIXES = (
    "category-", "geolocation-", "geoip-", "geo-", "tld-",
    "adblock", "private", "custom", "test", "example",
)
V2FLY_META_EXACT = {"cn", "private", "adblock", "ads", "all"}

# Auto-merged section markers inside service files. Everything the
# generator adds lives between these markers; hand-tuned content
# above them is never touched.
AUTO_BEGIN = "# ===== AUTO-MERGED (generated by tools/generate.py) ====="
AUTO_END = "# ===== END AUTO-MERGED ====="

# ---------------------------------------------------------------------------
# Canonical rule model
# ---------------------------------------------------------------------------


class Rule:
    """One canonical rule: (kind, value, action)."""

    __slots__ = ("kind", "value", "action")

    def __init__(self, kind: str, value: str, action: str = "") -> None:
        self.kind = kind
        self.value = value
        self.action = action

    def key(self) -> tuple:
        return (self.kind, self.value)

    def __hash__(self) -> int:  # noqa: D105
        return hash(self.key())

    def __eq__(self, other: object) -> bool:  # noqa: D105
        return isinstance(other, Rule) and self.key() == other.key()

    def __lt__(self, other: "Rule") -> bool:  # noqa: D105
        return self.key() < other.key()


def parse_canonical_line(line: str) -> Rule | None:
    """Parse one Surge-style canonical line. Returns None for comments,
    blank lines, and lines we do not understand."""
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("//"):
        return None
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        return None
    kind = parts[0].upper()
    if kind not in KINDS:
        return None
    value = parts[1]
    if not value:
        return None
    action = parts[2] if len(parts) > 2 else ""
    return Rule(kind, value, action)


def parse_qx_line(line: str) -> Rule | None:
    """Parse one Quantumult X rule line into canonical form."""
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("//"):
        return None
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        return None
    qx_kind = parts[0].upper()
    mapping = {
        "HOST": "DOMAIN",
        "HOST-SUFFIX": "DOMAIN-SUFFIX",
        "HOST-KEYWORD": "DOMAIN-KEYWORD",
        "HOST-WILDCARD": "DOMAIN-WILDCARD",
        "IP-CIDR": "IP-CIDR",
        "IP6-CIDR": "IP-CIDR6",
        "URL-REGEX": "URL-REGEX",
        "USER-AGENT": "USER-AGENT",
    }
    kind = mapping.get(qx_kind)
    if kind is None:
        return None
    value = parts[1]
    if not value:
        return None
    action = parts[2] if len(parts) > 2 else ""
    return Rule(kind, value, action)


def parse_clash_line(line: str) -> Rule | None:
    """Parse one Clash rule-provider line (TYPE,value, no action).
    Also handles YAML payload lines of the form `  - TYPE,value`."""
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("//"):
        return None
    if line.startswith("- "):
        line = line[2:].strip()
    # Plain domain/ipcidr-behavior lines (_Domain/_IP variants,
    # quoted in the .yaml forms): example.com is exact,
    # .example.com / +.example.com are suffixes, and a bare
    # CIDR is an IP rule. Without this the base lines of those
    # variants parse as nothing, so the freshness merge treated
    # every rule as new and appended typed DOMAIN/IP-CIDR lines
    # into files Mihomo reads as plain domain/ipcidr payloads.
    if "," not in line:
        plain = line.strip("'\"")
        if "/" in plain:
            addr = plain.split("/", 1)[0]
            if ":" in addr:
                return Rule("IP-CIDR6", plain, "")
            if addr and addr.replace(".", "").isdigit():
                return Rule("IP-CIDR", plain, "")
            return None
        if "." in plain and " " not in plain:
            if plain.startswith("+."):
                return Rule("DOMAIN-SUFFIX", plain[2:], "")
            if plain.startswith("."):
                return Rule("DOMAIN-SUFFIX", plain[1:], "")
            return Rule("DOMAIN", plain, "")
        return None
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        return None
    kind = parts[0].upper()
    if kind not in KINDS:
        return None
    value = parts[1]
    if not value:
        return None
    return Rule(kind, value, "")


_ABP_DOMAIN_RE = re.compile(r"^\|\|([A-Za-z0-9][A-Za-z0-9.\-]*[A-Za-z0-9])\^?$")


def parse_abp_line(line: str) -> Rule | None:
    """Parse one AdBlock Plus filter line. Only domain-only rules
    (||domain or ||domain^, no path, no $ options) are convertible to
    a host-suffix rule; everything else is skipped."""
    line = line.strip()
    if not line or line.startswith("!") or line.startswith("#"):
        return None
    if line.startswith("@@"):
        return None  # exception rule, not a block
    m = _ABP_DOMAIN_RE.match(line)
    if not m:
        return None
    domain = m.group(1).lower()
    if "." not in domain:
        return None
    return Rule("DOMAIN-SUFFIX", domain, "REJECT")


# ---------------------------------------------------------------------------
# Platform emission
# ---------------------------------------------------------------------------

_QX_KIND = {
    "DOMAIN": "HOST",
    "DOMAIN-SUFFIX": "HOST-SUFFIX",
    "DOMAIN-KEYWORD": "HOST-KEYWORD",
    "DOMAIN-WILDCARD": "HOST-WILDCARD",
    "IP-CIDR": "IP-CIDR",
    "IP-CIDR6": "IP6-CIDR",
    "URL-REGEX": "URL-REGEX",
    "USER-AGENT": "USER-AGENT",
}


def emit(rule: Rule, platform: str, default_action: str) -> str | None:
    """Render one canonical rule in a platform's format. Returns None
    when the platform cannot express this rule kind.

    NOTE on actions: bm7's own files carry the policy only in
    Quantumult X (action = service name, e.g. Apple). Surge, Clash,
    Loon and Shadowrocket service files carry NO action in the rule
    lines (the policy lives in the user's config that subscribes the
    list), and AdGuard is domain-only. This function follows bm7's
    actual files, not a guessed format."""
    action = rule.action or default_action
    if action == "no-resolve" and not rule.kind.startswith("IP-"):
        action = ""  # no-resolve is only valid on IP rules
    if platform == "Surge":
        if action:
            return f"{rule.kind},{rule.value},{action}"
        return f"{rule.kind},{rule.value}"
    if platform == "QuantumultX":
        qx_kind = _QX_KIND[rule.kind]
        if action:
            return f"{qx_kind},{rule.value},{action}"
        return f"{qx_kind},{rule.value}"
    if platform in ("Loon", "Shadowrocket"):
        if action:
            return f"{rule.kind},{rule.value},{action}"
        return f"{rule.kind},{rule.value}"
    if platform == "Clash":
        # Clash rule-providers carry no action; URL-REGEX and
        # USER-AGENT have no Clash equivalent here.
        if rule.kind in ("URL-REGEX", "USER-AGENT"):
            return None
        return f"{rule.kind},{rule.value}"
    if platform == "AdGuard":
        # Domain-only adblock syntax.
        if rule.kind in ("DOMAIN", "DOMAIN-SUFFIX"):
            return f"||{rule.value}^"
        return None
    raise ValueError(f"unknown platform {platform!r}")


def render_rules(rules: set, platform: str, default_action: str,
                 header: list) -> str:
    """Render a sorted, deterministic rule file for one platform."""
    lines = list(header)
    emitted = set()
    for rule in sorted(rules):
        text = emit(rule, platform, default_action)
        if text is None or text in emitted:
            continue
        emitted.add(text)
        lines.append(text)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Fetching (all failures are warnings, never fatal)
# ---------------------------------------------------------------------------

def fetch_text(url: str, timeout: int = 60) -> str | None:
    """Fetch a URL as text. Returns None (and logs a warning) on any
    failure instead of raising."""
    req = urllib.request.Request(url, headers={"User-Agent": "qx-rules-generator/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"WARNING: fetch failed, skipping {url}: {exc}", file=sys.stderr)
        return None
    return raw.decode("utf-8", "replace")


def fetch_bytes(url: str, timeout: int = 120) -> bytes | None:
    """Fetch a URL as bytes. Returns None (and logs a warning) on any
    failure instead of raising."""
    req = urllib.request.Request(url, headers={"User-Agent": "qx-rules-generator/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"WARNING: fetch failed, skipping {url}: {exc}", file=sys.stderr)
        return None


def parse_text(text: str, parser) -> set:
    """Parse all lines of a fetched text with the given parser."""
    rules: set = set()
    for line in text.splitlines():
        rule = parser(line)
        if rule is not None:
            rules.add(rule)
    return rules


# ---------------------------------------------------------------------------
# Filename sanitising (app names contain Chinese, spaces, brackets)
# ---------------------------------------------------------------------------

_UNSAFE_FILENAME_RE = re.compile(r"[\/\\:\*\?\"<>\|\x00-\x1f]")
_WS_RE = re.compile(r"\s+")


def safe_filename(name: str, suffix: str = ".list") -> str:
    """Turn an app name into a safe filename. Chinese characters are
    kept (valid in filenames); characters illegal in filenames and
    whitespace become `_`. Collapsed runs of `_` are shortened."""
    out = _UNSAFE_FILENAME_RE.sub("_", name.strip())
    out = _WS_RE.sub("_", out)
    out = re.sub(r"_+", "_", out).strip("_")
    if not out:
        out = "unknown"
    if not out.endswith(suffix):
        out += suffix
    return out


# ---------------------------------------------------------------------------
# Secret scan (never mirror hardcoded credentials)
# ---------------------------------------------------------------------------

_SECRET_RE = re.compile(
    r"(api[_-]?key|access[_-]?token|secret|password|passwd)"
    r"[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}[\"']",
    re.IGNORECASE,
)


def looks_like_secret(content: bytes) -> bool:
    """True when a file appears to embed a hardcoded credential.
    These files are excluded from scripts/ and the URL is left
    pointing at the original upstream (never mirrored here)."""
    try:
        text = content.decode("utf-8", "replace")
    except Exception:
        return False
    return bool(_SECRET_RE.search(text))


# ---------------------------------------------------------------------------
# Upstream acquisition: shallow clones (no per-file GitHub API calls)
# ---------------------------------------------------------------------------

def _run_git(args: list, cwd: Path | None = None) -> bool:
    try:
        proc = subprocess.run(
            ["git"] + args, cwd=str(cwd) if cwd else None,
            capture_output=True, text=True, timeout=600)
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"WARNING: git {' '.join(args)} failed: {exc}", file=sys.stderr)
        return False


def ensure_upstream(upstream_dir: Path, name: str) -> Path | None:
    """Ensure the shallow clone for `name` exists under upstream_dir.
    Returns the clone path, or None (with a warning) when it cannot be
    obtained. Clone failure is retried at most once; after that the
    source is skipped and previous output is kept."""
    dest = upstream_dir / name
    if dest.is_dir() and any(dest.iterdir()):
        return dest
    url = CLONE_SOURCES.get(name)
    if url is None:
        return None
    upstream_dir.mkdir(parents=True, exist_ok=True)
    for attempt in (1, 2):
        if name == "ddranic":
            # Heavy repo (geoip ~188M): sparse shallow clone of the
            # two geosite dirs we actually read.
            ok = _run_git(["clone", "--depth", "1", "--filter=blob:none",
                           "--sparse", url, str(dest)])
            if ok:
                ok = _run_git(["sparse-checkout", "set",
                               "geosite/surge", "geosite/clash"], cwd=dest)
        elif name == "nekosayax":
            ok = _run_git(["clone", "--depth", "1", "-b", "modules",
                           url, str(dest)])
        else:
            ok = _run_git(["clone", "--depth", "1", url, str(dest)])
        if ok and dest.is_dir() and any(dest.iterdir()):
            print(f"upstream {name}: shallow clone ok")
            return dest
        print(f"WARNING: clone of {name} failed (attempt {attempt}/2)",
              file=sys.stderr)
        # Remove a partial clone before retrying.
        if dest.exists():
            import shutil
            shutil.rmtree(dest, ignore_errors=True)
    print(f"WARNING: upstream {name} unavailable; keeping previous output",
          file=sys.stderr)
    return None



# ---------------------------------------------------------------------------
# blackmatrix7 frozen base (archived; the tarball never changes)
# ---------------------------------------------------------------------------

def sync_bm7_base(root: Path) -> dict:
    """Ensure the blackmatrix7 frozen base is present under rule/.
    The base is committed to the repo, so in the daily job this is a
    no-op (the marker file exists). Only when the base is missing is
    the pinned tarball fetched and the full rule/ tree extracted.
    Returns stats (empty when nothing was fetched). Raises nothing."""
    if (root / BM7_BASE_MARKER).is_file():
        return {}
    data = fetch_bytes(BM7_TARBALL)
    if data is None:
        print("WARNING: blackmatrix7 base fetch failed; base is missing",
              file=sys.stderr)
        return {}
    stats: dict = {"files": 0}
    try:
        bio = io.BytesIO(data)
        with tarfile.open(fileobj=bio, mode="r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                if not member.name.startswith(BM7_TARBALL_PREFIX):
                    continue
                rel = member.name[len(BM7_TARBALL_PREFIX):]
                # Per-service bm7 READMEs are stale (2025 stats, old
                # branch links); removed from the repo 2026-12-18.
                # Keep only the per-client folder README.
                if rel.endswith("/README.md") and rel.count("/") >= 2:
                    continue
                dest = root / "rule" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                fobj = tar.extractfile(member)
                if fobj is None:
                    continue
                dest.write_bytes(fobj.read())
                stats["files"] += 1
    except (tarfile.TarError, OSError, ValueError) as exc:
        print(f"WARNING: blackmatrix7 tarball unreadable, base missing: {exc}",
              file=sys.stderr)
        return {}
    print(f"blackmatrix7 base: {stats['files']} rule files extracted")
    return stats


# ---------------------------------------------------------------------------
# v2fly / ddranic freshness (per-service domains)
# ---------------------------------------------------------------------------

_V2FLY_LINE_RE = re.compile(r"^(full:|domain:|keyword:|regexp:)?(.+)$")


def parse_v2fly_file(path: Path) -> tuple[set, set]:
    """Parse one v2fly data file. Returns (domains, includes) where
    domains are (kind, value) canonical pairs: plain lines are
    DOMAIN-SUFFIX, `full:` is DOMAIN, `keyword:` is DOMAIN-KEYWORD.
    `regexp:` lines are skipped (not safely convertible)."""
    domains: set = set()
    includes: set = set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return domains, includes
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # Strip attributes (@cn/@ads/@telemetry...) and trailing
        # comments: "2mdn.net @ads" is still a domain of this
        # category (geosite semantics); dropping attributed lines
        # silently lost ~475 domains across 88 services.
        line = line.split(" @")[0].split(" #")[0].strip()
        if not line:
            continue
        if line.startswith("include:"):
            inc = line[len("include:"):].strip()
            if inc:
                includes.add(inc)
            continue
        m = _V2FLY_LINE_RE.match(line)
        if not m:
            continue
        prefix, value = m.group(1) or "", m.group(2).strip()
        if not value or " " in value or "/" in value:
            continue
        if prefix == "full:":
            domains.add(("DOMAIN", value.lower()))
        elif prefix == "keyword:":
            domains.add(("DOMAIN-KEYWORD", value))
        elif prefix == "regexp:":
            continue
        else:
            domains.add(("DOMAIN-SUFFIX", value.lower()))
    return domains, includes


def resolve_v2fly_category(data_dir: Path, name: str,
                           _seen: frozenset | None = None) -> set:
    """Resolve a v2fly category to its full domain set, expanding
    `include:` directives recursively (cycle-safe)."""
    if _seen is None:
        _seen = frozenset()
    if name in _seen:
        return set()
    _seen = _seen | {name}
    path = data_dir / name
    if not path.is_file():
        return set()
    domains, includes = parse_v2fly_file(path)
    for inc in sorted(includes):
        domains |= resolve_v2fly_category(data_dir, inc, _seen)
    return domains


def is_v2fly_meta(name: str) -> bool:
    """True for v2fly categories that are geo/meta lists, not apps."""
    low = name.lower()
    if low in V2FLY_META_EXACT:
        return True
    return low.startswith(V2FLY_META_PREFIXES)


def parse_ddranic_surge_file(path: Path) -> set:
    """Parse one ddranic geosite/surge/*.list file (Surge-style
    canonical lines) into (kind, value) pairs."""
    domains: set = set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return domains
    for line in text.splitlines():
        rule = parse_canonical_line(line)
        if rule is not None and rule.kind in (
                "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"):
            domains.add((rule.kind, rule.value.lower()
                         if rule.kind != "DOMAIN-KEYWORD" else rule.value))
    return domains


def read_service_file(path: Path, platform: str) -> tuple[list, set, str]:
    """Read one bm7 service file. Returns (raw_lines, existing
    (kind, value) pairs, dominant_action). The dominant action is the
    most common action among its rules (for QX this is the service
    name, e.g. Apple); other platforms carry no action.

    `existing` covers only the hand-tuned lines OUTSIDE the
    AUTO-MERGED section: the freshness merge rewrites that section
    wholesale, so counting its lines as existing would drop them
    on the next run and re-add them on the run after (oscillation).
    """
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return [], set(), ""
    existing: set = set()
    actions: dict = {}
    parser = parse_qx_line if platform == "QuantumultX" else parse_canonical_line
    if platform == "Clash":
        parser = parse_clash_line
    for line in strip_auto_section(raw):
        rule = parser(line)
        if rule is None:
            continue
        existing.add((rule.kind, rule.value))
        if rule.action:
            actions[rule.action] = actions.get(rule.action, 0) + 1
    action = ""
    if actions:
        action = sorted(actions.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return raw, existing, action


def strip_auto_section(raw: list) -> list:
    """Remove a previous AUTO-MERGED section from a service file's
    lines (the hand-tuned content above it is kept verbatim)."""
    out: list = []
    skipping = False
    for line in raw:
        if line.strip() == AUTO_BEGIN:
            skipping = True
            continue
        if line.strip() == AUTO_END:
            skipping = False
            continue
        if not skipping:
            out.append(line)
    return out


def apply_auto_section(raw: list, new_rules: list) -> list:
    """Return the file lines with the AUTO-MERGED section replaced by
    new_rules (already rendered in the file's platform format)."""
    base = strip_auto_section(raw)
    # Drop trailing blank lines, then append the section.
    while base and not base[-1].strip():
        base.pop()
    if not new_rules:
        return base + [""] if base else base
    out = base + ["", AUTO_BEGIN]
    out.extend(new_rules)
    out.append(AUTO_END)
    out.append("")
    return out


def normalize_service_name(name: str) -> str:
    """Name key for matching v2fly categories to bm7 services:
    case-insensitive and ignoring -, _ and spaces, so the v2fly
    category `apple-music` matches the bm7 service `AppleMusic`
    instead of becoming a duplicate long-tail service."""
    return re.sub(r"[-_ ]", "", name.lower())


def extra_bucket(name: str) -> str:
    """Bucket directory for an Extra service: its first letter,
    upper-cased; digit/symbol-led names go to "0-9". Keeps every
    Extra directory far below GitHub's 1000-entry listing limit."""
    if name and name[0].isalpha():
        return name[0].upper()
    return "0-9"


def is_auto_added_service_dir(svc_dir: Path) -> bool:
    """True when a service directory was created by the v2fly
    auto-add path (its <name>.list header carries the marker).
    Only such directories are ever removed by the Extra cleanup;
    hand-tuned bm7 services are never touched."""
    target = svc_dir / (svc_dir.name + ".list")
    try:
        with target.open(encoding="utf-8", errors="replace") as fh:
            head = [next(fh, "") for _ in range(10)]
    except OSError:
        return False
    return any(AUTO_ADDED_MARKER in line or EXTRA_ADDED_MARKER in line
               for line in head)


def main_service_names(qx_dir: Path) -> list:
    """Main-layer services: directories under rule/QuantumultX that
    are not v2fly auto-added long-tail services."""
    return sorted(d.name for d in qx_dir.iterdir()
                  if d.is_dir() and not is_auto_added_service_dir(d))


def merge_freshness(root: Path, upstream_dir: Path,
                    include_v2fly: bool = True) -> dict:
    """Merge fresh per-service domains into the bm7 base.

    Freshness sources (combined into ONE auto-merged section per
    service file, so they never clobber each other):
    - v2fly/domain-list-community (+ ddranic/ios-proxy-rules, which
      is v2fly-derived): new domains are ADDED to the matching
      service file. (Skipped when the v2fly clone is unavailable.)
    - ddgksf2013.top filter lists (Apple/Github/Spotify, fetched over
      HTTPS from the author's own site): same treatment.

    For each v2fly category that matches a main-layer service
    (normalized name: case-insensitive, ignoring -, _ and spaces,
    so `apple-music` feeds `AppleMusic`), new domains are APPENDED
    to that service's files in every platform (inside the
    AUTO-MERGED section; hand-tuned lines above are never touched).
    New domains use the service file's own policy (QX action =
    service name). v2fly categories with no main-layer service
    become Extra-layer services under
    rule/Extra/<Platform>/<Bucket>/<name>/ for every routing
    platform (QX policy "Proxy", other platforms no action, like
    the Ai service), recorded in the manifest as v2fly-added apps.
    The flat main directories therefore stay at bm7 scale and never
    hit GitHub's 1000-entry directory-listing truncation. Auto-added
    directories left in rule/QuantumultX by the pre-Extra layout are
    removed (migrated), as are Extra directories whose category has
    become a main service or vanished upstream; only directories
    carrying the auto-added header marker are ever removed. The
    ddgksf2013.top Ai.yaml becomes a NEW Ai service (all platforms).

    Returns stats. Raises nothing; a missing/unreadable upstream is a
    warning and leaves every service file untouched."""
    stats = {"matched_services": 0, "new_domains_total": 0,
             "new_services": 0, "new_service_domains": 0,
             "top_services": 0, "top_domains": 0,
             "refinement_services": 0, "refinement_rules": 0}
    qx_dir = root / "rule" / "QuantumultX"
    if not qx_dir.is_dir():
        print("WARNING: rule/QuantumultX missing; freshness merge skipped",
              file=sys.stderr)
        return stats
    services = main_service_names(qx_dir)
    # Fresh domains per service: service -> set[(kind, value)].
    fresh_by_service: dict = {}

    def add_fresh(service: str, domains: set) -> None:
        if not domains:
            return
        fresh_by_service.setdefault(service, set()).update(domains)

    # -- v2fly (+ ddranic) --
    v2fly_dir = upstream_dir / "v2fly"
    data_dir = v2fly_dir / "data"
    v2_names: dict = {}
    matched_v2: set = set()
    if not include_v2fly:
        print("freshness: v2fly skipped (--skip-freshness)",
              file=sys.stderr)
    elif data_dir.is_dir():
        v2_names = {p.name: p.name for p in data_dir.iterdir()
                    if p.is_file()}
        v2_by_norm: dict = {}
        for n in v2_names:
            v2_by_norm.setdefault(normalize_service_name(n), []).append(n)
        dd_surge = upstream_dir / "ddranic" / "geosite" / "surge"
        for service in services:
            candidates = v2_by_norm.get(normalize_service_name(service), [])
            candidates = list(candidates) + [
                cat for cat, svc in V2FLY_ALIASES.items()
                if svc == service and cat in v2_names
                and cat not in candidates]
            if not candidates:
                continue
            matched_v2.update(candidates)
            domains: set = set()
            for v2name in sorted(candidates):
                domains |= resolve_v2fly_category(data_dir, v2name)
                if dd_surge.is_dir():
                    dd_file = dd_surge / (v2name + ".list")
                    if dd_file.is_file():
                        domains |= parse_ddranic_surge_file(dd_file)
            add_fresh(service, domains)
            if domains:
                stats["matched_services"] += 1
    else:
        print("WARNING: v2fly data/ not available; v2fly freshness skipped",
              file=sys.stderr)
    # -- ddgksf2013.top filter lists (Apple/Github/Spotify) --
    top_filter = upstream_dir / "ddgksf2013-top" / "filter"
    top_map = {"Apple": "Apple", "Github": "GitHub", "Spotify": "Spotify"}
    for fname, service in top_map.items():
        p = top_filter / (fname + ".list")
        if not p.is_file():
            continue
        domains: set = set()
        for line in p.read_text(encoding="utf-8",
                                errors="replace").splitlines():
            rule = parse_qx_line(line)
            if rule is not None and rule.kind in (
                    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"):
                domains.add((rule.kind, rule.value))
        add_fresh(service, domains)
        if domains:
            stats["top_services"] += 1
            stats["top_domains"] += len(domains)
    # -- refinement overlay (ACL4SSR / LM-Firefly / Semporia /
    # QuixoticHeart per-service lists) --
    svc_by_norm = {normalize_service_name(s): s for s in services}
    refined: set = set()
    for entry in REFINEMENT_SOURCES:
        clone, subdirs, fmt = entry[0], entry[1], entry[2]
        pattern = entry[3] if len(entry) > 3 else "*.list"
        parser = {"qx": parse_qx_line,
                  "clash": parse_clash_line}.get(
                      fmt, parse_canonical_line)
        for sub in subdirs:
            src_dir = upstream_dir / clone / sub
            if not src_dir.is_dir():
                continue
            for p in sorted(src_dir.glob(pattern)):
                if p.name.startswith("._"):
                    continue
                key = normalize_service_name(p.stem).replace("&", "")
                if key in REFINEMENT_EXCLUDE_STEMS:
                    continue
                service = svc_by_norm.get(
                    normalize_service_name(
                        REFINEMENT_ALIASES.get(key, ""))) \
                    or svc_by_norm.get(key)
                if service is None or service in REFINEMENT_EXCLUDE:
                    continue
                rules: set = set()
                for line in p.read_text(
                        encoding="utf-8", errors="replace").splitlines():
                    rule = parser(line)
                    if rule is None or rule.kind not in REFINEMENT_KINDS:
                        continue
                    value = rule.value
                    if rule.kind in ("DOMAIN", "DOMAIN-SUFFIX",
                                     "DOMAIN-WILDCARD"):
                        value = value.lower()
                    if not value or " " in value:
                        continue
                    rules.add((rule.kind, value))
                if rules:
                    add_fresh(service, rules)
                    refined.add(service)
                    stats["refinement_rules"] += len(rules)
    stats["refinement_services"] = len(refined)
    # -- write the combined AUTO-MERGED section per service file --
    for service in sorted(fresh_by_service):
        domains = fresh_by_service[service]
        added_total = 0
        for platform in PLATFORMS:
            plat_dir = root / "rule" / platform
            svc_dir = plat_dir / service
            if not svc_dir.is_dir():
                continue
            # All variants (main .list, _Resolve.list, Clash .yaml /
            # _No_Resolve.yaml): merging only into the main list left
            # variant subscribers without the fresh domains.
            targets = sorted(
                c for c in svc_dir.iterdir()
                if c.is_file() and c.suffix in (".list", ".yaml", ".txt")
                and (c.stem == service
                     or c.stem.startswith(service + "_")))
            for target in targets:
              raw, existing, action = read_service_file(target, platform)
              fresh = sorted((k, v) for (k, v) in domains
                             if (k, v) not in existing)
              has_auto = any(l.strip() == AUTO_BEGIN for l in raw)
              if not fresh and not has_auto:
                  continue
              new_rules = []
              for kind, value in fresh:
                  rule = Rule(kind, value, action)
                  text = emit(rule, platform, "")
                  if text is not None:
                      if "_Domain" in target.stem:
                          # Domain-behavior variants carry plain
                          # domains only, in their own notation:
                          # exact DOMAIN stays bare, DOMAIN-SUFFIX
                          # takes the ./+. prefix. (Writing exact
                          # domains with the prefix silently turned
                          # them into suffix rules.)
                          if kind not in ("DOMAIN", "DOMAIN-SUFFIX"):
                              continue
                          if kind == "DOMAIN":
                              text = (f"  - '{value}'"
                                      if target.suffix == ".yaml"
                                      else value)
                          elif target.suffix == ".yaml":
                              text = f"  - '+.{value}'"
                          elif target.name.endswith("_For_Clash.txt"):
                              text = f"+.{value}"
                          else:
                              text = f".{value}"
                      elif "_IP" in target.stem:
                          # Ipcidr-behavior variants carry plain
                          # CIDRs only; typed DOMAIN/IP-CIDR lines
                          # here make Mihomo reject the provider.
                          if kind not in ("IP-CIDR", "IP-CIDR6"):
                              continue
                          text = (f"  - '{value}'"
                                  if target.suffix == ".yaml"
                                  else value)
                      elif target.suffix == ".yaml":
                          text = "  - " + text
                      # IP rules carry no-resolve in the bm7 base
                      # on Surge/Loon/Shadowrocket and in every
                      # *_No_Resolve variant; match that style.
                      if kind in ("IP-CIDR", "IP-CIDR6") and (
                              platform in ("Surge", "Loon",
                                           "Shadowrocket")
                              or "No_Resolve" in target.stem):
                          text += ",no-resolve"
                      new_rules.append(text)
              if not new_rules and not has_auto:
                  continue
              # Apply even when empty: a stale AUTO-MERGED section
              # (e.g. typed lines an older generator wrote into an
              # _IP/_Domain variant) must be stripped, not kept.
              new_lines = apply_auto_section(raw, new_rules)
              text_out = "\n".join(new_lines)
              if not text_out.endswith("\n"):
                  text_out += "\n"
              if target.read_text(encoding="utf-8", errors="replace") != text_out:
                  target.write_text(text_out, encoding="utf-8")
              if target.stem == service:
                added_total += len(new_rules)
        stats["new_domains_total"] += added_total
    # -- v2fly categories with no main-layer service -> Extra layer.
    if v2_names:
        expected_extra: set = set()
        for v2name in sorted(v2_names):
            if v2name in matched_v2 or is_v2fly_meta(v2name):
                continue
            domains = resolve_v2fly_category(data_dir, v2name)
            domains = {(k, v) for (k, v) in domains
                       if k in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD")}
            if not domains:
                continue
            expected_extra.add(v2name)
            header = [
                f"# NAME: {v2name}",
                "# AUTHOR: mingforge",
                "# REPO: https://github.com/mingforge/ios-rules",
                "# NOTE: no main-directory service existed for this app; "
                "kept in the Extra layer (rule/Extra/) so the main "
                "directories stay browsable. QX policy defaults to "
                "Proxy (see rule/MANIFEST.md).",
            ]
            rules = {Rule(k, v, "") for (k, v) in domains}
            for platform in EXTRA_PLATFORMS:
                svc_dir = (root / "rule" / "Extra" / platform
                           / extra_bucket(v2name) / v2name)
                svc_dir.mkdir(parents=True, exist_ok=True)
                target = svc_dir / (v2name + ".list")
                action = "Proxy" if platform == "QuantumultX" else ""
                text = render_rules(rules, platform, action, header)
                if not target.exists() or target.read_text(
                        encoding="utf-8") != text:
                    target.write_text(text, encoding="utf-8")
            stats["new_services"] += 1
            stats["new_service_domains"] += len(rules)
        # -- cleanup migration: remove auto-added directories from
        # the flat QX directory (pre-Extra layout) and stale Extra
        # directories (category became a main service, turned meta,
        # or vanished upstream). Only marker-carrying dirs are cut.
        removed = 0
        for d in sorted(qx_dir.iterdir()):
            if d.is_dir() and is_auto_added_service_dir(d):
                shutil.rmtree(d)
                removed += 1
        extra_root = root / "rule" / "Extra"
        if extra_root.is_dir():
            for plat_dir in sorted(extra_root.iterdir()):
                if not plat_dir.is_dir():
                    continue
                for bucket_dir in sorted(plat_dir.iterdir()):
                    if not bucket_dir.is_dir():
                        continue
                    for d in sorted(bucket_dir.iterdir()):
                        if (d.is_dir() and d.name not in expected_extra
                                and is_auto_added_service_dir(d)):
                            shutil.rmtree(d)
                            removed += 1
                    if not any(bucket_dir.iterdir()):
                        bucket_dir.rmdir()
                if not any(plat_dir.iterdir()):
                    plat_dir.rmdir()
        stats["extra_removed"] = removed
    # -- ddgksf2013.top Ai.yaml -> NEW Ai service (all platforms) --
    ai_path = top_filter / "Ai.yaml"
    if ai_path.is_file():
        ai_rules: set = set()
        for line in ai_path.read_text(encoding="utf-8",
                                      errors="replace").splitlines():
            rule = parse_clash_line(line)
            if rule is not None and rule.kind in (
                    "DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD"):
                ai_rules.add(rule)
        # Union in the freshness overlay for Ai (fmz200 AI.list,
        # LM-Firefly AIServices-Oversea, v2fly category-ai-!cn):
        # this block rewrites Ai.list wholesale, so without this
        # the AUTO-MERGED additions above would be clobbered.
        for kind, value in fresh_by_service.get("Ai", set()):
            ai_rules.add(Rule(kind, value, ""))
        if ai_rules:
            header = [
                "# NAME: Ai",
                "# AUTHOR: mingforge",
                "# REPO: https://ddgksf2013.top/filter/Ai.yaml",
                "# NOTE: AI services (OpenAI/ChatGPT, Anthropic/Claude,",
                "# Gemini, Cursor, Perplexity, xAI/Grok, ...). Policy Ai.",
            ]
            for platform in PLATFORMS:
                if platform == "AdGuard":
                    continue  # routing, not ad-blocking
                plat_dir = root / "rule" / platform
                svc_dir = plat_dir / "Ai"
                svc_dir.mkdir(parents=True, exist_ok=True)
                target = svc_dir / "Ai.list"
                action = "Ai" if platform == "QuantumultX" else ""
                text = render_rules(ai_rules, platform, action, header)
                if not target.exists() or target.read_text(
                        encoding="utf-8") != text:
                    target.write_text(text, encoding="utf-8")
            stats["new_services"] += 1
            stats["new_service_domains"] += len(ai_rules)
    # -- long-tail services (LONGTAIL_SERVICES) -> NEW main-layer
    # services (all platforms), rebuilt wholesale like Ai. A source
    # that is unavailable contributes nothing; a service with no
    # rules at all keeps its previous files (never wiped).
    for service, specs in sorted(LONGTAIL_SERVICES.items()):
        rules = set()
        notes = []
        for spec in specs:
            if spec[0] == "v2fly":
                if data_dir.is_dir():
                    for kind, value in resolve_v2fly_category(
                            data_dir, spec[1]):
                        rules.add(Rule(kind, value, ""))
                    notes.append(f"v2fly {spec[1]}")
            elif spec[0] == "file":
                _tag, clone, rel, fmt = spec
                p = upstream_dir / clone / rel
                if p.is_file():
                    parser = {"qx": parse_qx_line,
                              "clash": parse_clash_line}.get(
                                  fmt, parse_canonical_line)
                    for line in p.read_text(
                            encoding="utf-8",
                            errors="replace").splitlines():
                        rule = parser(line)
                        if rule is not None:
                            rules.add(Rule(rule.kind, rule.value, ""))
                    notes.append(f"{clone}/{rel}")
            elif spec[0] == "static":
                for value in spec[1]:
                    rules.add(Rule("DOMAIN-SUFFIX", value, ""))
                notes.append("curated")
        # Only kinds every platform emitter can render (QX has no
        # IP-ASN / PROCESS-NAME form here).
        rules = {r for r in rules if r.kind in REFINEMENT_KINDS
                 and r.value and " " not in r.value}
        if not rules:
            continue
        header = [
            f"# NAME: {service}",
            "# AUTHOR: mingforge",
            "# REPO: https://github.com/mingforge/ios-rules",
            "# NOTE: long-tail service; sources: "
            + ", ".join(notes) + ".",
        ]
        for platform in PLATFORMS:
            if platform == "AdGuard":
                continue  # routing, not ad-blocking
            svc_dir = root / "rule" / platform / service
            svc_dir.mkdir(parents=True, exist_ok=True)
            target = svc_dir / (service + ".list")
            action = service if platform == "QuantumultX" else ""
            text = render_rules(rules, platform, action, header)
            if not target.exists() or target.read_text(
                    encoding="utf-8") != text:
                target.write_text(text, encoding="utf-8")
        stats["new_services"] += 1
        stats["new_service_domains"] += len(rules)
        stats.setdefault("longtail_services", 0)
        stats["longtail_services"] += 1
    print(f"freshness: {stats['matched_services']} matched services, "
          f"{stats['new_domains_total']} new domains merged, "
          f"{stats['new_services']} new services "
          f"({stats['new_service_domains']} domains), "
          f"ddgksf2013.top: {stats['top_services']} lists, "
          f"{stats['top_domains']} domains, "
          f"refinement: {stats['refinement_services']} services, "
          f"{stats['refinement_rules']} rules")
    return stats


def fetch_ddgksf2013_top(upstream_dir: Path) -> dict:
    """Fetch ddgksf2013's own-site files (ddgksf2013.top) over HTTPS
    into upstream/ddgksf2013-top/. The site is a second home for his
    content besides GitHub (his QX config lives there, not in the
    Profile repo). A fetch failure is a warning; the GitHub side is
    unaffected. Returns {filename: bytes} for the files obtained."""
    base = "https://ddgksf2013.top/"
    files = {
        "Profile/QuantumultX.conf": "Profile/QuantumultX.conf",
        "filter/Ai.yaml": "filter/Ai.yaml",
        "filter/Apple.list": "filter/Apple.list",
        "filter/Github.list": "filter/Github.list",
        "filter/Spotify.list": "filter/Spotify.list",
    }
    dest_dir = upstream_dir / "ddgksf2013-top"
    out: dict = {}
    for remote, rel in files.items():
        dest = dest_dir / rel
        if dest.is_file() and dest.stat().st_size > 0:
            # Already fetched (local run); reuse.
            out[rel] = dest.read_bytes()
            continue
        data = fetch_bytes(base + remote)
        if data is None:
            print(f"WARNING: ddgksf2013.top {remote} unavailable; skipped",
                  file=sys.stderr)
            continue
        # The site returns an HTML landing page for paths it does not
        # serve; never store HTML as a rule file.
        if data.lstrip().lower().startswith(b"<!doctype html"):
            print(f"WARNING: ddgksf2013.top {remote} returned HTML, skipped",
                  file=sys.stderr)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        out[rel] = data
    if out:
        print(f"ddgksf2013.top: {len(out)} file(s) fetched")
    return out




# ---------------------------------------------------------------------------
# Splitting QX files by app (`# > <AppName>` markers)
# ---------------------------------------------------------------------------

_APP_MARKER_RE = re.compile(r"^#\s*>\s*(.+?)\s*$")
_BIG_MARKER_RE = re.compile(r"^#\s*>{3,}.*$")


def split_qx_by_app(text: str) -> tuple[dict, list]:
    """Split a QX file that is organised by `# > <AppName>` markers
    (fmz200's filter.list and rewrite.snippet) into per-app sections.

    Returns (sections, preamble) where sections maps app name -> list
    of rule lines (comments and blanks removed, `;`-prefixed disabled
    lines skipped) and preamble is the header comment lines before the
    first marker. Big `# >>>` group separators are ignored."""
    sections: dict = {}
    order: list = []
    current: str | None = None
    preamble: list = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _APP_MARKER_RE.match(line)
        if m and not line.startswith("# >>>"):
            current = m.group(1).strip()
            if current not in sections:
                sections[current] = []
                order.append(current)
            continue
        if _BIG_MARKER_RE.match(line):
            continue
        if line.startswith("#") or line.startswith("//"):
            if current is None:
                preamble.append(raw)
            continue
        if line.startswith(";"):
            continue  # disabled by the author
        if re.match(r"hostname\s*=", line, re.IGNORECASE) or \
                line.lower().startswith("[mitm]"):
            # Global MITM declaration, not an app rule. In fmz200's
            # combined files it sits at the very end; keeping it
            # would dump ~1000 hostnames into the last app section.
            # Per-app hosts are re-derived from URL patterns.
            continue
        if current is None:
            continue  # stray rule before any app section
        sections[current].append(line)
    # Preserve insertion order.
    ordered = {name: sections[name] for name in order}
    return ordered, preamble


# ---------------------------------------------------------------------------
# Rewrite: merge, URL rewriting, MITM
# ---------------------------------------------------------------------------

_SCRIPT_ACTION_RE = re.compile(
    r"(script-response-body|script-response-header|script-request-header"
    r"|script-request-body|script-echo-response"
    r"|script-analyze-echo-response)\s+(\S+)", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def normalize_script_url(url: str) -> str:
    """Normalise a script URL: github.com/<o>/<r>/raw/<b>/<p> becomes
    the equivalent raw.githubusercontent.com URL."""
    m = re.match(r"https://github\.com/([^/]+/[^/]+)/raw/(.+)$", url)
    if m:
        return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}"
    return url


def script_url_to_relpath(url: str) -> str | None:
    """Map a script URL to its path under scripts/ in this repo.
    Returns None when the URL cannot be mapped (kept as-is)."""
    url = normalize_script_url(url).split("?")[0]
    m = re.match(
        r"https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(.+)$", url)
    if m:
        owner, repo, rest = m.groups()
        m2 = re.match(r"refs/heads/([^/]+)/(.+)$", rest)
        path = m2.group(2) if m2 else (
            rest.split("/", 1)[1] if "/" in rest else rest)
        path = urllib.parse.unquote(path)
        path = urllib.parse.unquote(path)
        if owner == "fmz200" and repo == "wool_scripts":
            if path.startswith("Scripts/") or path.startswith(
                    "QuantumultX/scripts/"):
                return f"fmz200/{path}"
            return f"fmz200/{path}"
        if owner == "ddgksf2013" and repo == "Scripts":
            return f"ddgksf2013/Scripts/{path}"
        return f"third-party/{owner}/{repo}/{path}"
    m = re.match(
        r"https://gist\.githubusercontent\.com/([^/]+)/([^/]+)/(.+)$", url)
    if m:
        user, gid, rest = m.groups()
        return f"third-party/gist/{user}/{gid}/{rest}"
    return None


_GENERIC_SEGMENTS = {
    "script", "scripts", "quantumultx", "quanx", "qx", "task",
    "tasks", "rules", "js", "sgmodule", "2020scripts", "proxy-script",
    "r-store", "res", "raw", "file", "asset",
}


def script_identity_to_target(identity: str) -> str:
    """Map a script identity (source-encoded path, as returned by
    script_url_to_relpath) to its published path under scripts/:
    flat, organised by app, with no author directories. Generic
    container segments (Scripts/, QuantumultX/, rules/js/ ...) are
    stripped; the app directory, when present, is kept."""
    if identity.startswith("fmz200/Scripts/"):
        return identity[len("fmz200/Scripts/"):]
    if identity.startswith("fmz200/QuantumultX/scripts/"):
        return identity[len("fmz200/QuantumultX/scripts/"):]
    if identity.startswith("fmz200/"):
        return identity[len("fmz200/"):]
    if identity.startswith("ddgksf2013/Scripts/"):
        return identity[len("ddgksf2013/Scripts/"):]
    if identity.startswith("third-party/"):
        parts = identity.split("/")[1:]
        if parts and parts[0] == "gist":
            return parts[-1]
        parts = parts[2:]  # drop owner/repo
        while len(parts) > 1 and parts[0].lower() in _GENERIC_SEGMENTS:
            parts = parts[1:]
        # No spaces in published script paths (QX rule lines are
        # whitespace-delimited; e.g. "H Would Group-QX.js").
        return "/".join(parts).replace(" ", "_")
    return identity


def script_owner_tag(identity: str) -> str:
    """Short source tag used only to disambiguate same-named scripts
    from different sources (e.g. 555Ad-ddgksf2013.js)."""
    if identity.startswith("third-party/"):
        parts = identity.split("/")
        if len(parts) > 2 and parts[1] == "gist":
            return parts[2]
        return parts[1] if len(parts) > 1 else "third-party"
    return identity.split("/")[0]


def script_source_url(identity: str) -> str:
    """Upstream URL a mirrored script came from (header comment)."""
    if identity.startswith("fmz200/"):
        return ("https://github.com/fmz200/wool_scripts/blob/HEAD/"
                + identity[len("fmz200/"):])
    if identity.startswith("ddgksf2013/Scripts/"):
        return ("https://github.com/ddgksf2013/Scripts/blob/HEAD/"
                + identity[len("ddgksf2013/Scripts/"):])
    if identity.startswith("third-party/gist/"):
        parts = identity.split("/")
        return f"https://gist.github.com/{parts[2]}/{parts[3]}"
    if identity.startswith("third-party/"):
        parts = identity.split("/")
        return (f"https://github.com/{parts[1]}/{parts[2]}"
                f"/blob/HEAD/{'/'.join(parts[3:])}")
    return identity


def add_source_header(data: bytes, identity: str) -> bytes:
    """Prepend a one-line source header to a JS script (JSON files
    cannot carry comments and are left untouched). Idempotent."""
    if not identity.lower().endswith(".js"):
        return data
    if data.startswith(b"// Source:"):
        return data
    header = f"// Source: {script_source_url(identity)}\n".encode()
    return header + data


def strip_source_header(data: bytes) -> bytes:
    if data.startswith(b"// Source:"):
        nl = data.find(b"\n")
        if nl != -1:
            return data[nl + 1:]
    return data


def load_script_map(root: Path) -> dict:
    """Identity -> published scripts/ path, written by build_scripts
    to tools/script-map.json (collision suffixes live there)."""
    p = root / "tools" / "script-map.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def collect_script_urls(text: str) -> set:
    """Collect the script URLs referenced by script-* rewrite rules
    in a text (only the URL after the script-* action, not URLs inside
    URL-REGEX patterns or comments)."""
    urls: set = set()
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("//"):
            continue
        m = _SCRIPT_ACTION_RE.search(s)
        if m:
            urls.add(normalize_script_url(m.group(2)))
    return urls


_HOSTNAME_FROM_URL_RE = re.compile(
    r"https\??://(?:www\.)?([A-Za-z0-9-]+(?:\\?\.[A-Za-z0-9-]+)*)")


def extract_mitm_hostnames(text: str) -> set:
    """Extract the hostnames a rewrite text needs MITM for: from the
    URL-REGEX patterns of its rules and from any existing
    `hostname = ...` lines. Only the URL PATTERN part of a rule is
    used (the text before the script-* action); the script URL itself
    is never a MITM hostname. Returns bare hostnames (no wildcards
    expanded, no ports)."""
    hosts: set = set()
    in_mitm = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.lower().startswith("[mitm]"):
            in_mitm = True
            continue
        if line.startswith("[") and line.endswith("]"):
            in_mitm = False
            continue
        if in_mitm:
            m = re.match(r"hostname\s*=\s*(.+)$", line, re.IGNORECASE)
            if m:
                for h in m.group(1).split(","):
                    h = h.strip().strip("\"'")
                    if h:
                        hosts.add(h)
            continue
        if line.startswith("#") or line.startswith("//"):
            continue
        m = re.match(r"hostname\s*=\s*(.+)$", line, re.IGNORECASE)
        if m:
            for h in m.group(1).split(","):
                h = h.strip().strip("\"'")
                if h:
                    hosts.add(h)
            continue
        # Rewrite rule line: only the URL pattern (before the action)
        # can contribute a MITM hostname. Normalise escaped slashes
        # (patterns use `\/`) so the pattern URL matches.
        clean = line.replace("\\/", "/")
        # http(s://tiebac|://c.tieba)\.baidu.com alternation:
        # both hosts share the suffix after the group.
        m_alt = re.search(
            r"http\(s://([A-Za-z0-9-]+)\|://"
            r"([A-Za-z0-9.-]+(?:\\\.[A-Za-z0-9.-]+)*)\)"
            r"\\\.([A-Za-z0-9.-]+(?:\\\.[A-Za-z0-9.-]+)*)", clean)
        if m_alt:
            suffix = m_alt.group(3).replace("\\.", ".")
            hosts.add(f"{m_alt.group(1)}.{suffix}".lower())
            host2 = m_alt.group(2).replace("\\.", ".")
            hosts.add(f"{host2}.{suffix}".lower())
        m_act = _SCRIPT_ACTION_RE.search(clean)
        pattern_part = clean[:m_act.start()] if m_act else clean
        pattern_part = pattern_part.split(" url ")[0]
        for host in _hosts_from_pattern(pattern_part):
            hosts.add(host)
    return hosts


def _hosts_from_pattern(pattern_part: str) -> set:
    """Literal hostnames in a URL-regex pattern, expanding simple
    alternations: edith\\.(xiaohongshu|rnote)\\.com yields both
    edith.xiaohongshu.com and edith.rnote.com. Optional groups
    (gql(-fed)?\\.reddit\\.com) yield both forms; hosts with
    wildcards/classes (.*\\.example\\.com, img0[1-9]\\.x\\.com)
    degrade to *.example.com / *.x.com. Without this, apps using
    such hosts got no [mitm] section at all."""
    # https://, https?:// and fmz200's http?:\/\/ spellings;
    # plain http:// needs no MITM hostname.
    m = re.search(r"http(?:s\\?(?:\?)?|\?)://(.+)$", pattern_part)
    if not m:
        return set()
    seg = m.group(1)
    if not (seg.startswith("(") and "/" in seg.split("|")[0]):
        seg = seg.split("/")[0]
    # Full-host alternation: (host1/path|host2/path)
    if seg.startswith("(") and "|" in seg and "/" in seg.split("|")[0]:
        inner = seg[1:seg.rfind(")")] if ")" in seg else seg[1:]
        out = set()
        for alt in inner.split("|"):
            out |= _hosts_from_pattern("https://" + alt)
        return out
    raw = seg.replace("\\.", "\x00")
    variants = [raw]
    for _ in range(5):
        nxt = []
        for v in variants:
            g = re.search(r"\((?:\?:)?([^()]*)\)(\?)?", v)
            if not g:
                nxt.append(v); continue
            alts = g.group(1).split("|")
            if g.group(2):
                alts.append("")
            for alt in alts:
                nxt.append(v[:g.start()] + alt + v[g.end():])
        if nxt == variants:
            break
        variants = nxt[:32]
    out = set()
    for v in variants:
        host = v.replace("\x00", ".").replace("\\", "")
        host = host.split("(")[0].split(":")[0].strip(".").lower()
        if host.startswith("www."):
            host = host[4:]
        if re.fullmatch(r"[a-z0-9.-]+", host) and "." in host:
            out.add(host)
            continue
        # Wildcard/class host: keep literal suffix as *.suffix
        labels = [l for l in host.split(".")
                  if re.fullmatch(r"[a-z0-9-]+", l)]
        if len(labels) >= 2:
            out.add("*." + ".".join(labels[-2:]))
    return out


# External script URLs verified dead (404) on 2026-12-16; rules
# pointing at them can never run, so they are dropped at build time
# instead of being shipped broken. Re-check before removing entries.
DEAD_SCRIPT_URLS = {
    "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/script/eleme/eleme_daily.js",
    "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/script/meituan/maicai_checkin.js",
    "https://raw.githubusercontent.com/chavyleung/scripts/master/10086/10086.cookie.js",
    "https://raw.githubusercontent.com/chavyleung/scripts/master/bcz/bcz.cookie.js",
    "https://raw.githubusercontent.com/chavyleung/scripts/master/dbsj/dbsj.cookie.js",
    "https://raw.githubusercontent.com/chavyleung/scripts/master/rrtv/rrtv.cookie.js",
    "https://raw.githubusercontent.com/chavyleung/scripts/master/zimuzu/zimuzu.cookie.js",
    "https://raw.githubusercontent.com/chouchoui/QuanX/master/Scripts/testflight/TF_keys.js",
    "https://raw.githubusercontent.com/fmz200/wool_scripts/main/xiaomiSports/xmSports.js",
    "https://raw.githubusercontent.com/id77/QuantumultX/master/task/163GameVip.cookie.js",
    "https://raw.githubusercontent.com/id77/QuantumultX/master/task/geekhub.cookie.js",
}


def rewrite_script_urls(text: str, url_map: dict) -> tuple[str, int]:
    """Rewrite script URLs in a rewrite text using url_map
    (original -> our raw URL). Only the URL after a script-* action
    is replaced; URLs inside URL-REGEX patterns are untouched.
    Returns (new_text, replaced_count)."""
    count = 0
    out: list = []
    for line in text.splitlines():
        m = _SCRIPT_ACTION_RE.search(line)
        if m and normalize_script_url(m.group(2)) in DEAD_SCRIPT_URLS:
            continue  # dead upstream script; rule can never run
        if m:
            orig = normalize_script_url(m.group(2))
            if orig in url_map:
                line = line[:m.start(2)] + url_map[orig] + line[m.end(2):]
                count += 1
        out.append(line)
    return "\n".join(out) + "\n", count


def build_rewrite(root: Path, upstream_dir: Path,
                  skip_upstream: bool) -> dict:
    """Build rewrite/ from fmz200 + ddgksf2013.

    fmz200's rewrite.snippet (730 apps, `# > AppName` markers) is
    split per app; its cleanup/cookies/weibo/XWebAds snippets are kept
    as single files. ddgksf2013's per-app .conf files are kept per
    app. Script URLs are rewritten to this repo's scripts/ raw
    addresses (see build_scripts); unresolvable URLs stay original
    with a warning. Every output snippet gets a [mitm] section with
    the hostnames it needs, merged with any upstream [mitm] it had.

    Returns stats. Never deletes output on upstream failure."""
    stats = {"fmz200_apps": 0, "ddgksf2013_files": 0,
             "urls_rewritten": 0, "urls_unresolved": 0,
             "mitm_hostnames": 0}
    rw_dir = root / "rewrite"
    rw_dir.mkdir(parents=True, exist_ok=True)
    if skip_upstream:
        return stats
    fmz = upstream_dir / "fmz200" / "QuantumultX" / "rewrite"
    ddg = upstream_dir / "ddgksf2013-Rewrite"
    # -- collect script URLs first, so we know the rewrite mapping --
    all_texts: dict = {}
    if fmz.is_dir():
        for name in ("rewrite.snippet", "cleanup.snippet",
                     "cookies.snippet", "weibo.snippet", "XWebAds.snippet"):
            p = fmz / name
            if p.is_file():
                all_texts[f"fmz200/{name}"] = p.read_text(
                    encoding="utf-8", errors="replace")
    if ddg.is_dir():
        for sub in ("AdBlock", "Function", "Html"):
            d = ddg / sub
            if d.is_dir():
                for p in sorted(d.glob("*.conf")):
                    all_texts[f"ddgksf2013/{sub}/{p.name}"] = p.read_text(
                        encoding="utf-8", errors="replace")
    zen = upstream_dir / "zenmo"
    if zen.is_dir():
        for name in zenmo_snippets(zen):
            p = zen / name
            if p.is_file():
                all_texts[f"zenmo/{name}"] = p.read_text(
                    encoding="utf-8", errors="replace")
    # xingjiu29 (杏九): per-app repos, auto-discovered. QX
    # snippets and Loon/Surge native modules alike go into
    # all_texts so their script URLs join the mirror map.
    xj_modules = xingjiu_modules(upstream_dir / "xingjiu29")
    for mod in xj_modules:
        key = (f"xingjiu29/{mod['repo']}/{mod['path'].name}")
        all_texts[key] = mod["path"].read_text(
            encoding="utf-8", errors="replace")
        mod["key"] = key
    if not all_texts:
        print("WARNING: no rewrite sources available; keeping previous "
              "rewrite/ output", file=sys.stderr)
        return stats
    # URL map: original script URL -> our scripts/ raw URL. A URL is
    # only mapped when the script file exists under scripts/ (or under
    # the upstream trees, which build_scripts mirrors). Unmapped URLs
    # stay original.
    scripts_dir = root / "scripts"
    script_map = load_script_map(root)
    url_map: dict = {}
    unresolved: set = set()
    for text in all_texts.values():
        urls = collect_script_urls(text)
        # Loon/Surge native modules reference scripts as
        # script-path=<url>, not QX script-* actions.
        urls |= set(re.findall(
            r"https://raw\.githubusercontent\.com/[^\s\"'<>,]+?\.js"
            r"(?:\?[^\s\"'<>,]*)?",
            text))
        for url in urls:
            rel = script_url_to_relpath(url)
            if rel is None:
                unresolved.add(url)
                continue
            # Published path: flat by app (see
            # script_identity_to_target); the map carries any
            # collision suffix build_scripts assigned.
            target = script_map.get(rel) or script_identity_to_target(rel)
            # The script must exist either in the already-built
            # scripts/ or in an upstream tree we mirror.
            if (scripts_dir / target).is_file() or _script_in_upstream(
                    upstream_dir, rel):
                url_map[url] = (f"{OUR_RAW_BASE}/scripts/"
                                + urllib.parse.quote(target))
            else:
                unresolved.add(url)
    stats["urls_unresolved"] = len(unresolved)
    for u in sorted(unresolved):
        print(f"WARNING: script URL not mirrored, kept original: {u}",
              file=sys.stderr)
    # -- fmz200 rewrite.snippet split by app --
    all_mitm: set = set()
    if "fmz200/rewrite.snippet" in all_texts:
        sections, _pre = split_qx_by_app(all_texts["fmz200/rewrite.snippet"])
        for app, lines in sections.items():
            if not lines:
                continue  # zero-rule app; do not ship an empty snippet
            body = "\n".join(lines)
            body, n = rewrite_script_urls(body, url_map)
            stats["urls_rewritten"] += n
            hosts = extract_mitm_hostnames(body)
            all_mitm |= hosts
            fname = safe_filename(app, ".snippet")
            header = [
                f"# {app} (rewrite, split from fmz200/wool_scripts "
                "QuantumultX/rewrite/rewrite.snippet)",
                "# Source: https://github.com/fmz200/wool_scripts",
                "# Generated by tools/generate.py; do not edit by hand.",
            ]
            text = "\n".join(header) + "\n" + body
            text = _ensure_mitm_section(text, hosts)
            dest = rw_dir / fname
            _write_if_changed(dest, text)
        stats["fmz200_apps"] = len(sections)
    # -- fmz200 single snippets --
    for name in ("cleanup.snippet", "cookies.snippet", "weibo.snippet",
                 "XWebAds.snippet"):
        key = f"fmz200/{name}"
        if key not in all_texts:
            continue
        body, n = rewrite_script_urls(all_texts[key], url_map)
        stats["urls_rewritten"] += n
        hosts = extract_mitm_hostnames(body)
        all_mitm |= hosts
        header = [
            f"# {name} (fmz200/wool_scripts QuantumultX/rewrite/{name})",
            "# Source: https://github.com/fmz200/wool_scripts",
            "# Generated by tools/generate.py; do not edit by hand.",
        ]
        text = "\n".join(header) + "\n" + body
        text = _ensure_mitm_section(text, hosts)
        _write_if_changed(rw_dir / name, text)
    # -- ddgksf2013 per-app confs --
    for key, text in sorted(all_texts.items()):
        if not key.startswith("ddgksf2013/"):
            continue
        body, n = rewrite_script_urls(text, url_map)
        stats["urls_rewritten"] += n
        hosts = extract_mitm_hostnames(body)
        all_mitm |= hosts
        base = Path(key).name
        app = base[:-5] if base.endswith(".conf") else base
        # Keep both authors' files when names collide: ddgksf2013's
        # file gets a -ddgksf2013 suffix if fmz200 already produced
        # the same app filename.
        fname = safe_filename(app, ".conf")
        header = [
            f"# {app} (ddgksf2013/Rewrite {key[len('ddgksf2013/'):]} )",
            "# Source: https://github.com/ddgksf2013/Rewrite",
            "# Generated by tools/generate.py; do not edit by hand.",
        ]
        text_out = "\n".join(header) + "\n" + body
        text_out = _ensure_mitm_section(text_out, hosts)
        _write_if_changed(rw_dir / fname, text_out)
        stats["ddgksf2013_files"] += 1
    # -- ZenmoFeiShi per-app snippets (auto-discovered) --
    for key, text in sorted(all_texts.items()):
        if not key.startswith("zenmo/"):
            continue
        body, n = rewrite_script_urls(text, url_map)
        stats["urls_rewritten"] += n
        hosts = extract_mitm_hostnames(body)
        all_mitm |= hosts
        stem = Path(key).stem
        header = [
            f"# {stem} (ZenmoFeiShi/Qx {Path(key).name})",
            "# Source: https://github.com/ZenmoFeiShi/Qx",
            "# Author: ZenmoFeiShi (怎么肥事)",
            "# Generated by tools/generate.py; do not edit by hand.",
        ]
        text_out = "\n".join(header) + "\n" + body
        text_out = _ensure_mitm_section(text_out, hosts)
        _write_if_changed(rw_dir / f"{stem}-ZenmoFeiShi.snippet", text_out)
        stats["zenmo_files"] = stats.get("zenmo_files", 0) + 1
    # -- xingjiu29 modules (upstream originals, auto-discovered) --
    # QX snippets land flat as <app>-xingjiu29.snippet (华住会
    # keeps its established plain name); Loon/Surge native
    # modules land as <app>-xingjiu29.lpx/.sgmodule variants
    # under rewrite/<client>/. Script URLs point at our
    # scripts/ mirror when mirrored. Stale -xingjiu29 outputs
    # (repo removed/renamed upstream) are pruned when discovery
    # succeeded.
    if xj_modules:
        for stale in rw_dir.glob("*-xingjiu29.snippet"):
            stale.unlink()
        for client in ("Loon", "Surge"):
            cdir = rw_dir / client
            if cdir.is_dir():
                for stale in cdir.glob("*-xingjiu29.*"):
                    stale.unlink()
    for mod in xj_modules:
        body = all_texts[mod["key"]]
        # Native modules: rewrite mirrored script URLs in place
        # (script-path= form); QX snippets use the action form.
        for orig, ours in url_map.items():
            if orig in body:
                body = body.replace(orig, ours)
                stats["urls_rewritten"] += 1
        body, n = rewrite_script_urls(body, url_map)
        stats["urls_rewritten"] += n
        if mod["app"] == "华住会" and mod["platform"] == "QuantumultX":
            # Keep fmz200's supplementary reject rules (appapi
            # splash, upgrade check, search banner) that the
            # script version does not cover.
            fmz_hz = []
            if "fmz200/rewrite.snippet" in all_texts:
                sections, _pre = split_qx_by_app(
                    all_texts["fmz200/rewrite.snippet"])
                fmz_hz = sections.get("华住会", [])
            if fmz_hz:
                body = (body.rstrip("\n") + "\n\n"
                        "# fmz200 补充拦截 (wool_scripts)\n"
                        + "\n".join(fmz_hz) + "\n")
        hosts = extract_mitm_hostnames(body)
        all_mitm |= hosts
        app, repo = mod["app"], mod["repo"]
        if mod["platform"] == "QuantumultX":
            header = [
                f"# {app} (xingjiu29/{repo} {mod['path'].name})",
                f"# Source: https://github.com/xingjiu29/{repo}",
                "# Author: 杏九",
                "# Generated by tools/generate.py; do not edit "
                "by hand.",
            ]
            text_out = "\n".join(header) + "\n" + body
            text_out = _ensure_mitm_section(text_out, hosts)
            fname = ("华住会.snippet" if app == "华住会"
                     else f"{app}-xingjiu29.snippet")
            _write_if_changed(rw_dir / fname, text_out)
        else:
            ext = ".lpx" if mod["platform"] == "Loon" else ".sgmodule"
            header = (f"# {app} ({mod['platform']}, upstream-native "
                      f"xingjiu29/{repo})\n")
            dest = rw_dir / mod["platform"] / f"{app}-xingjiu29{ext}"
            _write_if_changed(dest, header + body)
        stats["xingjiu29_files"] = stats.get("xingjiu29_files", 0) + 1
    # Remove stale -ddgksf2013 duplicates from the old collision
    # logic (plain .conf is the single canonical copy now).
    for stale in rw_dir.glob("*-ddgksf2013.conf"):
        stale.unlink()
    # -- nekosayax Tieba/Douyu (native originals + QX adaptation) --
    _supp = {}
    if "fmz200/rewrite.snippet" in all_texts:
        _secs, _ = split_qx_by_app(all_texts["fmz200/rewrite.snippet"])
        for _app in ("百度贴吧", "斗鱼直播"):
            _supp[_app] = [ln for ln in _secs.get(_app, [])
                           if "reject" in ln]
    stats["nekosayax_files"] = build_nekosayax(
        root, upstream_dir, _supp)
    for _app in ("百度贴吧", "斗鱼直播"):
        _p = rw_dir / f"{_app}-nekosayax.snippet"
        if _p.is_file():
            all_mitm |= extract_mitm_hostnames(
                _p.read_text(encoding="utf-8", errors="replace"))
    # -- master MITM list --
    stats["mitm_hostnames"] = len(all_mitm)
    if all_mitm:
        lines = [
            "# MITM hostnames for the whole repo (all rewrite snippets)",
            "# Subscribe the [mitm] section of each snippet, or use this",
            "# list to check what needs decrypting. Installing the QX",
            "# certificate and turning on the MITM switch on the phone",
            "# is a one-time manual step (see README).",
            "# Generated by tools/generate.py; do not edit by hand.",
            "",
        ]
        for h in sorted(all_mitm):
            lines.append(h)
        _write_if_changed(rw_dir / "mitm.list", "\n".join(lines) + "\n")
    update_freshness(root)
    print(f"rewrite: {stats['fmz200_apps']} fmz200 apps, "
          f"{stats['ddgksf2013_files']} ddgksf2013 files, "
          f"{stats['urls_rewritten']} script URLs rewritten, "
          f"{stats['mitm_hostnames']} MITM hostnames")
    return stats


def _script_in_upstream(upstream_dir: Path, rel: str) -> bool:
    """True when a scripts/ relpath exists in an upstream tree (so
    build_scripts will mirror it)."""
    if rel.startswith("fmz200/"):
        return (upstream_dir / "fmz200" / rel[len("fmz200/"):]).is_file()
    if rel.startswith("ddgksf2013/Scripts/"):
        return (upstream_dir / "ddgksf2013-Scripts"
                / rel[len("ddgksf2013/Scripts/"):]).is_file()
    if rel.startswith("third-party/ZenmoFeiShi/Qx/"):
        return (upstream_dir / "zenmo"
                / rel[len("third-party/ZenmoFeiShi/Qx/"):]).is_file()
    if rel.startswith("third-party/xingjiu29/"):
        return (upstream_dir / "xingjiu29"
                / rel[len("third-party/xingjiu29/"):]).is_file()
    if rel.startswith("third-party/"):
        return (upstream_dir / rel).is_file()
    return False


def _ensure_mitm_section(text: str, hosts: set) -> str:
    """Ensure the text ends with a [mitm] section listing `hosts`
    (merged with any [mitm] section already present)."""
    existing = extract_mitm_hostnames(text)
    merged = sorted(set(existing) | set(hosts))
    # Remove any existing [mitm] section and any bare `hostname =`
    # lines (upstream QX snippets often end with one instead of a
    # [mitm] section; extract_mitm_hostnames already merged those
    # hosts in, so keeping the line would duplicate it), then
    # append the merged section.
    lines = text.splitlines()
    out: list = []
    skipping = False
    for line in lines:
        s = line.strip()
        if s.lower().startswith("[mitm]"):
            skipping = True
            continue
        if skipping and s.startswith("[") and s.endswith("]"):
            skipping = False
        if skipping:
            continue
        if re.match(r"hostname\s*=", s, re.IGNORECASE):
            continue
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    if merged:
        out.append("")
        out.append("[mitm]")
        # One hostname line only: repeated `hostname =` keys are
        # not merged by QX, so wrapping the list over several
        # lines would silently drop all but one chunk.
        out.append("hostname = " + ", ".join(merged))
    return "\n".join(out) + "\n"


def parse_update_date(text: str) -> str:
    """#!update / #!date stamp from a snippet header, ISO date or ''."""
    m = re.search(r"^#!?(?:update|date)\s*[=:]\s*(\d{4})[-.](\d{1,2})"
                  r"[-.](\d{1,2})", text[:2000], re.M | re.I)
    if not m:
        return ""
    y, mo, d = (int(x) for x in m.groups())
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def update_freshness(root: Path) -> dict:
    """Maintain tools/freshness.json: rewrite file -> last-changed
    date. A file whose content hash changed since the last run is
    stamped today; unchanged files keep their date; new files use
    their #!update stamp when present, else today. The site uses
    these dates to show only the newest same-app variant across
    upstreams (an upstream that updates faster wins the card)."""
    path = root / "tools" / "freshness.json"
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    out = {}
    rw = root / "rewrite"
    if rw.is_dir():
        for f in sorted(rw.iterdir()):
            if not f.is_file() or f.suffix not in (".snippet", ".conf"):
                continue
            data = f.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            rel = f.relative_to(root).as_posix()
            prev = old.get(rel) or {}
            if prev.get("sha256") == digest and prev.get("date"):
                date = prev["date"]
            elif prev:
                date = today
            else:
                date = parse_update_date(
                    data.decode("utf-8", errors="replace")) or today
            out[rel] = {"sha256": digest, "date": date}
    text = json.dumps(out, ensure_ascii=False, indent=1,
                      sort_keys=True) + "\n"
    _write_if_changed(path, text)
    return out


def _write_if_changed(dest: Path, text: str) -> bool:
    """Write text to dest only when it differs. Returns True if the
    file was written."""
    if dest.exists() and dest.read_text(encoding="utf-8",
                                        errors="replace") == text:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return True


# ---------------------------------------------------------------------------
# Scripts: mirror JS scripts into scripts/
# ---------------------------------------------------------------------------

def build_scripts(root: Path, upstream_dir: Path,
                  skip_upstream: bool) -> dict:
    """Mirror the JS scripts the rewrite rules reference into
    scripts/, laid out flat by app (no author directories):

      scripts/<app>/<script>.js   app directory kept when present
      scripts/<script>.js         single-file scripts at the top

    The source of each script is recorded in its header comment
    (// Source: <upstream URL>). Same-named scripts from different
    sources are disambiguated with a source suffix
    (555Ad.js / 555Ad-ddgksf2013.js); identical copies collapse to
    one file. The identity -> published-path mapping is written to
    tools/script-map.json so build_rewrite can point rewrite rules
    at the right file. Files containing a hardcoded secret are
    EXCLUDED (never mirrored) and the rewrite URL is left pointing
    at the original. Returns stats."""
    stats = {"fmz200": 0, "ddgksf2013": 0, "third_party": 0,
             "excluded_secrets": 0, "failed": 0}
    if skip_upstream:
        return stats
    sc_dir = root / "scripts"
    sc_dir.mkdir(parents=True, exist_ok=True)
    entries: list = []  # (identity, raw data, stats label)

    def collect_tree(src: Path, identity_prefix: str, label: str) -> None:
        if not src.is_dir():
            return
        for p in sorted(src.rglob("*")):
            if not p.is_file():
                continue
            if p.suffix.lower() not in (".js", ".json"):
                continue
            rel = p.relative_to(src).as_posix()
            data = p.read_bytes()
            if looks_like_secret(data):
                print(f"WARNING: excluded (hardcoded secret): "
                      f"{identity_prefix}/{rel}", file=sys.stderr)
                stats["excluded_secrets"] += 1
                continue
            entries.append((f"{identity_prefix}/{rel}", data, label))

    fmz = upstream_dir / "fmz200"
    if fmz.is_dir():
        collect_tree(fmz / "Scripts", "fmz200/Scripts", "fmz200")
        collect_tree(fmz / "QuantumultX" / "scripts",
                     "fmz200/QuantumultX/scripts", "fmz200")
    ddg = upstream_dir / "ddgksf2013-Scripts"
    if ddg.is_dir():
        collect_tree(ddg, "ddgksf2013/Scripts", "ddgksf2013")
    # ZenmoFeiShi scripts referenced by the discovered snippets:
    # mirror from the local clone (no per-file fetch).
    zen = upstream_dir / "zenmo"
    if zen.is_dir():
        for name in zenmo_snippets(zen):
            p = zen / name
            if not p.is_file():
                continue
            for url in collect_script_urls(p.read_text(
                    encoding="utf-8", errors="replace")):
                rel = script_url_to_relpath(url)
                if not rel or not rel.startswith(
                        "third-party/ZenmoFeiShi/Qx/"):
                    continue
                src = zen / rel[len("third-party/ZenmoFeiShi/Qx/"):]
                if src.is_file() and not any(
                        e[0] == rel for e in entries):
                    data = src.read_bytes()
                    if looks_like_secret(data):
                        stats["excluded_secrets"] += 1
                        continue
                    entries.append((rel, data, "third_party"))
    # xingjiu29 scripts: mirror every JS in his per-app repos
    # (QX / Surge / Loon variants alike) so module script URLs
    # can point at our scripts/ mirror.
    xj_dir = upstream_dir / "xingjiu29"
    if xj_dir.is_dir():
        for repo_dir in sorted(xj_dir.iterdir()):
            if repo_dir.is_dir() and not repo_dir.name.startswith("."):
                collect_tree(
                    repo_dir,
                    f"third-party/xingjiu29/{repo_dir.name}",
                    "third_party")
    # Third-party scripts referenced by the rewrite rules: collect the
    # script URLs from the UPSTREAM rewrite sources (not from the
    # already-built rewrite/ output, which is empty on a first run)
    # and fetch each one that is not already mirrored.
    urls: set = set()
    _rw_sources: list = []
    _fmz_rw = upstream_dir / "fmz200" / "QuantumultX" / "rewrite"
    if _fmz_rw.is_dir():
        _rw_sources += sorted(_fmz_rw.glob("*.snippet"))
    _ddg_rw = upstream_dir / "ddgksf2013-Rewrite"
    if _ddg_rw.is_dir():
        for _sub in ("AdBlock", "Function", "Html"):
            _d = _ddg_rw / _sub
            if _d.is_dir():
                _rw_sources += sorted(_d.glob("*.conf"))
    for _p in _rw_sources:
        try:
            urls |= collect_script_urls(
                _p.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    old_map = load_script_map(root)
    for url in sorted(urls):
        rel = script_url_to_relpath(url)
        if rel is None or not rel.startswith("third-party/"):
            continue
        existing = old_map.get(rel)
        if existing and (sc_dir / existing).is_file():
            data = strip_source_header((sc_dir / existing).read_bytes())
            entries.append((rel, data, "third_party"))
            continue
        data = fetch_bytes(url)
        if data is None:
            stats["failed"] += 1
            continue
        if looks_like_secret(data):
            print(f"WARNING: excluded (hardcoded secret): {rel}",
                  file=sys.stderr)
            stats["excluded_secrets"] += 1
            continue
        entries.append((rel, data, "third_party"))
    if not entries:
        print("WARNING: no script sources available; keeping previous "
              "scripts/ output", file=sys.stderr)
        return stats
    # Resolve published paths. Entries arrive in source priority
    # order (fmz200, ddgksf2013, third-party), so the first source
    # keeps the clean name and later same-named scripts get a
    # source suffix; byte-identical copies share one file.
    used: dict = {}
    script_map: dict = {}
    for identity, data, label in entries:
        base = script_identity_to_target(identity)
        target = base
        if target in used and used[target] != data:
            stem, dot, ext = base.rpartition(".")
            tag = script_owner_tag(identity)
            target = f"{stem}-{tag}.{ext}" if dot else f"{base}-{tag}"
            n = 2
            while target in used and used[target] != data:
                target = (f"{stem}-{tag}-{n}.{ext}" if dot
                          else f"{base}-{tag}-{n}")
                n += 1
        used[target] = data
        script_map[identity] = target
        stats[label] += 1
        dest = sc_dir / target
        out = add_source_header(data, identity)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or dest.read_bytes() != out:
            dest.write_bytes(out)
    # Remove the legacy by-author layout if it is still present.
    for legacy in ("fmz200", "ddgksf2013", "third-party"):
        legacy_dir = sc_dir / legacy
        if legacy_dir.is_dir():
            shutil.rmtree(legacy_dir)
    map_path = root / "tools" / "script-map.json"
    map_path.parent.mkdir(parents=True, exist_ok=True)
    _write_if_changed(
        map_path,
        json.dumps(script_map, ensure_ascii=False, indent=1,
                   sort_keys=True) + "\n")
    # README for scripts/
    readme = [
        "# scripts/",
        "",
        "JS scripts referenced by the rewrite rules, mirrored here so",
        "the rewrite rules point at this repo. Laid out flat by app;",
        "each file's header comment records its upstream source.",
        "Same-named scripts from different sources carry a source",
        "suffix (e.g. `555Ad.js` / `555Ad-ddgksf2013.js`); the full",
        "mapping is in `tools/script-map.json`. Files containing a",
        "hardcoded secret are excluded (see tools/generate.py",
        "`looks_like_secret`); rewrite rules that point at an",
        "excluded script keep their original URL.",
        "",
        "Subscribe a script with this repo's raw address, e.g.:",
        "",
        "    https://raw.githubusercontent.com/mingforge/ios-rules/main/"
        "scripts/cnftp.js",
        "",
    ]
    _write_if_changed(sc_dir / "README.md", "\n".join(readme))
    print(f"scripts: fmz200={stats['fmz200']} "
          f"ddgksf2013={stats['ddgksf2013']} "
          f"third-party={stats['third_party']} "
          f"excluded-secrets={stats['excluded_secrets']} "
          f"failed={stats['failed']}")
    return stats


# ---------------------------------------------------------------------------
# Filter: ad-blocking lists (QX format)
# ---------------------------------------------------------------------------

def parse_filter_line(line: str) -> Rule | None:
    """Parse one QX filter-list line. Like parse_qx_line, but also
    accepts Surge-style `DOMAIN,x` (mapped to HOST) since some
    upstream lists mix the two."""
    line = line.strip()
    if not line or line.startswith("#") or line.startswith("//"):
        return None
    if line.startswith(";"):
        return None  # disabled by the author
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        return None
    kind = parts[0].upper()
    if kind == "DOMAIN":
        kind = "HOST"
    mapping = {
        "HOST": "DOMAIN",
        "HOST-SUFFIX": "DOMAIN-SUFFIX",
        "HOST-KEYWORD": "DOMAIN-KEYWORD",
        "HOST-WILDCARD": "DOMAIN-WILDCARD",
        "IP-CIDR": "IP-CIDR",
        "IP6-CIDR": "IP-CIDR6",
        "URL-REGEX": "URL-REGEX",
        "USER-AGENT": "USER-AGENT",
    }
    canon = mapping.get(kind)
    if canon is None:
        return None
    value = parts[1]
    if not value:
        return None
    action = parts[2] if len(parts) > 2 else ""
    if action.lower() in ("reject", "reject-200", "reject-img",
                          "reject-dict", "reject-array",
                          "direct", "proxy"):
        action = action.lower()
    if action.lower() == "no-resolve":
        # Surge's 4th parameter leaked into the policy slot upstream;
        # these are reject rules (see Emby/WeChat lists).
        action = "reject"
    return Rule(canon, value, action)


def qx_filter_line(rule: Rule) -> str | None:
    """Render a canonical rule as a QX filter line (host/host-suffix/
    host-keyword/host-wildcard + reject family). Returns None when the
    kind has no QX filter form. URL-REGEX is a REWRITE type in QX,
    not a filter type, so it is dropped here (never emitted into
    filter lists)."""
    if rule.kind == "URL-REGEX":
        return None
    text = emit(rule, "QuantumultX", "reject")
    return text


def render_filter_rules(rules: set, header: list) -> str:
    """Render a sorted, deterministic QX filter list (filter lists
    only: URL-REGEX is dropped, see qx_filter_line). Kinds are
    lowercase (host-suffix, host, ...) to match the upstream QX
    filter convention (fmz200 / ddgksf2013); the reject action is
    lowercase too."""
    lines = list(header)
    emitted = set()
    for rule in sorted(rules):
        text = qx_filter_line(rule)
        if text is None or text in emitted:
            continue
        # Lowercase the kind prefix (HOST-SUFFIX -> host-suffix).
        kind, _, rest = text.partition(",")
        text = kind.lower() + "," + rest
        if text in emitted:
            continue
        emitted.add(text)
        lines.append(text)
    return "\n".join(lines) + "\n"


def build_filter(root: Path, upstream_dir: Path,
                 skip_upstream: bool, ad_rules: set,
                 ad_counts: dict) -> dict:
    """Build filter/ (QX ad-blocking).

    Classification (automatic, no hand sorting):
    - Per-app lists: fmz200's filter.list is already split by app
      (`# > AppName`, 262 apps) -- the generator only keeps that
      classification by splitting it into filter/<App>.list.
      ddgksf2013/Filter is already one file per app -- taken as-is.
    - Generic master list: anti-AD / ACL4SSR / AdRules are generic
      ad-domain lists (not per-app, different formats). They are
      converted to QX format and merged (deduped) into
      filter/adblock.list, together with every per-app rule, so one
      subscription covers everything.

    Returns stats. Never deletes output on upstream failure."""
    stats = {"fmz200_apps": 0, "fmz200_files": 0, "ddgksf2013_files": 0,
             "per_app_rules": 0, "adblock_rules": 0,
             "name_map": {}}
    fdir = root / "filter"
    fdir.mkdir(parents=True, exist_ok=True)
    # The master ad-block list contains ONLY reject-action rules
    # (true ad-blocking). Per-app lists that carry a routing policy
    # action (e.g. ByteDance, direct, PROXY) are routing lists, not
    # ad-blocking: they are written to their per-app file with the
    # author's original action preserved, but they are NOT merged
    # into adblock.list (merging them there would reject service
    # domains and break the apps).
    master: set = set(ad_rules)  # generic ad rules (already canonical)
    reject_actions = {"reject", "reject-200", "reject-img",
                      "reject-dict", "reject-array"}
    if skip_upstream:
        return stats
    fmz_filter = upstream_dir / "fmz200" / "QuantumultX" / "filter"
    ddg_filter = upstream_dir / "ddgksf2013-Filter"
    # -- fmz200 filter.list split by app --
    per_app: dict = {}  # filename -> (display_name, set[Rule], sources)
    _per_app_ci: dict = {}  # lower(filename) -> filename (case merge)

    def _ci_fname(fname: str) -> str:
        return _per_app_ci.setdefault(fname.lower(), fname)
    if fmz_filter.is_dir():
        p = fmz_filter / "filter.list"
        if p.is_file():
            text = p.read_text(encoding="utf-8", errors="replace")
            sections, _pre = split_qx_by_app(text)
            for app, lines in sections.items():
                rules = set()
                for line in lines:
                    r = parse_filter_line(line)
                    if r is not None:
                        rules.add(r)
                if not rules:
                    continue
                fname = _ci_fname(safe_filename(app, ".list"))
                # Collision: two app names sanitising to one file.
                base = fname
                n = 2
                while fname in per_app and per_app[fname][0] != app:
                    fname = base[:-5] + f"-{n}.list"
                    n += 1
                if fname in per_app:
                    per_app[fname][1].update(rules)
                else:
                    per_app[fname] = (app, rules,
                                      ["fmz200/wool_scripts filter.list"])
                stats["name_map"][app] = fname
                master |= {r for r in rules
                           if r.action.lower() in reject_actions}
            stats["fmz200_apps"] = len(sections)
        # fmz200 per-app filter lists (already one file per app).
        for p in sorted(fmz_filter.glob("*.list")):
            if p.name == "filter.list":
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            rules = parse_text(text, parse_filter_line)
            if not rules:
                continue
            fname = _ci_fname(p.name)
            if fname in per_app:
                per_app[fname][1].update(rules)
                per_app[fname][2].append(
                    f"fmz200/wool_scripts filter/{p.name}")
            else:
                per_app[fname] = (p.stem, rules,
                                  [f"fmz200/wool_scripts filter/{p.name}"])
            stats["name_map"].setdefault(p.stem, fname)
            master |= {r for r in rules
                       if r.action.lower() in reject_actions}
            stats["fmz200_files"] += 1
    # -- ddgksf2013 Filter (already one file per app) --
    if ddg_filter.is_dir():
        for p in sorted(ddg_filter.glob("*.list")):
            text = p.read_text(encoding="utf-8", errors="replace")
            rules = parse_text(text, parse_filter_line)
            if not rules:
                continue
            fname = _ci_fname(p.name)
            if fname in per_app:
                per_app[fname][1].update(rules)
                per_app[fname][2].append(
                    f"ddgksf2013/Filter/{p.name}")
            else:
                per_app[fname] = (p.stem, rules,
                                  [f"ddgksf2013/Filter/{p.name}"])
            stats["name_map"].setdefault(p.stem, fname)
            master |= {r for r in rules
                       if r.action.lower() in reject_actions}
            stats["ddgksf2013_files"] += 1
    if not per_app and not master:
        print("WARNING: no filter sources available; keeping previous "
              "filter/ output", file=sys.stderr)
        return stats
    # -- write per-app files --
    for fname in sorted(per_app):
        app, rules, sources = per_app[fname]
        header = [
            f"# {app} (ad-blocking, QX format)",
            "# Sources: " + "; ".join(sorted(set(sources))),
            "# Generated by tools/generate.py; do not edit by hand.",
        ]
        text = render_filter_rules(rules, header)
        _write_if_changed(fdir / fname, text)
        stats["per_app_rules"] += len(rules)
    # -- write the merged master list --
    header = [
        "# adblock (merged ad-blocking rules, QX format)",
        "# Sources: fmz200/wool_scripts filter.list (per-app) + "
        "ddgksf2013/Filter + anti-AD + ACL4SSR + Cats-Team/AdRules",
        "# (see filter/MANIFEST.md). Generated by tools/generate.py;",
        "# do not edit by hand.",
    ]
    text = render_filter_rules(master, header)
    _write_if_changed(fdir / "adblock.list", text)
    stats["adblock_rules"] = len(master)
    print(f"filter: {stats['fmz200_apps']} fmz200 apps, "
          f"{stats['fmz200_files']} fmz200 files, "
          f"{stats['ddgksf2013_files']} ddgksf2013 files, "
          f"{len(per_app)} per-app lists, "
          f"{stats['adblock_rules']} rules in adblock.list")
    return stats


# ---------------------------------------------------------------------------
# Custom rules (never overwritten by upstream)
# ---------------------------------------------------------------------------

def load_custom(root: Path) -> dict:
    """Read custom/*.list (and custom/*.txt) verbatim. Returns a dict of
    filename -> list of raw lines (comments and blanks kept). These are
    merged into the output as-is and are never overwritten by upstream."""
    custom_dir = root / "custom"
    out: dict = {}
    if not custom_dir.is_dir():
        return out
    for path in sorted(custom_dir.iterdir()):
        if path.is_file() and path.suffix.lower() in (".list", ".txt"):
            out[path.name] = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return out


# ---------------------------------------------------------------------------
# Manifests
# ---------------------------------------------------------------------------

def write_manifest(root: Path, manifest: dict) -> None:
    """Write rule/MANIFEST.md (deterministic: no wall-clock timestamp)."""
    lines = [
        "# Manifest",
        "",
        "Generated by `tools/generate.py`. Do not edit by hand; edit",
        "`custom/` or the generator instead.",
        "",
        "## Sources",
        "",
    ]
    for src in manifest.get("sources", []):
        ver = f" (version {src['version']})" if src.get("version") else ""
        rules = src.get("rules")
        files = src.get("files")
        detail = ""
        if rules is not None:
            detail = f" — {rules} rules"
        elif files is not None:
            detail = f" — {files} files"
        lines.append(f"- {src['name']}{ver}: {src['url']}{detail}")
    lines += [
        "- v2fly/domain-list-community + ddranic/ios-proxy-rules: "
        "freshness merge (see below)",
        "- ACL4SSR/ACL4SSR, LM-Firefly/Rules, Semporia/Quantumult-X, "
        "QuixoticHeart/rule-set, VPSDance/ai-proxy-rules, "
        "jinxinkai/clash-ai-rules, fmz200 AI list, Jard1n/VPN_Tool: "
        "single-service refinement overlay (AUTO-MERGED)",
        "- ZenmoFeiShi/Qx, xingjiu29 (杏九), nekosayax (贴吧/斗鱼): "
        "ad-purification "
        "upstreams, auto-discovered daily, newest wins per app",
        "- Full credits: see README.md",
    ]
    if manifest.get("freshness"):
        fr = manifest["freshness"]
        lines += [
            "",
            "## Freshness (v2fly / ddranic)",
            "",
            f"- matched bm7 services: {fr.get('matched_services', 0)}",
            f"- new domains merged: {fr.get('new_domains_total', 0)}",
            f"- Extra-layer services from v2fly: "
            f"{fr.get('new_services', 0)} "
            f"({fr.get('new_service_domains', 0)} domains, QX policy "
            f"Proxy, under rule/Extra/<Platform>/<Bucket>/)",
            "",
            "New domains use the service file's own policy (QX action).",
            "Services v2fly has but bm7 did not live in the Extra",
            "layer (rule/Extra/), so the flat main directories stay",
            "at bm7 scale and GitHub lists them without truncation.",
            "QX policy there defaults to `Proxy`.",
        ]
    lines += ["", "## Files", ""]
    for path in sorted(manifest.get("files", {})):
        lines.append(f"- `{path}`: {manifest['files'][path]} rules")
    lines.append("")
    dest = root / "rule" / "MANIFEST.md"
    text = "\n".join(lines)
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        dest.write_text(text, encoding="utf-8")


def write_filter_manifest(root: Path, stats: dict) -> None:
    """Write filter/MANIFEST.md (deterministic)."""
    lines = [
        "# Filter manifest",
        "",
        "Generated by `tools/generate.py`. Do not edit by hand.",
        "",
        "## Classification",
        "",
        "- Per-app lists: fmz200's filter.list is already split by app",
        "  (`# > AppName`, 262 apps) and ddgksf2013/Filter is already",
        "  one file per app. The generator only keeps that",
        "  classification (it splits / takes them as-is).",
        "- Generic master list `adblock.list`: anti-AD, ACL4SSR and",
        "  AdRules are generic ad-domain lists (not per-app, different",
        "  formats). They are converted to QX format and merged",
        "  (deduped) into `adblock.list`, together with every per-app",
        "  rule, so one subscription covers everything.",
        "",
        "## Counts",
        "",
        f"- fmz200 apps split: {stats.get('fmz200_apps', 0)}",
        f"- fmz200 per-app files: {stats.get('fmz200_files', 0)}",
        f"- ddgksf2013 per-app files: {stats.get('ddgksf2013_files', 0)}",
        f"- rules in per-app lists: {stats.get('per_app_rules', 0)}",
        f"- rules in adblock.list: {stats.get('adblock_rules', 0)}",
        "",
        "## App name -> filename",
        "",
    ]
    for app in sorted(stats.get("name_map", {})):
        lines.append(f"- {app} -> `{stats['name_map'][app]}`")
    lines.append("")
    dest = root / "filter" / "MANIFEST.md"
    text = "\n".join(lines)
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        dest.write_text(text, encoding="utf-8")


def write_rewrite_manifest(root: Path, stats: dict) -> None:
    """Write rewrite/MANIFEST.md (deterministic)."""
    lines = [
        "# Rewrite manifest",
        "",
        "Generated by `tools/generate.py`. Do not edit by hand.",
        "",
        "## Sources",
        "",
        "- fmz200/wool_scripts QuantumultX/rewrite/ (rewrite.snippet,",
        "  cleanup/cookies/weibo/XWebAds snippets)",
        "- ddgksf2013/Rewrite (AdBlock / Function / Html .conf files)",
        "",
        "## Counts",
        "",
        f"- fmz200 apps split: {stats.get('fmz200_apps', 0)}",
        f"- ddgksf2013 files: {stats.get('ddgksf2013_files', 0)}",
        f"- script URLs rewritten to this repo: "
        f"{stats.get('urls_rewritten', 0)}",
        f"- script URLs left original (not mirrored): "
        f"{stats.get('urls_unresolved', 0)}",
        f"- MITM hostnames (see rewrite/mitm.list): "
        f"{stats.get('mitm_hostnames', 0)}",
        "",
        "## MITM",
        "",
        "Snippets with URL rules carry a `[mitm]` section with the",
        "hostnames they need (collected from URL patterns, merged",
        "with any",
        "upstream `[mitm]` it had). `rewrite/mitm.list` aggregates",
        "all of them. Installing the QX certificate and turning on",
        "the MITM switch on the phone is a one-time manual step;",
        "the rules only supply the hostnames.",
        "",
    ]
    dest = root / "rewrite" / "MANIFEST.md"
    text = "\n".join(lines)
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        dest.write_text(text, encoding="utf-8")



def _derived_render(platform: str, name: str, rules: list) -> str:
    """Render canonical rules for a derived platform. `rules` is a
    sorted list of (kind, value). Kinds a platform cannot express
    are dropped (counted in the header, never silently mangled)."""
    by = {}
    for kind, value in rules:
        by.setdefault(kind, []).append(value)
    total = len(rules)
    if platform in ("Mihomo", "Stash"):
        keep = DERIVED_KEEP[platform]
        lines = [f"# NAME: {name}",
                 "# Generated by tools/generate.py from the Surge "
                 "service file; do not edit by hand.",
                 f"# TOTAL: {sum(len(by.get(k, [])) for k in keep)}",
                 "payload:"]
        for kind in keep:
            for v in by.get(kind, []):
                lines.append(f"  - {kind},{v}")
        return "\n".join(lines) + "\n"
    if platform == "Surfboard":
        keep = DERIVED_KEEP[platform]
        lines = [f"# NAME: {name}",
                 "# Surfboard RULE-SET (Surge syntax, no policy "
                 "column). Generated by tools/generate.py; do not "
                 "edit by hand.",
                 f"# TOTAL: {sum(len(by.get(k, [])) for k in keep)}"]
        for kind in keep:
            for v in by.get(kind, []):
                extra = ",no-resolve" if kind.startswith("IP-") else ""
                lines.append(f"{kind},{v}{extra}")
        return "\n".join(lines) + "\n"
    if platform == "SingBox":
        import json as _json
        import re as _re
        obj = {}
        if by.get("DOMAIN"):
            obj["domain"] = by["DOMAIN"]
        if by.get("DOMAIN-SUFFIX"):
            obj["domain_suffix"] = by["DOMAIN-SUFFIX"]
        if by.get("DOMAIN-KEYWORD"):
            obj["domain_keyword"] = by["DOMAIN-KEYWORD"]
        regexes = []
        for v in by.get("DOMAIN-WILDCARD", []):
            regexes.append("^" + _re.escape(v).replace(
                r"\*", ".*").replace(r"\?", ".") + "$")
        if regexes:
            obj["domain_regex"] = regexes
        cidrs = by.get("IP-CIDR", []) + by.get("IP-CIDR6", [])
        if cidrs:
            obj["ip_cidr"] = cidrs
        doc = {"version": 2, "rules": [obj] if obj else []}
        return _json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if platform == "Egern":
        lines = [f"# NAME: {name}",
                 "# Generated by tools/generate.py from the Surge "
                 "service file; do not edit by hand.",
                 "no_resolve: true"]
        for kind, key in (("DOMAIN", "domain_set"),
                          ("DOMAIN-SUFFIX", "domain_suffix_set"),
                          ("DOMAIN-KEYWORD", "domain_keyword_set")):
            if by.get(kind):
                lines.append(f"{key}:")
                lines += [f"  - {v}" for v in by[kind]]
        cidrs = by.get("IP-CIDR", []) + by.get("IP-CIDR6", [])
        if cidrs:
            lines.append("ip_cidr_set:")
            lines += [f"  - {v}" for v in cidrs]
        return "\n".join(lines) + "\n"
    if platform == "Anywhere":
        lines = [f"name = {name}",
                 "# Anywhere .arrs; generated by tools/generate.py "
                 "from the Surge service file. Exact DOMAIN rules "
                 "become suffix rules (Anywhere has no exact form)."]
        for v in by.get("IP-CIDR", []):
            lines.append(f"0, {v}")
        for v in by.get("IP-CIDR6", []):
            lines.append(f"1, {v}")
        suffixes = sorted(set(by.get("DOMAIN-SUFFIX", []))
                          | set(by.get("DOMAIN", [])))
        for v in suffixes:
            lines.append(f"2, {v}")
        for v in by.get("DOMAIN-KEYWORD", []):
            lines.append(f"3, {v}")
        for v in by.get("PROCESS-NAME", []):
            lines.append(f"4, {v}")
        return "\n".join(lines) + "\n"
    raise ValueError(platform)


_DOMAIN_RULE_RE = re.compile(
    r"^(host|host-suffix|host-keyword|ip-cidr|ip6-cidr)\s*,\s*([^,]+)",
    re.IGNORECASE)


def _domain_rule_key(line: str) -> tuple | None:
    m = _DOMAIN_RULE_RE.match(line.strip())
    if not m:
        return None
    return (m.group(1).lower(), m.group(2).strip().lower())


def merge_snippet_filter_pairs(root: Path) -> dict:
    """Make same-app snippet+list cards complete in the snippet.

    The site merges a same-name rewrite/<app>.snippet and
    filter/<app>.list into one card and default-copies the variant
    with more rules. When the snippet carries URL/script rules the
    list cannot express AND the list carries domain/IP rules the
    snippet lacks, neither variant is complete and the default copy
    silently drops rules. Fold the missing list rules (policy
    normalized to reject) into the snippet so it is the complete
    variant. Pairs where one side already covers the other are
    untouched. Runs after build_rewrite/build_filter and before
    convert_clients, so per-client files inherit the merge and the
    daily CI cannot overwrite it."""
    stats = {"apps": 0, "rules_added": 0}
    rw_dir, fl_dir = root / "rewrite", root / "filter"
    if not rw_dir.is_dir() or not fl_dir.is_dir():
        return stats
    for snp in sorted(rw_dir.glob("*.snippet")):
        lst = fl_dir / (snp.stem + ".list")
        if not lst.is_file():
            continue
        sn_lines = snp.read_text(encoding="utf-8",
                                 errors="replace").splitlines()
        if not any(l.strip().startswith("^") for l in sn_lines):
            continue  # no URL/script rules: list alone is complete
        have = {k for k in (_domain_rule_key(l) for l in sn_lines) if k}
        missing = []
        for line in lst.read_text(encoding="utf-8",
                                  errors="replace").splitlines():
            key = _domain_rule_key(line)
            if key and key not in have:
                have.add(key)
                missing.append(f"{key[0]}, {key[1]}, reject")
        if not missing:
            continue
        insert_at = next(
            (i for i, l in enumerate(sn_lines)
             if l.strip().startswith("^") or l.strip() == "[mitm]"),
            len(sn_lines))
        out = sn_lines[:insert_at] + missing + sn_lines[insert_at:]
        if _write_if_changed(snp, "\n".join(out) + "\n"):
            stats["apps"] += 1
            stats["rules_added"] += len(missing)
            print(f"snippet+list merge: {snp.stem} "
                  f"+{len(missing)} domain rules into snippet")
    return stats


def dedupe_domain_variants(root: Path) -> int:
    """Remove duplicate body lines from *_Domain*/*_IP* variant
    files (bm7 Alibaba/Apple/Tencent domain variants ship each
    domain several times). Order and header comments are
    preserved."""
    changed = 0
    paths = sorted(set((root / "rule").rglob("*_Domain*"))
                   | set((root / "rule").rglob("*_IP.txt"))
                   | set((root / "rule").rglob("*_IP.yaml")))
    for path in paths:
        if not path.is_file() or path.suffix not in (
                ".txt", ".list", ".yaml"):
            continue
        lines = path.read_text(encoding="utf-8",
                               errors="replace").splitlines()
        seen, out = set(), []
        for line in lines:
            s = line.strip()
            if s and not s.startswith("#"):
                if s in seen:
                    continue
                seen.add(s)
            out.append(line)
        text = "\n".join(out) + "\n"
        if _write_if_changed(path, text):
            changed += 1
    if changed:
        print(f"_Domain/_IP variants deduped: {changed} file(s)")
    return changed


def build_derived_platforms(root: Path) -> dict:
    """Generate Mihomo/Stash/Surfboard/SingBox/Egern/Anywhere service
    files from rule/Surge + rule/Extra/Surge canonical lists."""
    stats = {p: 0 for p in DERIVED_PLATFORMS}
    sources = []  # (relative dir under rule/, service name, path)
    for base in ("Surge", "Extra/Surge"):
        base_dir = root / "rule" / base
        if not base_dir.is_dir():
            continue
        for svc_dir in sorted(base_dir.rglob("*")):
            if not svc_dir.is_dir():
                continue
            main = svc_dir / (svc_dir.name + ".list")
            if main.is_file():
                rel = svc_dir.relative_to(root / "rule")
                # rel starts with Surge/ or Extra/Surge/
                parts = rel.parts
                tail = parts[2:] if parts[0] == "Extra" else parts[1:]
                sources.append((base.startswith("Extra"), tail,
                                svc_dir.name, main))
        adblock = base_dir / "AdBlock.list"
        if adblock.is_file() and base == "Surge":
            sources.append((False, (), "AdBlock", adblock))
    for extra, tail, name, main in sources:
        rules = set()
        for line in main.read_text(encoding="utf-8",
                                   errors="replace").splitlines():
            r = parse_canonical_line(line)
            if r is not None:
                rules.add((r.kind, r.value))
        if not rules:
            continue
        ordered = sorted(rules)
        for platform in DERIVED_PLATFORMS:
            if extra:
                dest_dir = (root / "rule" / "Extra" / platform).joinpath(*tail)
            else:
                dest_dir = (root / "rule" / platform).joinpath(*tail)
            dest = dest_dir / (name + DERIVED_EXT[platform])
            if not any(kind in DERIVED_KEEP[platform]
                       for kind, _ in ordered):
                # Nothing expressible: no empty file on the site
                # (and remove a stale empty one from before).
                if dest.is_file():
                    dest.unlink()
                continue
            text = _derived_render(platform, name, ordered)
            _write_if_changed(dest, text)
            stats[platform] += 1
    print("derived platforms: " + ", ".join(
        f"{p} {stats[p]}" for p in DERIVED_PLATFORMS))
    return stats


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def build(root: Path, upstream_dir: Path, skip_base: bool,
          skip_upstream: bool, skip_freshness: bool) -> dict:
    """Run the whole build. Returns a manifest dict (sources, counts).
    Never deletes output because a source failed."""
    manifest: dict = {"sources": [], "files": {}}
    rule_dir = root / "rule"
    rule_dir.mkdir(parents=True, exist_ok=True)

    # 0. Ensure the live upstreams are available (shallow clones).
    #    Missing clones are fetched (1 retry); failure is a warning.
    if not skip_upstream:
        for name in ("fmz200", "ddgksf2013-Filter", "ddgksf2013-Rewrite",
                     "ddgksf2013-Scripts", "ddgksf2013-Profile", "zenmo"):
            ensure_upstream(upstream_dir, name)
        ensure_xingjiu(upstream_dir)
        ensure_upstream(upstream_dir, "nekosayax")
        ensure_upstream(upstream_dir, "nekosayax-tiebalite")
        if not skip_freshness:
            ensure_upstream(upstream_dir, "v2fly")
            ensure_upstream(upstream_dir, "ddranic")
            for name in ("acl4ssr", "lmfirefly", "semporia",
                         "quixotic", "vpsdance", "jinxinkai",
                         "jard1n"):
                ensure_upstream(upstream_dir, name)
        # ddgksf2013's own site (a second home for his content).
        fetch_ddgksf2013_top(upstream_dir)

    # 1. Frozen base (blackmatrix7). The daily job passes --skip-base
    #    (the base is committed and never changes).
    if not skip_base:
        base_stats = sync_bm7_base(root)
        if base_stats:
            manifest["sources"].append({
                "name": "blackmatrix7/ios_rule_script (frozen base, archived 2026-10-27)",
                "url": "https://github.com/blackmatrix7/ios_rule_script",
                "files": base_stats.get("files", 0),
            })
    else:
        manifest["sources"].append({
            "name": "blackmatrix7/ios_rule_script (frozen base, archived 2026-10-27)",
            "url": "https://github.com/blackmatrix7/ios_rule_script",
            "files": 8844,
        })

    # 2. Freshness merge (v2fly + ddranic + ddgksf2013.top) into the
    #    bm7 service files. --skip-freshness only skips the v2fly /
    #    ddranic part (e.g. when those clones are unavailable); the
    #    ddgksf2013.top part still runs because it is fetched over
    #    plain HTTPS and is independent.
    if not skip_upstream:
        manifest["freshness"] = merge_freshness(
            root, upstream_dir, include_v2fly=not skip_freshness)
        manifest["sources"].append({
            "name": "ddgksf2013.top (author's own site: Ai.yaml, "
                    "Apple/Github/Spotify lists, QuantumultX.conf)",
            "url": "https://ddgksf2013.top/",
            "files": 5,
        })
        manifest["sources"].append({
            "name": "fmz200/wool_scripts (rewrite + filter, QX)",
            "url": "https://github.com/fmz200/wool_scripts",
        })
        manifest["sources"].append({
            "name": "ddgksf2013 (GitHub: Filter, Rewrite, Scripts, Profile)",
            "url": "https://github.com/ddgksf2013",
        })

    # 3. Live generic ad sources -> merged AdBlock rules (canonical).
    ad_rules: set = set()
    ad_counts: dict = {}
    if not skip_upstream:
        text = fetch_text(ANTI_AD_QUANX)
        if text is not None:
            rules = parse_text(text, parse_qx_line)
            for r in rules:
                r.action = "REJECT"
            ad_rules |= rules
            ad_counts["anti-AD"] = len(rules)
            ver = ""
            for line in text.splitlines()[:6]:
                if line.startswith("#VER="):
                    ver = line[5:].strip()
                    break
            manifest["sources"].append({
                "name": "privacy-protection-tools/anti-AD",
                "url": "https://github.com/privacy-protection-tools/anti-AD",
                "version": ver,
                "rules": len(rules),
            })
        for fname in ACL4SSR_FILES:
            text = fetch_text(ACL4SSR_BASE + fname)
            if text is None:
                continue
            rules = parse_text(text, parse_clash_line)
            for r in rules:
                r.action = "REJECT"
            ad_rules |= rules
            ad_counts[fname] = len(rules)
        if ad_counts:
            total_acl = sum(v for k, v in ad_counts.items()
                            if k.startswith("Ban"))
            manifest["sources"].append({
                "name": "ACL4SSR/ACL4SSR (Clash BanAD/BanEasyList/BanProgramAD)",
                "url": "https://github.com/ACL4SSR/ACL4SSR",
                "rules": total_acl,
            })
        text = fetch_text(ADRULES_URL)
        if text is not None:
            rules = parse_text(text, parse_abp_line)
            ad_rules |= rules
            manifest["sources"].append({
                "name": "Cats-Team/AdRules (ABP domain-only rules)",
                "url": "https://github.com/Cats-Team/AdRules",
                "rules": len(rules),
            })

    # 4. Emit the merged AdBlock list in every platform format.
    #    Only overwrite when we actually built rules; if every
    #    upstream failed, keep the previous file (never wipe output).
    if ad_rules:
        header = [
            "# AdBlock (merged ad-blocking rules)",
            "# Sources: anti-AD, ACL4SSR, Cats-Team/AdRules (see rule/MANIFEST.md)",
            "# Generated by tools/generate.py; do not edit by hand.",
        ]
        for platform in PLATFORMS:
            plat_dir = rule_dir / platform
            plat_dir.mkdir(parents=True, exist_ok=True)
            fname = "AdBlock.txt" if platform == "AdGuard" else "AdBlock.list"
            # Surge RULE-SET lines carry no policy (REJECT would be
            # an unknown parameter); QX/Loon/SR keep it.
            text = render_rules(ad_rules, platform,
                                "" if platform in ("Surge", "Clash")
                                else "REJECT", header)
            dest = plat_dir / fname
            if not dest.exists() or dest.read_text(encoding="utf-8") != text:
                dest.write_text(text, encoding="utf-8")
            count = sum(1 for line in text.splitlines()
                        if line and not line.startswith("#"))
            manifest["files"][f"rule/{platform}/{fname}"] = count
        print(f"AdBlock: {len(ad_rules)} unique rules -> {len(PLATFORMS)} platforms")
    else:
        print("WARNING: no ad rules built (all upstreams failed or skipped); "
              "keeping previous AdBlock output", file=sys.stderr)

    # 5. Custom rules: merged verbatim, never overwritten by upstream.
    custom = load_custom(root)
    for name, lines in custom.items():
        for platform in PLATFORMS:
            plat_dir = rule_dir / platform
            plat_dir.mkdir(parents=True, exist_ok=True)
            dest = plat_dir / name
            text = "\n".join(lines).rstrip("\n") + "\n"
            if not dest.exists() or dest.read_text(encoding="utf-8") != text:
                dest.write_text(text, encoding="utf-8")
        manifest["files"][f"custom/{name}"] = sum(
            1 for line in lines if line.strip() and not line.strip().startswith("#"))
    if custom:
        print(f"custom: {len(custom)} file(s) merged verbatim: {sorted(custom)}")

    # 6. Scripts first (rewrite URL rewriting needs to know which
    #    scripts exist under scripts/).
    script_stats = build_scripts(root, upstream_dir, skip_upstream)
    manifest["scripts"] = script_stats

    # 7. Rewrite (fmz200 + ddgksf2013, URL rewriting, MITM).
    rw_stats = build_rewrite(root, upstream_dir, skip_upstream)
    manifest["rewrite"] = rw_stats
    write_rewrite_manifest(root, rw_stats)

    # 8. Filter (per-app split + generic master list).
    fl_stats = build_filter(root, upstream_dir, skip_upstream,
                            ad_rules, ad_counts)
    manifest["filter"] = fl_stats
    write_filter_manifest(root, fl_stats)

    # 8b. Same-app snippet+list cards: fold list domain rules into
    #     snippets that carry URL/script rules, so the default-copy
    #     variant is complete (see merge_snippet_filter_pairs).
    manifest["snippet_filter_merge"] = merge_snippet_filter_pairs(root)

    # 9. Derived platforms (Mihomo/Stash/Surfboard/SingBox/Egern/
    #    Anywhere) from the canonical Surge files.
    dedupe_domain_variants(root)
    manifest["derived_platforms"] = build_derived_platforms(root)

    # 10. Per-client rewrite/ + filter/ files (upstream-native
    #     fmz200 split for Surge/Loon/Shadowrocket/Stash, converted
    #     elsewhere; inexpressible rules dropped + counted).
    try:
        import convert_clients
        manifest["client_convert"] = convert_clients.build(
            root, upstream_dir)
    except Exception as exc:  # never fail the daily build on this
        print(f"WARNING: convert_clients failed: {exc}",
              file=sys.stderr)

    normalize_rule_headers(root)
    manifest["icons"]=sync_icons(root)
    return manifest

ICON_MIRROR = [('QureColor-All.json', 'https://raw.githubusercontent.com/Koolson/Qure/master/Other/QureColor-All.json'), ('Quremini.json', 'https://raw.githubusercontent.com/Koolson/Qure/master/Other/Quremini.json'), ('miniColor.json', 'https://raw.githubusercontent.com/Orz-3/mini/master/miniColor.json'), ('mini.json', 'https://raw.githubusercontent.com/Orz-3/mini/master/mini.json'), ('face.json', 'https://raw.githubusercontent.com/Orz-3/face/master/face.json'), ('Semporia.json', 'https://raw.githubusercontent.com/Semporia/Hand-Painted-icon/master/Semporia.json'), ('icons-all.json', 'https://raw.githubusercontent.com/fmz200/wool_scripts/main/icons/icons-all.json'), ('Shin-icons.json', 'https://raw.githubusercontent.com/Toperlock/Quantumult/main/Shin-icons.json'), ('Wolffy-icons.json', 'https://raw.githubusercontent.com/Toperlock/Quantumult/main/Wolffy-icons.json'), ('D-icons.json', 'https://raw.githubusercontent.com/Toperlock/Quantumult/main/D-icons.json'), ('PVSZ.json', 'https://raw.githubusercontent.com/shoujiqiyuan/PVSZforQuanX/master/PVSZ.json'), ('Digimon.json', 'https://raw.githubusercontent.com/shoujiqiyuan/DigimonforQuanX/master/Digimon.json'), ('PokemonGo.json', 'https://raw.githubusercontent.com/shoujiqiyuan/PokemonGOforQuanX/master/PokemonGo.json'), ('Catcat.json', 'https://raw.githubusercontent.com/Yuanxsxs/QtumultX/master/Icon/Catcat.json'), ('ligeicon.json', 'https://raw.githubusercontent.com/lige47/QuanX-icon-rule/main/ligeicon.json'), ('zishi-cs.json', 'https://raw.githubusercontent.com/LovedGM/Quantumult-X-TuBiao/main/zishi-cs.json'), ('edc-country-icon-gallery.json', 'https://raw.githubusercontent.com/erdongchanyo/icon/main/edc-country-icon-gallery.json'), ('chxm1023-icons.json', 'https://raw.githubusercontent.com/chxm1023/Script_X/main/icon/icons.json')]

def sync_icons(root):
    """Mirror icon gallery JSONs under icons/ + aggregated catalog.
    Daily sync from upstream; failure keeps previous mirror."""
    import json as _json, re as _re, urllib.request as _u
    dest=root/"icons"; dest.mkdir(exist_ok=True)
    icons=[]; seen=set(); ok=0
    for fname,url in ICON_MIRROR:
        try:
            data=_u.urlopen(url,timeout=30).read().decode("utf-8","replace")
            fixed=_re.sub(r",(\s*[}\]])",r"\1",data)
            doc=_json.loads(fixed)
        except Exception as exc:
            print(f"WARNING: icon mirror {fname} failed: {exc}")
            p=dest/fname
            if not p.exists(): continue
            doc=_json.loads(p.read_text(encoding="utf-8"))
        else:
            p=dest/fname
            if not p.exists() or p.read_text(encoding="utf-8")!=fixed:
                p.write_text(fixed,encoding="utf-8")
            ok+=1
        for ic in doc.get("icons",[]):
            u=ic.get("url","")
            if u and u not in seen:
                seen.add(u); icons.append({"name":ic.get("name",""),"url":u})
    cat={"name":"Ordiluna 图标聚合","description":"18 个图标合集聚合订阅","icons":icons}
    text=_json.dumps(cat,ensure_ascii=False,separators=(",",":"))
    p=dest/"catalog.json"
    if icons and (not p.exists() or p.read_text(encoding="utf-8")!=text):
        p.write_text(text,encoding="utf-8")
    print(f"icons mirror: {ok}/{len(ICON_MIRROR)} synced, catalog {len(icons)}")
    return {"synced":ok,"catalog":len(icons)}


def normalize_rule_headers(root):
    """Rule file headers carry Ordiluna attribution (upstream
    credits live in README). UPDATED lines are preserved: a file
    whose rules did not change keeps its date."""
    import re as _re
    changed=0
    for f in (root/"rule").rglob("*"):
        if not f.is_file() or f.suffix not in (".list",".yaml",".conf",".txt",".sgmodule",".plugin",".md"):
            continue
        try: text=f.read_text(encoding="utf-8")
        except Exception: continue
        new=text
        # Numeric service names: bm7 header wrote "# NAME: 0".
        if f.parent.name.isdigit():
            new=_re.sub(r"^# NAME: 0\r?$", f"# NAME: {f.parent.name}",
                        new, flags=_re.M)
        new=_re.sub(r"^# AUTHOR:.*$", "# AUTHOR: mingforge", new, flags=_re.M)
        new=_re.sub(r"^# REPO:.*$", "# REPO: https://github.com/mingforge/ios-rules", new, flags=_re.M)
        # Loon plugin / AdGuard header forms of the same attribution.
        new=_re.sub(r"^#!author=blackmatrix7.*$", "#!author=Ordiluna", new, flags=_re.M)
        new=_re.sub(r"^#!repo=https://github\.com/blackmatrix7/ios_rule_script.*$",
                    "#!repo=https://github.com/mingforge/ios-rules", new, flags=_re.M)
        new=_re.sub(r"^! Author: blackmatrix7.*$", "! Author: Ordiluna", new, flags=_re.M)
        new=_re.sub(r"^! Homepage: https://github\.com/blackmatrix7/ios_rule_script.*$",
                    "! Homepage: https://github.com/mingforge/ios-rules", new, flags=_re.M)
        # Extra-layer note: no upstream name inside rule files.
        new=new.replace("no blackmatrix7 service existed",
                        "no main-directory service existed")
        # Malformed base README links with a leaked Windows path
        # (Assassin'sCreed): masterE:\\Projects\\...\\Github\\rule/...
        new=_re.sub(r"(blackmatrix7/ios_rule_script(?:@|/))(?:master|release)E:\\Projects\\RuleGenerator\\temp\\Github\\",
                    r"\1main/", new)
        new=new.replace("blackmatrix7/ios_rule_script@main\\", "mingforge/ios-rules@main/")
        new=new.replace("blackmatrix7/ios_rule_script/main\\", "mingforge/ios-rules/main/")
        # Any remaining backslash path separators in those links.
        if "Assassin" in f.name or "Assassin" in str(f):
            new=_re.sub(r"(mingforge/ios-rules(?:@main/|/main/)[^\s]*?)\\\\",
                        r"\1/", new)
        # Service README rule links point at this repo (main), not
        # the blackmatrix7 base (master/release). Upstream credits
        # in the root README are untouched; issue references stay.
        new=_re.sub(r"raw\.githubusercontent\.com/blackmatrix7/ios_rule_script/(?:master|release|main)/",
                    "raw.githubusercontent.com/mingforge/ios-rules/main/", new)
        new=_re.sub(r"cdn\.jsdelivr\.net/gh/blackmatrix7/ios_rule_script@(?:master|release|main)/",
                    "cdn.jsdelivr.net/gh/mingforge/ios-rules@main/", new)
        new=_re.sub(r"github\.com/blackmatrix7/ios_rule_script/(tree|blob)/(?:master|release)/",
                    r"github.com/mingforge/ios-rules/\1/main/", new)
        # Recompute header counts from actual rules: overlay merges
        # append rules without touching bm7 header counts/dates, so
        # TOTAL/type lines went stale (TikTok TOTAL 35 vs 66 rules).
        # UPDATED moves only when counts actually differ.
        if "# TOTAL:" in new and f.suffix in (".list",".yaml",".conf",".txt"):
            import collections as _c, datetime as _dt
            counts=_c.Counter()
            for line in new.splitlines():
                s=line.strip()
                if s.startswith("- "): s=s[2:].strip()
                if not s or s.startswith("#") or s=="payload:": continue
                head=s.split(",",1)[0].strip().upper()
                if head and all(ch.isalnum() or ch in "-_" for ch in head):
                    counts[head]+=1
                elif "_Domain" in f.stem or "_IP" in f.stem:
                    # Plain domain/ipcidr payload lines carry no
                    # TYPE, prefix; classify by notation so TOTAL
                    # is not recomputed as 0 for these variants.
                    v=s.strip("'\"")
                    if "/" in v:
                        counts["IP-CIDR6" if ":" in v else "IP-CIDR"]+=1
                    elif v.startswith(("+.", ".")):
                        counts["DOMAIN-SUFFIX"]+=1
                    elif "." in v:
                        counts["DOMAIN"]+=1
            total=sum(counts.values())
            stale=False
            def _fix(m):
                nonlocal stale
                key=m.group(1); val=int(m.group(2))
                if key=="NAME": return m.group(0)
                real=total if key=="TOTAL" else counts.get(key,0)
                if real!=val: stale=True
                return f"# {key}: {real}"
            new=_re.sub(r"^# ([A-Z][A-Z0-9_-]*): (\d+)$", _fix, new, flags=_re.M)
            if stale:
                today=_dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
                new=_re.sub(r"^# UPDATED:.*$", f"# UPDATED: {today}", new, flags=_re.M)
        # Converted variants (Mihomo/Stash/Surfboard/Egern) were
        # generated without the unified attribution header.
        if f.suffix in (".list",".yaml",".txt") and "# NAME:" in new \
                and "# AUTHOR:" not in new:
            import datetime as _dt2
            today=_dt2.datetime.now(
                _dt2.timezone(_dt2.timedelta(hours=8))
                ).strftime("%Y-%m-%d %H:%M:%S")
            new=_re.sub(r"^(# NAME:.*)$",
                        r"\1\n# AUTHOR: mingforge\n"
                        "# REPO: https://github.com/mingforge/ios-rules\n"
                        f"# UPDATED: {today}",
                        new, count=1, flags=_re.M)
        if new!=text:
            f.write_text(new,encoding="utf-8"); changed+=1
    print(f"headers normalized: {changed}")
    return changed


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="repo root (default: .)")
    parser.add_argument("--upstream-dir", default="upstream",
                        help="directory holding shallow clones of the "
                             "upstreams (default: upstream)")
    parser.add_argument("--skip-base", action="store_true",
                        help="do not (re)fetch the blackmatrix7 frozen base")
    parser.add_argument("--skip-upstream", action="store_true",
                        help="do not fetch live upstreams (offline test mode)")
    parser.add_argument("--skip-freshness", action="store_true",
                        help="do not run the v2fly/ddranic freshness merge")
    args = parser.parse_args(argv)
    root = Path(args.root)
    upstream_dir = Path(args.upstream_dir)
    manifest = build(root, upstream_dir, skip_base=args.skip_base,
                     skip_upstream=args.skip_upstream,
                     skip_freshness=args.skip_freshness)
    write_manifest(root, manifest)
    # Exit non-zero only when we produced nothing at all. A single
    # failed upstream is a warning, not a failure.
    if not manifest["files"] and not manifest["sources"]:
        print("ERROR: nothing was built (all sources failed and no "
              "previous output exists)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
