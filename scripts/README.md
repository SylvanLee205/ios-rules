# scripts/

JS scripts referenced by the rewrite rules, mirrored here so
the rewrite rules point at this repo. Laid out flat by app;
each file's header comment records its upstream source.
Same-named scripts from different sources carry a source
suffix (e.g. `555Ad.js` / `555Ad-ddgksf2013.js`); the full
mapping is in `tools/script-map.json`. Files containing a
hardcoded secret are excluded (see tools/generate.py
`looks_like_secret`); rewrite rules that point at an
excluded script keep their original URL.

Subscribe a script with this repo's raw address, e.g.:

    https://raw.githubusercontent.com/mingforge/ios-rules/main/scripts/cnftp.js
