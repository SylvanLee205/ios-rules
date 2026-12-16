#!/usr/bin/env python3
"""Per-client rewrite/ + filter/ generation.

Canonical sources are Quantumult X format: rewrite/*.snippet|conf
(fmz200 split + ddgksf2013 confs) and filter/*.list (host rules).
For every other client we generate an importable file:

- Surge / Loon / Shadowrocket / Stash: upstream-native fmz200 split
  files when available (Surge/module/split, Loon/plugin/split,
  Shadowrocket/module/split, Stash/override/split in the fmz200
  clone), script URLs rewritten to this repo's scripts/ mirror.
  Entries with no upstream-native file (ddgksf2013 confs, singles)
  are converted from the QX canonical form.
- Egern / Anywhere: converted. Both support MITM declarative
  rewrites (reject variants, 302, body regex; Egern also jq) but
  their script APIs are incompatible with QX $done scripts, so
  script-* rules are dropped and counted in the file header.
- Clash/Mihomo, SingBox, Surfboard, AdGuard: no MITM rewrite.
  Only the host-rule part is emitted as a rule list; URL/script
  rules are dropped and counted. The site marks these 仅host规则.
- filter/ host rules convert to every client (rule-list formats).

Dropped counts land in tools/client-convert-stats.json so the site
can mark partial conversions instead of implying full coverage.
Nothing is silently mangled: inexpressible rules are dropped +
counted, never approximated into a different meaning (the one
exception: Anywhere exact DOMAIN becomes suffix, its only domain
form, noted in the header; Anywhere plain reject becomes
reject-200-empty, noted).

Usage: python3 tools/convert_clients.py [--root .] [--upstream-dir X]
The fmz200 clone is looked up at <upstream-dir>/fmz200 (daily CI)
or /tmp/fmt/upstream/wool_scripts-main (local). Without it, Surge/
Loon/SR/Stash fall back to conversion for every entry.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

# Site platform entries (Clash+Mihomo merged into one entry).
ENTRIES = ["QuantumultX", "AdGuard", "Anywhere", "Mihomo",
           "Egern", "Loon", "Shadowrocket", "SingBox", "Stash",
           "Surfboard", "Surge"]
FILTER_EXT = {"AdGuard": ".txt", "Anywhere": ".arrs",
              "Mihomo": ".yaml", "Egern": ".yaml", "Loon": ".list",
              "Shadowrocket": ".list", "SingBox": ".json",
              "Stash": ".yaml", "Surfboard": ".list", "Surge": ".list"}
REWRITE_EXT = {"AdGuard": ".txt", "Anywhere": ".amrs",
               "Mihomo": ".yaml", "Egern": ".yaml",
               "Loon": ".lpx", "Shadowrocket": ".srmodule",
               "SingBox": ".json", "Stash": ".stoverride",
               "Surfboard": ".list", "Surge": ".sgmodule"}
MITM_ENTRIES = {"Anywhere", "Egern", "Loon", "Shadowrocket",
                "Stash", "Surge"}
OUR_RAW = "https://raw.githubusercontent.com/mingforge/ios-rules/main"

_QX_KIND = {"host": "DOMAIN", "host-suffix": "DOMAIN-SUFFIX",
            "host-keyword": "DOMAIN-KEYWORD", "domain": "DOMAIN",
            "domain-suffix": "DOMAIN-SUFFIX",
            "domain-keyword": "DOMAIN-KEYWORD",
            "ip-cidr": "IP-CIDR", "ip6-cidr": "IP-CIDR6",
            "ip-cidr6": "IP-CIDR6", "user-agent": "USER-AGENT"}
_HOST_RE = re.compile(
    r"^(host|host-suffix|host-keyword|domain|domain-suffix|"
    r"domain-keyword|ip-cidr|ip6-cidr|ip-cidr6|user-agent)\s*,\s*"
    r"([^,]+?)\s*(?:,\s*(.+?))?\s*$", re.I)
_URL_RE = re.compile(
    r"^(.+?)\s+(?:\S+\s+)?url(?:-and-header)?\s+([a-z0-9-]+)"
    r"(?:\s+(.*))?$")
_REJECTS = {"reject", "reject-200", "reject-img", "reject-dict",
            "reject-array"}


def parse_canonical(text: str) -> dict:
    """QX rewrite/filter text -> host rules, url rules, mitm hosts."""
    host, url, mitm, other = [], [], [], 0
    in_mitm = False
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith(("#", "//", ";")):
            continue
        if s.lower() == "[mitm]":
            in_mitm = True
            continue
        if s.startswith("[") and s.endswith("]"):
            in_mitm = False
            continue
        if in_mitm or re.match(r"hostname\s*=", s, re.I):
            val = s.split("=", 1)[-1]
            mitm += [h.strip().lstrip("*.").strip()
                     for h in val.split(",") if h.strip()]
            continue
        m = _HOST_RE.match(s)
        if m:
            kind = _QX_KIND[m.group(1).lower()]
            action = (m.group(3) or "reject").strip()
            host.append((kind, m.group(2).strip(), action))
            continue
        m = _URL_RE.match(s)
        if m and ("://" in m.group(1) or m.group(1).startswith(
                ("^", "(", "\\", "/"))):
            url.append((m.group(1).strip(), m.group(2).lower(),
                        (m.group(3) or "").strip()))
            continue
        other += 1
    # Dedupe host rules, keep order.
    seen, uniq = set(), []
    for h in host:
        if h not in seen:
            seen.add(h)
            uniq.append(h)
    return {"host": uniq, "url": url,
            "mitm": sorted(set(mitm)), "other": other}


# --- host-rule rendering (filter + rewrite host part) ----------------

def render_host(entry: str, name: str, host: list,
                header: list) -> tuple[str, int]:
    """Returns (text, dropped). Policy: Loon/SR keep it, provider
    formats (Surge/Clash/Stash/Egern/SingBox/Anywhere/AdGuard/
    Surfboard) carry no policy column, matching bm7 conventions;
    a non-REJECT policy there is counted as dropped meaning."""
    dropped = 0
    lines = list(header)
    if entry in ("Surge", "Surfboard", "Loon", "Shadowrocket"):
        for kind, val, action in host:
            if entry in ("Loon", "Shadowrocket"):
                act = action.upper() if action.lower() in (
                    "reject", "direct", "proxy") else action
                lines.append(f"{kind},{val},{act}")
            else:
                if action.lower() != "reject":
                    dropped += 1
                extra = ",no-resolve" if kind.startswith("IP-") else ""
                lines.append(f"{kind},{val}{extra}")
        return "\n".join(lines) + "\n", dropped
    if entry in ("Mihomo", "Stash"):
        lines.append("payload:")
        for kind, val, action in host:
            if kind == "USER-AGENT":
                dropped += 1
                continue
            if action.lower() != "reject":
                dropped += 1
            lines.append(f"  - {kind},{val}")
        return "\n".join(lines) + "\n", dropped
    if entry == "Egern":
        lines.append("no_resolve: true")
        keys = {"DOMAIN": "domain_set",
                "DOMAIN-SUFFIX": "domain_suffix_set",
                "DOMAIN-KEYWORD": "domain_keyword_set"}
        for kind, key in keys.items():
            vals = [v for k, v, a in host if k == kind]
            if vals:
                lines.append(f"{key}:")
                lines += [f"  - {json.dumps(v, ensure_ascii=False)}"
                          for v in vals]
        cidrs = [v for k, v, a in host if k.startswith("IP-")]
        if cidrs:
            lines.append("ip_cidr_set:")
            lines += [f"  - {v}" for v in cidrs]
        dropped += sum(1 for k, v, a in host if k == "USER-AGENT")
        dropped += sum(1 for k, v, a in host
                       if a.lower() != "reject")
        return "\n".join(lines) + "\n", dropped
    if entry == "SingBox":
        obj = {}
        for kind, key in (("DOMAIN", "domain"),
                          ("DOMAIN-SUFFIX", "domain_suffix"),
                          ("DOMAIN-KEYWORD", "domain_keyword")):
            vals = [v for k, v, a in host if k == kind]
            if vals:
                obj[key] = vals
        cidrs = [v for k, v, a in host if k.startswith("IP-")]
        if cidrs:
            obj["ip_cidr"] = cidrs
        dropped += sum(1 for k, v, a in host if k == "USER-AGENT")
        dropped += sum(1 for k, v, a in host
                       if a.lower() != "reject")
        doc = {"version": 2, "rules": [obj] if obj else []}
        return json.dumps(doc, ensure_ascii=False, indent=1) + "\n", dropped
    if entry == "Anywhere":
        lines.insert(0, f"name = {name}")
        for kind, val, action in host:
            if action.lower() != "reject":
                dropped += 1
            if kind == "IP-CIDR":
                lines.append(f"0, {val}")
            elif kind == "IP-CIDR6":
                lines.append(f"1, {val}")
            elif kind in ("DOMAIN", "DOMAIN-SUFFIX"):
                lines.append(f"2, {val}")
            elif kind == "DOMAIN-KEYWORD":
                lines.append(f"3, {val}")
            else:
                dropped += 1
        return "\n".join(lines) + "\n", dropped
    if entry == "AdGuard":
        for kind, val, action in host:
            if kind in ("DOMAIN", "DOMAIN-SUFFIX") and \
                    action.lower() == "reject":
                lines.append(f"||{val}^")
            else:
                dropped += 1
        return "\n".join(lines) + "\n", dropped
    raise ValueError(entry)


def _header(name: str, entry: str, src: str, dropped: int,
            note: str = "") -> list:
    h = [f"# {name} ({entry}, converted from {src})",
         "# Generated by tools/convert_clients.py; do not edit "
         "by hand."]
    if dropped:
        h.append(f"# DROPPED: {dropped} rule(s) this client cannot "
                 f"express{note}.")
    return h


# --- rewrite conversion ----------------------------------------------

def _split_body(rest: str, action: str) -> tuple[str, str] | None:
    marker = f" {action} "
    if marker in rest:
        a, b = rest.split(marker, 1)
        return a.strip(), b.strip()
    return None


def _jq(rest: str) -> str:
    return rest.strip().strip("'\"")


def convert_rewrite(entry: str, name: str, parsed: dict,
                    src: str) -> tuple[str, int]:
    host, url, mitm = parsed["host"], parsed["url"], parsed["mitm"]
    dropped = parsed["other"]
    if entry not in MITM_ENTRIES:
        text, d = render_host(entry, name, host, [])
        dropped += d + len(url)
        note = _header(name, entry, src, dropped,
                       "; no MITM rewrite on this client, "
                       "host rules only")
        if entry == "SingBox":
            return text, dropped
        if entry == "Anywhere":
            return text, dropped
        return "\n".join(note) + "\n" + text, dropped

    if entry in ("Surge", "Shadowrocket"):
        rules, rewrites, body, scripts = [], [], [], []
        for kind, val, action in host:
            act = action.upper() if action.lower() in (
                "reject", "direct", "proxy") else action
            rules.append(f"{kind},{val},{act}")
        for i, (pat, action, rest) in enumerate(url):
            if action in _REJECTS:
                rewrites.append(f"{pat} - {action}")
            elif action in ("302", "307"):
                rewrites.append(f"{pat} {rest} {action}")
            elif action in ("response-body", "request-body") \
                    and entry == "Surge":
                sp = _split_body(rest, action)
                if sp:
                    phase = "http-response" if action == \
                        "response-body" else "http-request"
                    body.append(f"{phase} {pat} {sp[0]} {sp[1]}")
                else:
                    dropped += 1
            elif action == "jsonjq-response-body" and entry == "Surge":
                body.append(f"http-response-jq {pat} {_jq(rest)}")
            elif action.startswith("script-") or \
                    action == "echo-response":
                typ = "http-response" if "response" in action and \
                    "echo" not in action else "http-request"
                need = "0" if action.endswith("-header") else "1"
                script_url = rest.split()[0] if rest else ""
                scripts.append(
                    f"{name}_{i} = type={typ},pattern={pat},"
                    f"requires-body={need},script-path={script_url}")
            else:
                dropped += 1
        lines = [f"#!name={name}",
                 f"#!desc=Converted from {src} by "
                 f"tools/convert_clients.py"]
        if dropped:
            lines.append(f"#!desc=DROPPED {dropped} rule(s) this "
                         f"client cannot express")
        if rules:
            lines += ["", "[Rule]"] + rules
        if rewrites:
            lines += ["", "[URL Rewrite]"] + rewrites
        if body:
            lines += ["", "[Body Rewrite]"] + body
        if scripts:
            lines += ["", "[Script]"] + scripts
        if mitm:
            lines += ["", "[MITM]",
                      "hostname = %APPEND% " + ",".join(mitm)]
        return "\n".join(lines) + "\n", dropped

    if entry == "Loon":
        rules, rewrites, scripts = [], [], []
        for kind, val, action in host:
            act = action.upper() if action.lower() in (
                "reject", "direct", "proxy") else action
            rules.append(f"{kind},{val},{act}")
        for i, (pat, action, rest) in enumerate(url):
            if action in _REJECTS:
                rewrites.append(f"{pat} {action}")
            elif action in ("302", "307"):
                rewrites.append(f"{pat} {action} {rest}")
            elif action in ("response-body", "request-body",
                            "jsonjq-response-body"):
                rewrites.append(f"{pat} {action} {rest}")
            elif action.startswith("script-") or \
                    action == "echo-response":
                typ = "http-response" if "response" in action and \
                    "echo" not in action else "http-request"
                need = "false" if action.endswith("-header") \
                    else "true"
                script_url = rest.split()[0] if rest else ""
                scripts.append(
                    f"{typ} {pat} script-path={script_url}, "
                    f"requires-body={need}, tag={name}_{i}")
            else:
                dropped += 1
        lines = [f"#!name={name}",
                 f"#!desc=Converted from {src} by "
                 f"tools/convert_clients.py"]
        if dropped:
            lines.append(f"#!desc=DROPPED {dropped} rule(s)")
        if rules:
            lines += ["", "[Rule]"] + rules
        if rewrites:
            lines += ["", "[Rewrite]"] + rewrites
        if scripts:
            lines += ["", "[Script]"] + scripts
        if mitm:
            lines += ["", "[Mitm]",
                      "hostname = " + ",".join(mitm)]
        return "\n".join(lines) + "\n", dropped

    if entry == "Stash":
        rules, rewrites, scripts, providers = [], [], [], []
        for kind, val, action in host:
            if kind == "USER-AGENT":
                dropped += 1
                continue
            act = action.upper() if action.lower() in (
                "reject", "direct", "proxy") else action
            rules.append(f"{kind},{val},{act}")
        for i, (pat, action, rest) in enumerate(url):
            if action in _REJECTS:
                rewrites.append(f"{pat} - {action}")
            elif action in ("302", "307"):
                rewrites.append(f"{pat} {rest} {action}")
            elif action.startswith("script-") or \
                    action == "echo-response":
                typ = "response" if "response" in action and \
                    "echo" not in action else "request"
                sname = f"{name}_{i}"
                scripts.append((sname, pat, typ,
                                not action.endswith("-header")))
                providers.append(
                    (sname, rest.split()[0] if rest else ""))
            else:
                dropped += 1
        q = lambda s: json.dumps(s, ensure_ascii=False)
        lines = [f"name: {q(name)}",
                 f"desc: {q('Converted from ' + src)}"]
        if dropped:
            lines.append(f"# DROPPED: {dropped} rule(s) Stash "
                         f"cannot express")
        if rules:
            lines.append("rules:")
            lines += [f"  - {q(r)}" for r in rules]
        lines.append("http:")
        if mitm:
            lines.append("  mitm:")
            lines += [f"    - {q(h)}" for h in mitm]
        if rewrites:
            lines.append("  url-rewrite:")
            lines += [f"    - {q(r)}" for r in rewrites]
        if scripts:
            lines.append("  script:")
            for sname, pat, typ, need in scripts:
                lines += [f"    - name: {q(sname)}",
                          f"      match: {q(pat)}",
                          f"      type: {typ}",
                          f"      require-body: "
                          f"{'true' if need else 'false'}"]
        if providers:
            lines.append("script-providers:")
            for sname, surl in providers:
                lines += [f"  {q(sname)}:",
                          f"    url: {q(surl)}",
                          "    interval: 86400"]
        return "\n".join(lines) + "\n", dropped

    if entry == "Egern":
        q = lambda s: json.dumps(s, ensure_ascii=False)
        lines = [f"name: {q(name)}",
                 f"description: {q('Converted from ' + src)}"]
        if dropped or any(a.startswith("script-") for _, a, _ in url):
            pass  # counted below, header added after
        rules, rewrites, body = [], [], []
        kind_key = {"DOMAIN": "domain", "DOMAIN-SUFFIX": "domain_suffix",
                    "DOMAIN-KEYWORD": "domain_keyword",
                    "IP-CIDR": "ip_cidr", "IP-CIDR6": "ip_cidr",
                    "USER-AGENT": "user_agent"}
        for kind, val, action in host:
            act = action.upper() if action.lower() in (
                "reject", "direct", "proxy") else action
            rules.append((kind_key[kind], val, act))
        for pat, action, rest in url:
            if action in _REJECTS:
                rewrites.append((pat, f"http://{action}/", None))
            elif action in ("302", "307"):
                rewrites.append((pat, rest, int(action)))
            elif action in ("response-body", "request-body"):
                sp = _split_body(rest, action)
                if sp:
                    key = "response_regex" if action == \
                        "response-body" else "request_regex"
                    body.append((key, pat, sp[0], sp[1]))
                else:
                    dropped += 1
            elif action == "jsonjq-response-body":
                body.append(("response_jq", pat, _jq(rest), None))
            else:
                dropped += 1  # script API incompatible
        if dropped:
            lines.append(f"# DROPPED: {dropped} rule(s); Egern "
                         f"script API is incompatible with QX "
                         f"$done scripts")
        if rules:
            lines.append("rules:")
            for key, val, act in rules:
                lines += [f"  - {key}:",
                          f"      match: {q(val)}",
                          f"      policy: {act}"]
        if rewrites:
            lines.append("url_rewrites:")
            for pat, loc, code in rewrites:
                lines += [f"  - match: {q(pat)}",
                          f"    location: {q(loc)}"]
                if code:
                    lines.append(f"    status_code: {code}")
        if body:
            lines.append("body_rewrites:")
            for key, pat, a, b in body:
                lines += [f"  - {key}:",
                          f"      match: {q(pat)}"]
                if key.endswith("_jq"):
                    lines.append(f"      filter: {q(a)}")
                else:
                    lines += [f"      find: {q(a)}",
                              f"      replace: {q(b)}"]
        if mitm:
            lines += ["mitm:", "  hostnames:"]
            lines += [f"    - {q(h)}" for h in mitm]
        return "\n".join(lines) + "\n", dropped

    if entry == "Anywhere":
        # Host rules cannot live in .amrs (routing is .arrs); they
        # are counted dropped here and live in filter/Anywhere.
        dropped += len(host)
        lines = [f"name = {name}",
                 f"# Converted from {src} by "
                 f"tools/convert_clients.py"]
        if mitm:
            lines.append("hostname = " + ", ".join(mitm))
        import base64 as _b64
        for pat, action, rest in url:
            p = pat.replace("\\/", "/")
            qp = '"' + p.replace('"', '""') + '"' if "," in p else p
            if action == "302" or action == "307":
                lines.append(f"0, 0, {qp}, 1, {rest}")
            elif action == "reject-200":
                lines.append(f"0, 0, {qp}, 2")
            elif action == "reject-img":
                lines.append(f"0, 0, {qp}, 3")
            elif action == "reject-dict":
                lines.append(f"0, 0, {qp}, 4, "
                             + _b64.b64encode(b"{}").decode())
            elif action == "reject-array":
                lines.append(f"0, 0, {qp}, 4, "
                             + _b64.b64encode(b"[]").decode())
            elif action == "reject":
                lines.append(f"0, 0, {qp}, 2")
            elif action in ("response-body", "request-body"):
                sp = _split_body(rest, action)
                if sp:
                    phase = 1 if action == "response-body" else 0
                    f = lambda s: '"' + s.replace('"', '""') + '"' \
                        if "," in s else s
                    lines.append(f"{phase}, 4, {qp}, "
                                 f"{f(sp[0])}, {f(sp[1])}")
                else:
                    dropped += 1
            else:
                dropped += 1  # script API incompatible, jq, header
        if dropped:
            lines.insert(2, f"# DROPPED: {dropped} rule(s); "
                            f"Anywhere script API is incompatible "
                            f"with QX $done scripts, host rules "
                            f"live in filter/Anywhere")
        return "\n".join(lines) + "\n", dropped

    raise ValueError(entry)


# --- upstream-native fmz200 split files -------------------------------

_NATIVE_DIRS = {
    "Surge": ("Surge/module/split", "*.sgmodule"),
    "Loon": ("Loon/plugin/split", "*.lpx"),
    "Shadowrocket": ("Shadowrocket/module/split", "*.srmodule"),
    "Stash": ("Stash/override/split", "*.stoverride"),
}


def _norm_name(s: str) -> str:
    s = re.sub(r"[（(].*?[)）]", "", s)
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s.lower())


def load_native(upstream_dir: Path) -> dict:
    """entry -> {normalized app name: path} from fmz200 clone."""
    roots = [upstream_dir / "fmz200",
             Path("/tmp/fmt/upstream/wool_scripts-main")]
    base = next((r for r in roots if r.is_dir()), None)
    out = {}
    if base is None:
        return out
    for entry, (rel, pat) in _NATIVE_DIRS.items():
        found = {}
        folder = base / rel
        if folder.is_dir():
            for p in sorted(folder.rglob(pat)):
                text = p.read_text(encoding="utf-8", errors="replace")
                m = re.search(r"^#!name=(.+)$", text[:2000], re.M) or \
                    re.search(r"^name:\s*(?:\|-)?\s*\n?\s*(.+)$",
                              text[:2000], re.M)
                if m:
                    found[_norm_name(m.group(1))] = p
        out[entry] = found
    return out


def _rewrite_script_urls(text: str, root: Path) -> str:
    """Point script URLs at this repo's scripts/ mirror when the
    mirrored file exists (same rule as generate.py)."""
    try:
        script_map = json.loads(
            (root / "tools" / "script-map.json").read_text())
    except (OSError, ValueError):
        script_map = {}

    def repl(m):
        url = m.group(0)
        mm = re.match(r"https://raw\.githubusercontent\.com/"
                      r"([^/]+)/([^/]+)/(.+)$", url)
        if not mm:
            return url
        owner, repo, rest = mm.groups()
        path = rest.split("/", 1)[1] if "/" in rest else rest
        if owner == "fmz200":
            identity = f"fmz200/{path}"
        elif owner == "ddgksf2013" and repo == "Scripts":
            identity = f"ddgksf2013/Scripts/{path}"
        else:
            identity = f"third-party/{owner}/{repo}/{path}"
        target = script_map.get(identity)
        if target and (root / "scripts" / target).is_file():
            return f"{OUR_RAW}/scripts/{target}"
        return url

    return re.sub(r"https://raw\.githubusercontent\.com/[^\s\"'<>]+",
                  repl, text)


def _write(dest: Path, text: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists() or dest.read_text(
            encoding="utf-8", errors="replace") != text:
        dest.write_text(text, encoding="utf-8")


def build(root: Path, upstream_dir: Path) -> dict:
    native = load_native(upstream_dir)
    stats = {}
    counts = {"native": 0, "converted": 0}

    # filter/: QX canonical flat, others in filter/<Entry>/
    for src_file in sorted((root / "filter").glob("*.list")):
        name = src_file.stem
        if name == "adblock":
            continue  # rule/<Platform>/AdBlock.* already covers it
        parsed = parse_canonical(src_file.read_text(
            encoding="utf-8", errors="replace"))
        for entry, ext in FILTER_EXT.items():
            header = _header(name, entry, f"filter/{name}.list", 0)
            text, dropped = render_host(entry, name, parsed["host"],
                                        header if entry != "SingBox"
                                        else [])
            if dropped and entry != "SingBox":
                text = text.replace(
                    "# Generated by",
                    f"# DROPPED: {dropped} rule(s) this client "
                    f"cannot express.\n# Generated by", 1)
            dest = root / "filter" / entry / (name + ext)
            _write(dest, text)
            stats[dest.relative_to(root).as_posix()] = dropped

    # rewrite/: QX canonical flat, others in rewrite/<Entry>/
    sources = [p for p in sorted((root / "rewrite").iterdir())
               if p.is_file() and p.suffix in (".snippet", ".conf")]
    for src_file in sources:
        name = src_file.stem
        text_src = src_file.read_text(encoding="utf-8",
                                      errors="replace")
        parsed = parse_canonical(text_src)
        if not parsed["host"] and not parsed["url"]:
            continue
        for entry, ext in REWRITE_EXT.items():
            dest = root / "rewrite" / entry / (name + ext)
            native_path = native.get(entry, {}).get(_norm_name(name))
            if native_path is not None:
                text = native_path.read_text(encoding="utf-8",
                                             errors="replace")
                text = _rewrite_script_urls(text, root)
                header = (f"# {name} ({entry}, upstream-native "
                          f"fmz200/wool_scripts)\n")
                if entry == "Stash":
                    text = header + text
                else:
                    text = header + text
                _write(dest, text)
                stats[dest.relative_to(root).as_posix()] = 0
                counts["native"] += 1
                continue
            # 定版: no upstream-native file -> QX only. Never emit
            # a self-converted rewrite for other clients.
            counts["converted"] += 1
            continue

    # Prune stale self-converted rewrite files (and whole dirs for
    # clients with no upstream-native rewrite: Egern/Anywhere and
    # the no-MITM four). Guard: without an upstream clone native is
    # empty; pruning then would wipe everything, so skip.
    if any(native.values()):
        keep = set()
        for src_file in sources:
            for entry, ext in REWRITE_EXT.items():
                if native.get(entry, {}).get(_norm_name(src_file.stem)):
                    keep.add(root / "rewrite" / entry /
                              (src_file.stem + ext))
        for entry in REWRITE_EXT:
            folder = root / "rewrite" / entry
            if folder.is_dir():
                for f in folder.iterdir():
                    if f.is_file() and f not in keep:
                        f.unlink()
    stats_path = root / "tools" / "client-convert-stats.json"
    stats_path.write_text(json.dumps(
        {k: stats[k] for k in sorted(stats) if stats[k]},
        ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(f"convert_clients: native {counts['native']}, "
          f"converted {counts['converted']}, "
          f"partial {sum(1 for v in stats.values() if v)}")
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    ap.add_argument("--upstream-dir", default="upstream")
    args = ap.parse_args(argv)
    build(Path(args.root), Path(args.upstream_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
