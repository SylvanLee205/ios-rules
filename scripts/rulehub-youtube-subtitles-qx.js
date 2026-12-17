/*
 * RuleHub YouTube 双语字幕 (Quantumult X)
 * 思路源自 Hey-sayiwanna/YouTube-Bilingual-Subtitles-Surge 的长视频分工:
 *   - 1 小时内: 分批谷歌逐句翻译 (分段并发, 带总预算)
 *   - 1 小时以上: 先并行取 YouTube 官方机翻 (tlang=zh-Hans) 全轨兜底,
 *     谷歌只在 5.5 秒预算内翻前段并覆盖, 其余用官方机翻补齐,
 *     避免几小时字幕逐句翻译转圈/超时 (上游 v46/v47 的修法)。
 * 本文件为 QX 独立实现 (srv3 解析/写回), 非上游 bundle 移植。
 * 同一文件双模式: 无 $response = timedtext 请求头模式 (去掉 tlang 取原文),
 * 有 $response = timedtext 响应模式 (生成双语)。
 */
(function () {
  var START = Date.now();
  var LONG_MINUTES = 60;
  var LONG_GOOGLE_BUDGET_MS = 5500;
  var SHORT_BUDGET_MS = 20000;
  var BATCH_CUES = 50;
  var BATCH_CHARS = 3800;
  var CONCURRENCY = 6;

  function parseQuery(url) {
    var q = {};
    var i = url.indexOf("?");
    if (i < 0) return q;
    url.slice(i + 1).split("&").forEach(function (kv) {
      var e = kv.indexOf("=");
      if (e > 0) q[decodeURIComponent(kv.slice(0, e))] = decodeURIComponent(kv.slice(e + 1).replace(/\+/g, " "));
    });
    return q;
  }
  function isChineseLang(lang) {
    return /^(zh|cmn|yue|wuu|nan|hak|gan|hsn|cdo)([-_]|$)/i.test(lang || "");
  }

  /* ---------- 请求头模式: 去掉自动翻译 tlang, 取回原文轨 ---------- */
  if (typeof $response === "undefined") {
    try {
      var url = $request.url;
      var q = parseQuery(url);
      if (q.tlang && /^zh([-_]|$)/i.test(q.tlang) && !isChineseLang(q.lang)) {
        var path = url.replace(/^https?:\/\/[^/]+/, "").replace(/([?&])tlang=[^&]*&?/, "$1").replace(/[?&]$/, "");
        $done({ path: path });
        return;
      }
    } catch (e) {}
    $done({});
    return;
  }

  /* ---------- 响应模式 ---------- */
  var body = $response.body || "";
  var reqUrl = $request.url;
  var query = parseQuery(reqUrl);
  if (body.indexOf("<timedtext") < 0 || isChineseLang(query.lang)) { $done({}); return; }

  function decodeEntities(s) {
    return s.replace(/&#x([0-9a-fA-F]+);/g, function (_, h) { return String.fromCharCode(parseInt(h, 16)); })
      .replace(/&#(\d+);/g, function (_, d) { return String.fromCharCode(parseInt(d, 10)); })
      .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&apos;/g, "'")
      .replace(/&amp;/g, "&");
  }
  function escapeXml(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  // 解析 srv3 段落: 保留每段原始开标签与位置, 只替换内文
  function parseCues(xml) {
    var cues = [];
    var re = /<p(\s[^>]*)?>([\s\S]*?)<\/p>/g;
    var m;
    while ((m = re.exec(xml)) !== null) {
      var attrs = m[1] || "";
      var t = /[\s]t="(\d+)"/.exec(attrs);
      var inner = m[2];
      var text = decodeEntities(inner.replace(/<br\s*\/?>/g, "\n").replace(/<[^>]+>/g, ""))
        .replace(/[ \t]+\n/g, "\n").trim();
      cues.push({ start: t ? parseInt(t[1], 10) : 0, attrs: attrs, inner: inner, text: text,
                  segmented: inner.indexOf("<s") >= 0, index: m.index, full: m[0] });
    }
    return cues;
  }

  var cues = parseCues(body);
  var translatable = cues.filter(function (c) { return c.text && /[A-Za-z\u3040-\u30ff\uac00-\ud7af]/.test(c.text); });
  if (!translatable.length) { $done({}); return; }
  var lastStart = cues.length ? cues[cues.length - 1].start : 0;
  var isLong = lastStart >= LONG_MINUTES * 60000;

  function fetchText(url, timeoutMs) {
    return Promise.race([
      $task.fetch({ url: url, method: "GET", headers: { "User-Agent": "Mozilla/5.0" } })
        .then(function (r) { return (r.statusCode === 200) ? r.body : null; })
        .catch(function () { return null; }),
      new Promise(function (res) { setTimeout(function () { res(null); }, timeoutMs); })
    ]);
  }

  // YouTube 官方机翻全轨 (长视频兜底, 与谷歌翻译并行取)
  function nativePromise() {
    var u = reqUrl.replace(/([?&])tlang=[^&]*&?/, "$1").replace(/[?&]$/, "");
    u += (u.indexOf("?") >= 0 ? "&" : "?") + "tlang=zh-Hans";
    return fetchText(u, 12000).then(function (xml) {
      if (!xml || xml.indexOf("<timedtext") < 0) return null;
      var map = {};
      parseCues(xml).forEach(function (c) { if (c.text) map[c.start] = c.text; });
      // 校验确实是中文, 防 tlang 被剥后拿到原文
      var sample = Object.keys(map).slice(0, 20).map(function (k) { return map[k]; }).join("");
      if (!/[\u4e00-\u9fff]/.test(sample)) return null;
      return map;
    });
  }

  // 谷歌翻译一批 (多句以换行拼接, 行数对不上整批放弃)
  function googleBatch(batch) {
    var text = batch.map(function (c) { return c.text.replace(/\n/g, " "); }).join("\n");
    var url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=zh-CN&dt=t&q=" +
      encodeURIComponent(text);
    return fetchText(url, 8000).then(function (raw) {
      if (!raw) return null;
      try {
        var data = JSON.parse(raw);
        var out = (data[0] || []).map(function (seg) { return seg[0] || ""; }).join("");
        var lines = out.split("\n");
        if (lines.length !== batch.length) return null;
        var res = {};
        batch.forEach(function (c, i) { if (lines[i].trim()) res[c.start + "|" + c.index] = lines[i].trim(); });
        return res;
      } catch (e) { return null; }
    });
  }

  function googleSegmented(list, budgetMs) {
    var batches = [];
    var cur = [], chars = 0;
    list.forEach(function (c) {
      if (cur.length >= BATCH_CUES || chars + c.text.length > BATCH_CHARS) { batches.push(cur); cur = []; chars = 0; }
      cur.push(c); chars += c.text.length + 1;
    });
    if (cur.length) batches.push(cur);
    var merged = {};
    var next = 0;
    function worker() {
      if (next >= batches.length || Date.now() - START > budgetMs) return Promise.resolve();
      var batch = batches[next++];
      return googleBatch(batch).then(function (res) {
        if (res) Object.keys(res).forEach(function (k) { merged[k] = res[k]; });
        return worker();
      });
    }
    var workers = [];
    for (var i = 0; i < Math.min(CONCURRENCY, batches.length); i++) workers.push(worker());
    return Promise.all(workers).then(function () { return merged; });
  }

  var nativeP = isLong ? nativePromise() : Promise.resolve(null);
  // 长视频谷歌只翻前段 (预算内能翻多少算多少), 短视频全翻
  var googleList = isLong ? translatable.slice(0, 600) : translatable;
  var googleP = googleSegmented(googleList, isLong ? LONG_GOOGLE_BUDGET_MS : SHORT_BUDGET_MS);

  Promise.all([nativeP, googleP]).then(function (results) {
    var native = results[0], google = results[1];
    if (!native && !Object.keys(google).length) {
      // 谷歌全挂时短视频也试一次官方机翻兜底
      return nativePromise().then(function (n) { finish(n, google); });
    }
    finish(native, google);
  }).catch(function () { $done({}); });

  function finish(native, google) {
    try {
      var out = body;
      // 从后往前替换, 保持索引有效
      for (var i = cues.length - 1; i >= 0; i--) {
        var c = cues[i];
        if (!c.text) continue;
        var zh = google[c.start + "|" + c.index] || (native && native[c.start]) || "";
        if (!zh || zh === c.text) continue;
        var combined = escapeXml(zh) + "&#x000A;" + escapeXml(c.text);
        var inner = c.segmented ? "<s>" + combined + "</s>" : combined;
        var replacement = "<p" + c.attrs + ">" + inner + "</p>";
        out = out.slice(0, c.index) + replacement + out.slice(c.index + c.full.length);
      }
      $done({ body: out });
    } catch (e) { $done({}); }
  }
})();
