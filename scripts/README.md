# scripts/

JS scripts referenced by the rewrite rules, mirrored here so
the rewrite rules point at this repo (not at the authors').

- `fmz200/` -- fmz200/wool_scripts (Scripts/ + QuantumultX/scripts/)
- `ddgksf2013/` -- ddgksf2013/Scripts
- `third-party/<owner>/<repo>/...` -- every other repo the rewrite rules point at

Same-named scripts from different sources never overwrite
each other: they live in different source directories.
Files containing a hardcoded secret are excluded (see
tools/generate.py `looks_like_secret`); rewrite rules that
point at an excluded script keep their original URL.

Subscribe a script with this repo's raw address, e.g.:

    https://raw.githubusercontent.com/mingforge/ios-rules/main/scripts/fmz200/Scripts/cnftp.js
