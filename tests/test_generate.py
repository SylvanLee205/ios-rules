#!/usr/bin/env python3
"""Tests for tools/generate.py. Synthetic fixtures only (no upstream
content). Run: python3 -m pytest tests/  OR  python3 tests/test_generate.py
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from pathlib import Path
import tempfile

import generate


def test_parse_and_emit_all_platforms():
    """One canonical rule set -> all 6 platform formats, spot-checked."""
    text = """# comment
DOMAIN,exact.example.com,REJECT
DOMAIN-SUFFIX,ads.example.com,REJECT
DOMAIN-KEYWORD,admarvel,REJECT
DOMAIN-WILDCARD,*.track.example.com,REJECT
IP-CIDR,1.2.3.0/24,REJECT
IP-CIDR6,2001:db8::/32,REJECT
URL-REGEX,^https?://ads\\.example\\.com/.*$,REJECT
USER-AGENT,*Ads*,REJECT
"""
    rules = generate.parse_text(text, generate.parse_canonical_line)
    assert len(rules) == 8, f"expected 8 rules, got {len(rules)}"

    # Quantumult X
    qx = generate.render_rules(rules, "QuantumultX", "REJECT", [])
    assert "HOST,exact.example.com,REJECT" in qx
    assert "HOST-SUFFIX,ads.example.com,REJECT" in qx
    assert "HOST-KEYWORD,admarvel,REJECT" in qx
    assert "HOST-WILDCARD,*.track.example.com,REJECT" in qx
    assert "IP-CIDR,1.2.3.0/24,REJECT" in qx
    assert "IP6-CIDR,2001:db8::/32,REJECT" in qx
    assert "URL-REGEX,^https?://ads\\.example\\.com/.*$,REJECT" in qx
    assert "USER-AGENT,*Ads*,REJECT" in qx

    # Surge (canonical)
    surge = generate.render_rules(rules, "Surge", "REJECT", [])
    assert "DOMAIN,exact.example.com,REJECT" in surge
    assert "DOMAIN-SUFFIX,ads.example.com,REJECT" in surge

    # Clash (no action; URL-REGEX and USER-AGENT dropped)
    clash = generate.render_rules(rules, "Clash", "REJECT", [])
    assert "DOMAIN,exact.example.com" in clash
    assert "DOMAIN-SUFFIX,ads.example.com" in clash
    assert "URL-REGEX" not in clash
    assert "USER-AGENT" not in clash

    # Loon / Shadowrocket (Surge-style)
    loon = generate.render_rules(rules, "Loon", "REJECT", [])
    assert "DOMAIN,exact.example.com,REJECT" in loon
    shadow = generate.render_rules(rules, "Shadowrocket", "REJECT", [])
    assert "DOMAIN-SUFFIX,ads.example.com,REJECT" in shadow

    # AdGuard (domain-only)
    adg = generate.render_rules(rules, "AdGuard", "REJECT", [])
    assert "||exact.example.com^" in adg
    assert "||ads.example.com^" in adg
    assert "URL-REGEX" not in adg
    assert "IP-CIDR" not in adg
    print("test_parse_and_emit_all_platforms: PASS")


def test_qx_and_clash_parsers():
    """QX and Clash input lines parse to the same canonical rules."""
    qx_text = "host-suffix, ads.example.com , reject\nHOST,exact.example.com,REJECT\n"
    clash_text = "DOMAIN-SUFFIX,ads.example.com\nDOMAIN,exact.example.com\n"
    qx_rules = generate.parse_text(qx_text, generate.parse_qx_line)
    clash_rules = generate.parse_text(clash_text, generate.parse_clash_line)
    assert len(qx_rules) == 2
    assert len(clash_rules) == 2
    # Same (kind, value) keys
    assert {r.key() for r in qx_rules} == {r.key() for r in clash_rules}
    print("test_qx_and_clash_parsers: PASS")


def test_abp_parser_domain_only():
    """ABP: only domain-only ||domain rules convert; URL patterns skip."""
    text = """! comment
||ads.example.com^
||tracker.example.org
||coolapk.com/v6/page/dataList?$replace=/x//
||example.com/path/to/ad.js
@@||allow.example.com^
"""
    rules = generate.parse_text(text, generate.parse_abp_line)
    values = {r.value for r in rules}
    assert values == {"ads.example.com", "tracker.example.org"}, values
    print("test_abp_parser_domain_only: PASS")


def test_dedupe_and_sort():
    """Duplicate rules collapse; output is sorted and deterministic."""
    text = """DOMAIN-SUFFIX,b.example.com,REJECT
DOMAIN-SUFFIX,a.example.com,REJECT
DOMAIN-SUFFIX,b.example.com,REJECT
DOMAIN-SUFFIX,a.example.com,REJECT
"""
    rules = generate.parse_text(text, generate.parse_canonical_line)
    assert len(rules) == 2
    out1 = generate.render_rules(rules, "QuantumultX", "REJECT", [])
    out2 = generate.render_rules(rules, "QuantumultX", "REJECT", [])
    assert out1 == out2
    lines = [l for l in out1.splitlines() if l and not l.startswith("#")]
    assert lines == sorted(lines), lines
    assert lines[0].endswith("a.example.com,REJECT")
    print("test_dedupe_and_sort: PASS")


def test_build_offline_custom_only():
    """Full build in offline mode with only custom/ rules: emits all
    platforms, and a second run is byte-identical (idempotent)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "custom").mkdir()
        (root / "custom" / "MyBlock.list").write_text(
            "# my rules\nDOMAIN-SUFFIX,my-ad.example.com,REJECT\n"
            "DOMAIN,ads.example.com,REJECT\n", encoding="utf-8")
        (root / "rule").mkdir()
        manifest = generate.build(root, Path(tmp) / "upstream",
                                  skip_base=True, skip_upstream=True,
                                  skip_freshness=True)
        generate.write_manifest(root, manifest)
        # Custom files appear in every platform dir, verbatim.
        for platform in generate.PLATFORMS:
            dest = root / "rule" / platform / "MyBlock.list"
            assert dest.exists(), f"missing {dest}"
            content = dest.read_text(encoding="utf-8")
            assert "DOMAIN-SUFFIX,my-ad.example.com,REJECT" in content
        # Snapshot, run again, compare.
        snapshot = {}
        for p in sorted((root / "rule").rglob("*")):
            if p.is_file():
                snapshot[str(p.relative_to(root))] = p.read_bytes()
        manifest2 = generate.build(root, Path(tmp) / "upstream",
                                   skip_base=True, skip_upstream=True,
                                   skip_freshness=True)
        generate.write_manifest(root, manifest2)
        for rel, data in snapshot.items():
            assert (root / rel).read_bytes() == data, f"not idempotent: {rel}"
        print("test_build_offline_custom_only: PASS")


def test_fmz200_split_by_app():
    """fmz200 filter.list split: `# > 360` / `# > 百度` markers give
    two per-app sections and the rules do not leak across apps."""
    text = """#!name=广告拦截合集
# >>>>>>>>>>>>>>> ✅ 0 ✅ <<<<<<<<<<<<<<
# > 360
host-suffix, ad.360in.com, reject
host-suffix, dl.360safe.com, reject
# > 百度
host-suffix, ad.baidu.com, reject
host-keyword, baidu-ad, reject
;host-suffix, disabled.example.com, reject
# > 360
host-suffix, extra.360.cn, reject
"""
    sections, _pre = generate.split_qx_by_app(text)
    assert set(sections) == {"360", "百度"}, sections.keys()
    assert sections["360"] == [
        "host-suffix, ad.360in.com, reject",
        "host-suffix, dl.360safe.com, reject",
        "host-suffix, extra.360.cn, reject",
    ], sections["360"]
    assert sections["百度"] == [
        "host-suffix, ad.baidu.com, reject",
        "host-keyword, baidu-ad, reject",
    ], sections["百度"]
    # The disabled `;`-prefixed line is dropped, not leaked anywhere.
    all_lines = [l for v in sections.values() for l in v]
    assert not any("disabled.example.com" in l for l in all_lines)
    # Filename sanitising keeps Chinese, replaces spaces.
    assert generate.safe_filename("百度") == "百度.list"
    assert generate.safe_filename("Adobe Flash China") == \
        "Adobe_Flash_China.list"
    print("test_fmz200_split_by_app: PASS")


def test_qx_filter_syntax():
    """QX filter output uses only host/host-suffix/host-keyword/
    host-wildcard (+ ip-cidr/ip6-cidr/user-agent) with a reject
    action; URL-REGEX never appears as a filter rule type."""
    rules = {
        generate.Rule("DOMAIN-SUFFIX", "ads.example.com", "reject"),
        generate.Rule("DOMAIN", "exact.example.com", "reject-200"),
        generate.Rule("DOMAIN-KEYWORD", "admarvel", "reject-img"),
        generate.Rule("DOMAIN-WILDCARD", "*.t.example.com", "reject-dict"),
        generate.Rule("IP-CIDR", "1.2.3.0/24", "reject"),
        generate.Rule("URL-REGEX", r"^https?://ads\.example\.com/", "reject"),
    }
    out = generate.render_filter_rules(rules, [])
    lines = [l for l in out.splitlines() if l and not l.startswith("#")]
    assert "host-suffix,ads.example.com,reject" in lines
    assert "host,exact.example.com,reject-200" in lines
    assert "host-keyword,admarvel,reject-img" in lines
    assert "host-wildcard,*.t.example.com,reject-dict" in lines
    assert "ip-cidr,1.2.3.0/24,reject" in lines
    assert not any(l.startswith("url-regex") for l in lines), lines
    # Filter parser: Surge-style DOMAIN maps to HOST; `;` lines skip.
    r = generate.parse_filter_line("DOMAIN,exact.example.com,reject")
    assert r is not None and r.kind == "DOMAIN"
    assert generate.parse_filter_line(
        ";host-suffix, off.example.com, reject") is None
    print("test_qx_filter_syntax: PASS")


def test_rewrite_dedupe_and_url_rewrite():
    """Rewrite merge: duplicate rules collapse; only the script URL
    after a script-* action is rewritten (URLs inside URL-REGEX
    patterns are untouched)."""
    text = (
        "^https?://ad\\.example\\.com/.* url script-response-body "
        "https://raw.githubusercontent.com/fmz200/wool_scripts/main/"
        "Scripts/cnftp.js\n"
        "^https?://ad\\.example\\.com/.* url script-response-body "
        "https://raw.githubusercontent.com/fmz200/wool_scripts/main/"
        "Scripts/cnftp.js\n"
        "^https?://api\\.example\\.com/v1/ads url reject\n"
    )
    url_map = {
        "https://raw.githubusercontent.com/fmz200/wool_scripts/main/"
        "Scripts/cnftp.js":
        "https://raw.githubusercontent.com/mingforge/ios-rules/main/"
        "scripts/fmz200/Scripts/cnftp.js",
    }
    new_text, n = generate.rewrite_script_urls(text, url_map)
    assert n == 2, n
    assert "raw.githubusercontent.com/mingforge/ios-rules/main/scripts/" \
        "fmz200/Scripts/cnftp.js" in new_text
    assert "raw.githubusercontent.com/fmz200/wool_scripts" not in new_text
    # The URL-REGEX pattern itself is untouched.
    assert "^https?://api\\.example\\.com/v1/ads url reject" in new_text
    # Dedupe: the same canonical rule collapses.
    rules = generate.parse_text(
        "DOMAIN-SUFFIX,ads.example.com,REJECT\n"
        "DOMAIN-SUFFIX,ads.example.com,REJECT\n",
        generate.parse_canonical_line)
    assert len(rules) == 1
    # script-analyze-echo-response and script-response-header are
    # also script actions whose URLs must be collected/rewritten.
    urls2 = generate.collect_script_urls(
        "^https?://x\\.example\\.com/a url script-analyze-echo-response "
        "https://raw.githubusercontent.com/o/r/main/s.js\n"
        "^https?://y\\.example\\.com/b url script-response-header "
        "https://raw.githubusercontent.com/o/r/main/t.js\n")
    assert urls2 == {
        "https://raw.githubusercontent.com/o/r/main/s.js",
        "https://raw.githubusercontent.com/o/r/main/t.js",
    }, urls2
    print("test_rewrite_dedupe_and_url_rewrite: PASS")


def test_bad_upstream_graceful():
    """A bad upstream URL is a warning, not a crash: fetch_text
    returns None and the build keeps previous output."""
    bad = generate.fetch_text(
        "https://raw.githubusercontent.com/does-not-exist-xyz/nope/main/x.txt",
        timeout=10)
    assert bad is None
    # parse of an empty/failed fetch yields no rules; build in offline
    # mode still succeeds and is idempotent.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "custom").mkdir()
        (root / "custom" / "X.list").write_text(
            "DOMAIN-SUFFIX,keep.example.com,REJECT\n", encoding="utf-8")
        m = generate.build(root, Path(tmp) / "upstream", skip_base=True,
                           skip_upstream=True, skip_freshness=True)
        assert (root / "rule" / "QuantumultX" / "X.list").exists()
        print("test_bad_upstream_graceful: PASS")


def test_mitm_section():
    """A rewrite rule with a URL pattern produces a snippet whose
    [mitm] section contains the pattern's hostname. Escaped slashes
    (`\\/`) in the pattern are handled, and the script URL's host is
    never listed as a MITM hostname."""
    text = (
        "^https?://ad\\.example\\.com/api/ad url script-response-body "
        "https://raw.githubusercontent.com/fmz200/wool_scripts/main/"
        "Scripts/x.js\n"
        "^https?://track\\.other\\.org/v1/pixel url reject\n"
        "^https?:\\/\\/esc\\.example\\.cn\\/ad\\/get url script-response-body "
        "https://raw.githubusercontent.com/ddgksf2013/Scripts/master/y.js\n"
        "hostname = static.example.net\n"
    )
    hosts = generate.extract_mitm_hostnames(text)
    assert "ad.example.com" in hosts, hosts
    assert "track.other.org" in hosts, hosts
    assert "esc.example.cn" in hosts, hosts
    assert "static.example.net" in hosts, hosts
    assert "raw.githubusercontent.com" not in hosts, hosts
    out = generate._ensure_mitm_section(text, hosts)
    assert "[mitm]" in out
    mitm = out.split("[mitm]", 1)[1]
    for h in ("ad.example.com", "track.other.org", "static.example.net",
              "esc.example.cn"):
        assert h in mitm, mitm
    assert "raw.githubusercontent.com" not in mitm
    # Existing [mitm] is merged, not duplicated.
    out2 = generate._ensure_mitm_section(out, {"extra.example.com"})
    assert out2.count("[mitm]") == 1
    assert "extra.example.com" in out2.split("[mitm]", 1)[1]
    assert "ad.example.com" in out2.split("[mitm]", 1)[1]
    # Exactly one hostname line: the bare upstream line is folded
    # into [mitm], and long lists are not wrapped over repeated
    # hostname keys (QX would keep only one chunk).
    import re as _re
    assert len(_re.findall(r"(?im)^hostname\s*=", out)) == 1, out
    many = {f"h{i}.example.com" for i in range(20)}
    out3 = generate._ensure_mitm_section(text, many)
    assert len(_re.findall(r"(?im)^hostname\s*=", out3)) == 1, out3
    for h in many:
        assert h in out3.split("[mitm]", 1)[1]
    print("test_mitm_section: PASS")


def test_v2fly_include_expansion():
    """v2fly `include:` directives expand recursively (cycle-safe)
    into the full domain set."""
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp)
        (data / "apple").write_text(
            "include:apple-music\ninclude:icloud\napple.com\n",
            encoding="utf-8")
        (data / "apple-music").write_text(
            "music.apple.com\n", encoding="utf-8")
        (data / "icloud").write_text(
            "include:apple\nicloud.com\n", encoding="utf-8")
        domains = generate.resolve_v2fly_category(data, "apple")
        values = {v for (_k, v) in domains}
        assert "apple.com" in values
        assert "music.apple.com" in values
        assert "icloud.com" in values
        # full: and keyword: kinds are honoured.
        (data / "x").write_text("full:exact.example.com\nkeyword:adword\n",
                                encoding="utf-8")
        d2 = generate.resolve_v2fly_category(data, "x")
        assert ("DOMAIN", "exact.example.com") in d2
        assert ("DOMAIN-KEYWORD", "adword") in d2
        print("test_v2fly_include_expansion: PASS")


def test_service_policy_detection():
    """The dominant action of a QX service file is its policy
    (service name); Surge/Clash files carry no action."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        qx = root / "rule" / "QuantumultX" / "Apple"
        qx.mkdir(parents=True)
        (qx / "Apple.list").write_text(
            "# NAME: Apple\nHOST,a.example.com,Apple\n"
            "HOST-SUFFIX,apple.com,Apple\n", encoding="utf-8")
        _raw, existing, action = generate.read_service_file(
            qx / "Apple.list", "QuantumultX")
        assert action == "Apple", action
        assert ("DOMAIN-SUFFIX", "apple.com") in existing
        surge = root / "rule" / "Surge" / "Apple"
        surge.mkdir(parents=True)
        (surge / "Apple.list").write_text(
            "DOMAIN-SUFFIX,apple.com\n", encoding="utf-8")
        _r2, _e2, action2 = generate.read_service_file(
            surge / "Apple.list", "Surge")
        assert action2 == "", action2
        # Auto-section strip/replace keeps hand-tuned lines.
        raw = ["HOST,a.example.com,Apple", "", generate.AUTO_BEGIN,
               "HOST-SUFFIX,old.example.com,Apple", generate.AUTO_END, ""]
        stripped = generate.strip_auto_section(raw)
        assert "HOST,a.example.com,Apple" in stripped
        assert not any("old.example.com" in l for l in stripped)
        print("test_service_policy_detection: PASS")


def test_extra_layer():
    """v2fly long-tail services go to rule/Extra/<Platform>/<Bucket>/,
    normalized duplicates merge into the main service, and stale
    auto-added directories are cleaned up safely."""
    assert generate.normalize_service_name("apple-music") == "applemusic"
    assert generate.normalize_service_name("AppleMusic") == "applemusic"
    assert generate.normalize_service_name("sf-express") == \
        generate.normalize_service_name("SFExpress")
    assert generate.extra_bucket("mongodb") == "M"
    assert generate.extra_bucket("115") == "0-9"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        upstream = Path(tmp) / "upstream"
        qx = root / "rule" / "QuantumultX"
        for name in ("AppleMusic", "Netflix"):
            d = qx / name
            d.mkdir(parents=True)
            (d / (name + ".list")).write_text(
                f"# NAME: {name}\nHOST-SUFFIX,example.com,{name}\n",
                encoding="utf-8")
        # Pre-Extra layout leftover: auto-added dir in flat QX.
        old = qx / "mongodb"
        old.mkdir(parents=True)
        (old / "mongodb.list").write_text(
            "# NAME: mongodb\n"
            "# AUTHOR: v2fly/domain-list-community (auto-added)\n"
            "HOST-SUFFIX,mongodb.com,Proxy\n", encoding="utf-8")
        data = upstream / "v2fly" / "data"
        data.mkdir(parents=True)
        (data / "apple-music").write_text("music.apple.com\n",
                                          encoding="utf-8")
        (data / "mongodb").write_text("mongodb.com\nmongodb.org\n",
                                      encoding="utf-8")
        (data / "115").write_text("115.com\n", encoding="utf-8")
        (data / "category-ads").write_text("ads.example.com\n",
                                           encoding="utf-8")
        stats = generate.merge_freshness(root, upstream)
        # Main layer untouched in shape; long-tail migrated out.
        # + the two curated static long-tail services (Brave /
        # BuBeiDanCi), which need no upstream clone.
        assert sorted(d.name for d in qx.iterdir() if d.is_dir()) == \
            ["AppleMusic", "Brave", "BuBeiDanCi", "Netflix"]
        # Normalized duplicate merged into the main service.
        apple = (qx / "AppleMusic" / "AppleMusic.list").read_text(
            encoding="utf-8")
        assert "music.apple.com" in apple
        assert not (root / "rule" / "Extra" / "QuantumultX" / "A"
                    / "apple-music").exists()
        # Extra services exist on every routing platform, bucketed.
        for platform in generate.EXTRA_PLATFORMS:
            mongo = (root / "rule" / "Extra" / platform / "M"
                     / "mongodb" / "mongodb.list")
            assert mongo.is_file(), mongo
            text = mongo.read_text(encoding="utf-8")
            assert "mongodb.com" in text
            assert "Extra" in text
            if platform == "QuantumultX":
                assert "HOST-SUFFIX,mongodb.com,Proxy" in text
            elif platform == "Clash":
                assert "DOMAIN-SUFFIX,mongodb.com" in text
                assert ",Proxy" not in text
            digit = (root / "rule" / "Extra" / platform / "0-9"
                     / "115" / "115.list")
            assert digit.is_file(), digit
        assert not (root / "rule" / "Extra" / "AdGuard").exists()
        assert stats["new_services"] == 4, stats  # 2 Extra + 2 static
        # Stale cleanup: category vanishes upstream -> Extra removed,
        # main services never touched.
        (data / "mongodb").unlink()
        generate.merge_freshness(root, upstream)
        assert not (root / "rule" / "Extra" / "QuantumultX" / "M"
                    / "mongodb").exists()
        assert (qx / "Netflix" / "Netflix.list").is_file()
        print("test_extra_layer: PASS")


def test_secret_exclusion():
    """A file embedding a hardcoded credential is flagged and must
    never be mirrored into scripts/."""
    good = b"const x = $.getdata('mykey');\n"
    bad = b"const SECRET = 'AbCdEfGh12345678';\n"
    assert not generate.looks_like_secret(good)
    assert generate.looks_like_secret(bad)
    print("test_secret_exclusion: PASS")



def test_convert_clients():
    import convert_clients as cc
    parsed = cc.parse_canonical(
        "host-suffix, ads.example.com, reject\n"
        "^https:\\/\\/api\\.example\\.com\\/ad url reject-dict\n"
        "^https:\\/\\/api\\.example\\.com\\/x url "
        "script-response-body https://example.com/s.js\n"
        "[mitm]\nhostname = api.example.com\n")
    assert len(parsed["host"]) == 1
    assert len(parsed["url"]) == 2
    surge, dropped = cc.convert_rewrite(
        "Surge", "T", parsed, "rewrite/T.snippet")
    assert "[URL Rewrite]" in surge
    assert "type=http-response" in surge
    assert dropped == 0
    egern, dropped = cc.convert_rewrite(
        "Egern", "T", parsed, "rewrite/T.snippet")
    assert "reject-dict" in egern
    assert dropped == 1  # script API incompatible
    clash, dropped = cc.convert_rewrite(
        "Mihomo", "T", parsed, "rewrite/T.snippet")
    assert "DOMAIN-SUFFIX,ads.example.com" in clash
    assert dropped == 2  # no MITM


def test_convert_filter_render():
    import convert_clients as cc
    host = [("DOMAIN-SUFFIX", "ads.example.com", "reject"),
            ("USER-AGENT", "BadBot*", "reject")]
    text, dropped = cc.render_host("AdGuard", "T", host, [])
    assert "||ads.example.com^" in text
    assert dropped == 1
    text, dropped = cc.render_host("Loon", "T", host, [])
    assert "DOMAIN-SUFFIX,ads.example.com,REJECT" in text
    assert dropped == 0


def test_zenmo_auto_discovery():
    with tempfile.TemporaryDirectory() as td:
        zen = Path(td)
        (zen / "NewApp.snippet").write_text(
            "#!name = 新App净化\n^https://a\\.example\\.com/ad "
            "url reject\n", encoding="utf-8")
        (zen / "foo_vip.snippet").write_text(
            "#!name = Foo解锁会员\n^https://a\\.example\\.com "
            "url reject\n", encoding="utf-8")
        (zen / "Bar.snippet").write_text(
            "#!name = Bar\n^https://a\\.example\\.com url "
            "jsonjq-response-body '.data.level = 20'\n",
            encoding="utf-8")
        (zen / "KuAn.snippet").write_text(
            "#!name = 酷安净化\n^https://a\\.example\\.com/ad "
            "url reject\n", encoding="utf-8")
        assert generate.zenmo_snippets(zen) == ["NewApp.snippet"]


def test_xingjiu_auto_discovery():
    with tempfile.TemporaryDirectory() as td:
        xj = Path(td)
        (xj / "Walmart").mkdir()
        (xj / "Walmart" / "Walmart.plugin").write_text(
            "#!name = 沃尔玛去广告\n#!author = 杏九\n"
            "[Script]\nhttp-response ^https://a\\.example\\.com/ad "
            "script-path=https://raw.githubusercontent.com/"
            "xingjiu29/Walmart/main/Walmart.js\n", encoding="utf-8")
        (xj / "KFC").mkdir()
        (xj / "KFC" / "KFC").write_text(
            "#!name = 肯德基去广告\n[Rule]\n"
            "DOMAIN,ads.example.com,REJECT\n", encoding="utf-8")
        (xj / "FooVip").mkdir()
        (xj / "FooVip" / "Foo.plugin").write_text(
            "#!name = Foo解锁会员\n[Rule]\n"
            "DOMAIN,a.example.com,REJECT\n", encoding="utf-8")
        (xj / "Bar").mkdir()
        (xj / "Bar" / "Bar.plugin").write_text(
            "#!name = Bar去广告\n[Script]\n"
            "http-response ^https://a\\.example\\.com "
            "script-path=https://example.com/b.js\n"
            "# level = 20 in a comment is fine\n", encoding="utf-8")
        mods = generate.xingjiu_modules(xj)
        assert [(m["repo"], m["app"], m["platform"])
                for m in mods] == [
            ("Bar", "Bar", "Loon"),
            ("KFC", "肯德基", "Loon"),
            ("Walmart", "沃尔玛", "Loon")], mods


def test_merge_flat_newest_wins():
    import build_site as bs
    import json as _json
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "tools").mkdir()
        (root / "tools" / "freshness.json").write_text(_json.dumps({
            "rewrite/YouTube.snippet": {"date": "2026-12-12"},
            "rewrite/Youtube-ZenmoFeiShi.snippet":
                {"date": "2026-12-16"},
            "rewrite/YoutubeAds.conf": {"date": "2026-06-15"},
        }), encoding="utf-8")
        def entry(name, path):
            return {"name": name, "path": path, "rules": 1,
                    "desc": "", "types": [], "mitm": 1,
                    "files": {"QuantumultX": {"path": path,
                                               "rules": 1}}}
        merged = bs.merge_flat([
            entry("YouTube", "rewrite/YouTube.snippet"),
            entry("Youtube-ZenmoFeiShi",
                  "rewrite/Youtube-ZenmoFeiShi.snippet"),
            entry("YoutubeAds", "rewrite/YoutubeAds.conf"),
        ], root)
        assert len(merged) == 1
        assert merged[0]["name"] == "YouTube"
        qx = merged[0]["files"]["QuantumultX"]
        assert [v["path"] for v in qx] == [
            "rewrite/Youtube-ZenmoFeiShi.snippet"]


def test_merge_flat_fuller_variant_first():
    """Card click copies variants[0]: the fuller variant leads.

    58汽车 regression: rewrite .snippet had 2 rules, filter
    .list 31, yet the snippet led and was the default copy.
    Ties keep the upstream preference (xingjiu29 > rewrite >
    filter); a smaller xingjiu29 variant no longer leads."""
    import build_site as bs

    def entry(name, path, rules, platform="QuantumultX"):
        return {"name": name, "path": path, "rules": rules,
                "desc": "", "types": [], "mitm": 2,
                "files": {platform: {"path": path, "rules": rules}}}

    merged = bs.merge_flat([
        entry("58汽车", "rewrite/58汽车.snippet", 2),
        entry("58汽车", "filter/58汽车.list", 31),
    ])
    qx = merged[0]["files"]["QuantumultX"]
    assert [v["path"] for v in qx] == [
        "filter/58汽车.list", "rewrite/58汽车.snippet"], qx

    # Tie: rewrite/ still leads filter/ .list.
    merged = bs.merge_flat([
        entry("Tie", "filter/Tie.list", 5),
        entry("Tie", "rewrite/Tie.snippet", 5),
    ])
    qx = merged[0]["files"]["QuantumultX"]
    assert qx[0]["path"] == "rewrite/Tie.snippet", qx

    # Smaller xingjiu29 native variant yields to the fuller one;
    # at equal size it still leads.
    merged = bs.merge_flat([
        entry("华住会", "rewrite/Surge/华住会-xingjiu29.sgmodule",
              3, "Surge"),
        entry("华住会", "rewrite/Surge/华住会.sgmodule", 6, "Surge"),
    ])
    surge = merged[0]["files"]["Surge"]
    assert surge[0]["rules"] == 6, surge
    merged = bs.merge_flat([
        entry("华住会", "rewrite/Surge/华住会.sgmodule", 3, "Surge"),
        entry("华住会", "rewrite/Surge/华住会-xingjiu29.sgmodule",
              3, "Surge"),
    ])
    surge = merged[0]["files"]["Surge"]
    assert "-xingjiu29." in surge[0]["path"], surge


def test_variant_author_labels():
    """Multi-variant chips carry the author/source: filename
    suffix for xingjiu29/ZenmoFeiShi, generated header otherwise
    (fmz200 native split, ddgksf2013 .conf and .list). Unknown
    headers yield "" (no guessed label)."""
    import build_site as bs
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        cases = {
            "rewrite/Surge/亚朵开屏.sgmodule":
                "# 亚朵开屏 (Surge, upstream-native "
                "fmz200/wool_scripts)\n#!author=奶思\n",
            "rewrite/Surge/亚朵-xingjiu29.sgmodule":
                "# 亚朵 (Surge, upstream-native xingjiu29/Atour)\n",
            "rewrite/华住会.snippet":
                "# 华住会 (rewrite)\n"
                "# Source: https://github.com/xingjiu29/H-Would-Group\n",
            "rewrite/MT-ZenmoFeiShi.snippet":
                "# MT (rewrite)\n"
                "# Source: https://github.com/ZenmoFeiShi/Qx\n",
            "rewrite/AmapAds.conf":
                "# AmapAds (ddgksf2013/Rewrite AdBlock/AmapAds.conf )\n",
            "filter/WeChat.list":
                "# WeChat (ad-blocking, QX format)\n"
                "# Sources: ddgksf2013/Filter/WeChat.list\n",
            "filter/Soul.list":
                "# Soul (ad-blocking, QX format)\n"
                "# Sources: fmz200/wool_scripts filter.list; "
                "fmz200/wool_scripts filter/soul.list\n",
            "rewrite/Mystery.snippet": "# Mystery\n",
        }
        for rel, text in cases.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        got = {rel: bs.variant_author(root, rel) for rel in cases}
        assert got == {
            "rewrite/Surge/亚朵开屏.sgmodule": "fmz200",
            "rewrite/Surge/亚朵-xingjiu29.sgmodule": "杏九",
            "rewrite/华住会.snippet": "杏九",
            "rewrite/MT-ZenmoFeiShi.snippet": "怎么肥事",
            "rewrite/AmapAds.conf": "ddgksf2013",
            "filter/WeChat.list": "ddgksf2013",
            "filter/Soul.list": "fmz200",
            "rewrite/Mystery.snippet": "",
        }, got
        # Author rides the compact index as the variant tuple's
        # third element; the page JS renders it on the chip.
        index = {"updated": 1, "repo": "r", "raw_base": "a",
                 "cdn_base": "b", "platforms": [], "counts": {},
                 "rule": [], "rewrite": [], "icons": [],
                 "filter": [{
                     "name": "亚朵", "path": "rewrite/亚朵.snippet",
                     "rules": 2, "mitm": 1,
                     "files": {"Surge": [
                         {"path": "rewrite/Surge/亚朵-xingjiu29.sgmodule",
                          "rules": 2, "author": "杏九"},
                         {"path": "rewrite/Surge/亚朵开屏.sgmodule",
                          "rules": 1, "author": "fmz200"}]}}]}
        compact = bs._compact(index)
        surge = compact["filter"][0][8][bs.PLATFORMS.index("Surge")]
        assert surge == [["!rewrite/Surge/亚朵-xingjiu29.sgmodule",
                          2, "杏九"],
                         ["!rewrite/Surge/亚朵开屏.sgmodule",
                          1, "fmz200"]], surge
        assert "x.author" in bs.INDEX_HTML


def test_refinement_overlay():
    """ACL4SSR/LM-Firefly/Semporia/QuixoticHeart per-service lists
    overlay main services; aggregates and IP-ASN never land."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        upstream = Path(tmp) / "upstream"
        qx = root / "rule" / "QuantumultX"
        for name in ("TikTok", "Advertising", "Disney"):
            d = qx / name
            d.mkdir(parents=True)
            (d / (name + ".list")).write_text(
                f"# NAME: {name}\nHOST-SUFFIX,example.com,{name}\n",
                encoding="utf-8")
        acl = upstream / "acl4ssr" / "Clash" / "Ruleset"
        acl.mkdir(parents=True)
        (acl / "TikTok.list").write_text(
            "DOMAIN-KEYWORD,tiktokcdn\nIP-ASN,12345\n"
            "DOMAIN-SUFFIX,capcutcdn-us.com\n", encoding="utf-8")
        (acl / "DisneyPlus.list").write_text(
            "DOMAIN-SUFFIX,disney.example.com\n", encoding="utf-8")
        sem = upstream / "semporia" / "Filter"
        sem.mkdir(parents=True)
        (sem / "Advertising.list").write_text(
            "HOST-SUFFIX,ads.example.com,Advertising\n",
            encoding="utf-8")
        # AI batch: VPSDance surge list + all.list -> Copilot,
        # jinxinkai YAML payload -> Gemini, fmz200 AI.list -> Ai.
        for name in ("Copilot", "Gemini", "Ai"):
            d = qx / name
            d.mkdir(parents=True)
            (d / (name + ".list")).write_text(
                f"# NAME: {name}\nHOST-SUFFIX,example.com,{name}\n",
                encoding="utf-8")
        vps = upstream / "vpsdance" / "rules" / "surge"
        vps.mkdir(parents=True)
        (vps / "all.list").write_text(
            "DOMAIN-SUFFIX,ai-aggregate.example.com\n",
            encoding="utf-8")
        (vps / "meta.list").write_text(
            "DOMAIN-SUFFIX,facebook.example.com\n", encoding="utf-8")
        jin = upstream / "jinxinkai"
        jin.mkdir(parents=True)
        (jin / "Gemini.yaml").write_text(
            "payload:\n  - DOMAIN-SUFFIX,gemini.example.com\n",
            encoding="utf-8")
        fmz = upstream / "fmz200" / "Loon" / "rule"
        fmz.mkdir(parents=True)
        (fmz / "AI.list").write_text(
            "DOMAIN-SUFFIX,fmz-ai.example.com\n", encoding="utf-8")
        stats = generate.merge_freshness(root, upstream,
                                         include_v2fly=False)
        tiktok = (qx / "TikTok" / "TikTok.list").read_text(
            encoding="utf-8")
        assert "HOST-KEYWORD,tiktokcdn,TikTok" in tiktok
        assert "capcutcdn-us.com" in tiktok
        assert "IP-ASN" not in tiktok
        disney = (qx / "Disney" / "Disney.list").read_text(
            encoding="utf-8")
        assert "disney.example.com" in disney
        ads = (qx / "Advertising" / "Advertising.list").read_text(
            encoding="utf-8")
        assert "ads.example.com" not in ads
        copilot = (qx / "Copilot" / "Copilot.list").read_text(
            encoding="utf-8")
        assert "ai-aggregate.example.com" in copilot
        assert "facebook.example.com" not in copilot
        gemini = (qx / "Gemini" / "Gemini.list").read_text(
            encoding="utf-8")
        assert "gemini.example.com" in gemini
        ai = (qx / "Ai" / "Ai.list").read_text(encoding="utf-8")
        assert "fmz-ai.example.com" in ai
        assert stats["refinement_services"] == 5, stats
    print("test_refinement_overlay: PASS")


def test_clash_plain_variants():
    """_Domain/_IP (domain/ipcidr behavior) variants: plain lines
    parse back, the freshness merge writes only plain notation
    into them, and a polluted typed AUTO-MERGED section left by
    an older generator is stripped."""
    cases = {
        "example.com": ("DOMAIN", "example.com"),
        ".example.com": ("DOMAIN-SUFFIX", "example.com"),
        "+.example.com": ("DOMAIN-SUFFIX", "example.com"),
        "  - 'example.com'": ("DOMAIN", "example.com"),
        "  - '+.example.com'": ("DOMAIN-SUFFIX", "example.com"),
        "1.2.3.0/24": ("IP-CIDR", "1.2.3.0/24"),
        "  - '2001:db8::/32'": ("IP-CIDR6", "2001:db8::/32"),
    }
    for line, want in cases.items():
        rule = generate.parse_clash_line(line)
        assert rule is not None and (rule.kind, rule.value) == want, \
            (line, rule)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "repo"
        upstream = Path(tmp) / "upstream"
        qx = root / "rule" / "QuantumultX" / "Netflix"
        qx.mkdir(parents=True)
        (qx / "Netflix.list").write_text(
            "# NAME: Netflix\nHOST-SUFFIX,netflix.com,Netflix\n",
            encoding="utf-8")
        clash = root / "rule" / "Clash" / "Netflix"
        clash.mkdir(parents=True)
        (clash / "Netflix.list").write_text(
            "DOMAIN-SUFFIX,netflix.com\n", encoding="utf-8")
        # Polluted _IP variant: typed lines in the AUTO section.
        (clash / "Netflix_IP.txt").write_text(
            "# NAME: Netflix\n103.87.204.0/22\n\n"
            + generate.AUTO_BEGIN + "\n"
            "DOMAIN,e13252.example.net\n"
            "IP-CIDR,103.87.204.0/22\n"
            + generate.AUTO_END + "\n", encoding="utf-8")
        (clash / "Netflix_Domain.txt").write_text(
            "# NAME: Netflix\nexact.example.com\n.netflix.com\n",
            encoding="utf-8")
        acl = upstream / "acl4ssr" / "Clash" / "Ruleset"
        acl.mkdir(parents=True)
        (acl / "Netflix.list").write_text(
            "DOMAIN,new.example.com\n"
            "DOMAIN-SUFFIX,fresh.example.com\n"
            "DOMAIN-KEYWORD,netflixcdn\n"
            "IP-CIDR,203.0.113.0/24\n"
            "IP-CIDR,103.87.204.0/22\n", encoding="utf-8")
        generate.merge_freshness(root, upstream, include_v2fly=False)
        ip = (clash / "Netflix_IP.txt").read_text(encoding="utf-8")
        assert "DOMAIN," not in ip and "IP-CIDR," not in ip, ip
        assert ip.count("103.87.204.0/22") == 1, ip
        assert "203.0.113.0/24" in ip, ip
        dom = (clash / "Netflix_Domain.txt").read_text(
            encoding="utf-8")
        assert "\nnew.example.com\n" in dom, dom
        assert ".new.example.com" not in dom, dom
        assert ".fresh.example.com" in dom, dom
        assert "netflixcdn" not in dom, dom
        assert "203.0.113" not in dom, dom
    print("test_clash_plain_variants: PASS")


if __name__ == "__main__":
    test_parse_and_emit_all_platforms()
    test_qx_and_clash_parsers()
    test_abp_parser_domain_only()
    test_dedupe_and_sort()
    test_build_offline_custom_only()
    test_fmz200_split_by_app()
    test_qx_filter_syntax()
    test_rewrite_dedupe_and_url_rewrite()
    test_bad_upstream_graceful()
    test_mitm_section()
    test_v2fly_include_expansion()
    test_service_policy_detection()
    test_extra_layer()
    test_secret_exclusion()
    test_convert_clients()
    test_convert_filter_render()
    test_zenmo_auto_discovery()
    test_xingjiu_auto_discovery()
    test_merge_flat_newest_wins()
    test_merge_flat_fuller_variant_first()
    test_variant_author_labels()
    test_refinement_overlay()
    test_clash_plain_variants()
    print("ALL TESTS PASSED")



def test_nekosayax_qx_adaptation():
    text = (
        "#!name=斗鱼去广告\n#!arguments=隐藏页签:0\n"
        "[Rule]\nDOMAIN,srflx.douyucdn.cn,REJECT,pre-matching\n"
        "AND,((DEST-PORT,18000),(PROTOCOL,STUN)),REJECT\n"
        "[Map Local]\n^https://rtbapi\\.douyucdn\\.cn/ad "
        'data-type=text data="{\\"error\\":0}" status-code=200\n'
        "[Body Rewrite]\nhttp-response-jq ^https://a\\.example\\.com/x "
        "'if \"{{{隐藏页签}}}\" == \"1\" then .data = [] end'\n"
        "[Script]\ncfg = type=http-response,"
        "pattern=^https://venus\\.douyucdn\\.cn/cfg,requires-body=1,"
        "script-path=https://codeberg.org/x/config.js\n"
        "[MITM]\nhostname = %APPEND% a.example.com\n")
    lines, hosts = generate._neko_qx_from_surge(
        text, "https://example.com/ordiluna-douyu-config.js")
    assert "host, srflx.douyucdn.cn, reject" in lines
    assert not any("STUN" in ln for ln in lines)
    assert any("script-echo-response" in ln for ln in lines)
    assert any('jsonjq-response-body \'if "0" == "1"' in ln
               for ln in lines)
    assert any("script-response-body" in ln for ln in lines)
    assert hosts == {"a.example.com"}
    # Allowlist only: unlock/check-in modules never imported.
    assert set(generate.NEKO_APPS) == {"Tieba", "Douyu"}
