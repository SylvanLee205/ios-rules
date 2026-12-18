/*
 * Ordiluna YouTube 双语字幕 (Quantumult X)
 * 思路源自 Hey-sayiwanna/YouTube-Bilingual-Subtitles-Surge 的长视频分工:
 *   - 1 小时内: 分批谷歌逐句翻译 (分段并发, 带总预算)
 *   - 1 小时以上: 先并行取 YouTube 官方机翻 (tlang=zh-Hans) 全轨兜底,
 *     谷歌只在预算内翻前段并覆盖, 其余用官方机翻补齐。
 * ASR 滚动字幕处理 (2026-12-17 修重叠/延迟):
 *   自动字幕的 srv3 是滚动窗: 每条 <p> 时长 4-8 秒、每 2-3 秒出一条,
 *   窗口 mh=2 只容两行, 原生靠逐词 <s t> 滚动显示。直接把每条改成
 *   中英两行会让相邻两条四行挤在两行窗里重叠。因此检测到 ASR 后
 *   按逐词时间戳把词流重组为不重叠的短句 (<=3.6 秒/44 字), 每句
 *   中英两行、时长截到下一句开始, 起始时间=首词时间, 不再滚动重叠,
 *   也不等整行说完才显示整句翻译。
 * 延迟: 全部网络请求受总截止时间约束 (长视频 6.5 秒), 不再被官方
 *   机翻轨的慢响应拖住字幕加载。
 * 本文件为 QX 独立实现 (srv3 解析/写回), 非上游 bundle 移植。
 * 同一文件双模式: 无 $response = timedtext 请求头模式 (去掉 tlang 取原文),
 * 有 $response = timedtext 响应模式 (生成双语)。
 */
(function () {
  var START = Date.now();
  var LONG_MINUTES = 60;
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
  function attr(attrs, name) {
    var m = new RegExp("[\\s]" + name + "=\"(\\d+)\"").exec(attrs);
    return m ? parseInt(m[1], 10) : null;
  }
  // 解析 srv3 段落, 含逐词 <s> 时间
  function parseCues(xml) {
    var cues = [];
    var re = /<p(\s[^>]*)?>([\s\S]*?)<\/p>/g;
    var m;
    while ((m = re.exec(xml)) !== null) {
      var attrs = m[1] || "";
      var inner = m[2];
      var text = decodeEntities(inner.replace(/<br\s*\/?>/g, "\n").replace(/<[^>]+>/g, ""))
        .replace(/[ \t]+\n/g, "\n").trim();
      var segs = [];
      var sre = /<s(\s[^>]*)?>([\s\S]*?)<\/s>/g;
      var sm;
      while ((sm = sre.exec(inner)) !== null) {
        var st = decodeEntities(sm[2].replace(/<[^>]+>/g, "")).trim();
        if (st) segs.push({ t: attr(sm[1] || "", "t") || 0, text: st });
      }
      cues.push({ start: attr(attrs, "t") || 0, dur: attr(attrs, "d"), attrs: attrs,
                  inner: inner, text: text, segs: segs, index: m.index, full: m[0] });
    }
    return cues;
  }

  var cues = parseCues(body).filter(function (c) { return c.text; });
  var translatable = cues.filter(function (c) { return /[A-Za-z\u3040-\u30ff\uac00-\ud7af]/.test(c.text); });
  if (!translatable.length) { $done({}); return; }
  var lastStart = cues.length ? cues[cues.length - 1].start : 0;
  var isLong = lastStart >= LONG_MINUTES * 60000;
  var DEADLINE = START + (isLong ? 6500 : 15000);

  // ASR 滚动检测: 多数条带逐词时间且与下一条时长重叠
  var segCount = 0, overlapCount = 0;
  cues.forEach(function (c, i) {
    if (c.segs.length > 1) segCount++;
    if (i + 1 < cues.length && c.dur && c.start + c.dur > cues[i + 1].start) overlapCount++;
  });
  var isASR = cues.length > 20 && segCount / cues.length > 0.5 && overlapCount / cues.length > 0.3;

  /* ASR: 词流重组为不重叠短句 */
  function buildGroups() {
    var words = [];
    cues.forEach(function (c) {
      if (c.segs.length) {
        c.segs.forEach(function (s) { words.push({ t: c.start + s.t, text: s.text }); });
      } else {
        words.push({ t: c.start, text: c.text });
      }
    });
    words.sort(function (a, b) { return a.t - b.t; });
    var groups = [];
    var cur = null;
    function flush() { if (cur && cur.words.length) groups.push(cur); cur = null; }
    words.forEach(function (w, i) {
      var next = words[i + 1];
      if (!cur) cur = { start: w.t, words: [], text: "" };
      cur.words.push(w);
      cur.text = cur.words.map(function (x) { return x.text; }).join(" ");
      var span = w.t - cur.start;
      var sentenceEnd = /[.!?。！？]["']?$/.test(w.text);
      var gap = next ? next.t - w.t : 99999;
      if ((sentenceEnd && span >= 1000) || cur.text.length >= 44 || span >= 3600 ||
          (gap > 1400 && span >= 1200) || gap > 2200) flush();
    });
    flush();
    groups.forEach(function (g, i) {
      var nextStart = i + 1 < groups.length ? groups[i + 1].start : null;
      var lastWord = g.words[g.words.length - 1].t;
      var end = lastWord + 1600;
      if (nextStart !== null) end = Math.min(end, nextStart - 40);
      if (end < g.start + 700) end = nextStart !== null ? Math.max(g.start + 300, nextStart - 40) : g.start + 700;
      g.dur = Math.max(300, end - g.start);
      g.index = i;
      delete g.words;
    });
    return groups.filter(function (g) { return /[A-Za-z\u3040-\u30ff\uac00-\ud7af]/.test(g.text); });
  }

  var units = isASR ? buildGroups() : translatable;
  if (!units.length) { $done({}); return; }

  function fetchText(url, timeoutMs) {
    var remain = DEADLINE - Date.now();
    if (remain <= 0) return Promise.resolve(null);
    timeoutMs = Math.min(timeoutMs, remain);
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
    return fetchText(u, 5500).then(function (xml) {
      if (!xml || xml.indexOf("<timedtext") < 0) return null;
      var list = parseCues(xml).filter(function (c) { return c.text; });
      var sample = list.slice(0, 20).map(function (c) { return c.text; }).join("");
      if (!/[\u4e00-\u9fff]/.test(sample)) return null;
      var words = [];
      list.forEach(function (c) {
        c.segs.forEach(function (sg) { words.push({ t: c.start + sg.t, text: sg.text }); });
      });
      words.sort(function (a, b) { return a.t - b.t; });
      return { cues: list, words: words };
    });
  }
  // 官方机翻按时间区间对齐到重组句: 取区间内条目, 去相邻重复
  function nativeFor(native, unit) {
    if (!native) return "";
    var end = unit.start + (unit.dur || 3000);
    // 优先逐词切片: 只取时间落在该句区间内的机翻词, 不拼整行滚动条
    if (native.words && native.words.length) {
      var lo = 0, hi = native.words.length;
      while (lo < hi) { var mid = (lo + hi) >> 1; if (native.words[mid].t < unit.start - 200) lo = mid + 1; else hi = mid; }
      var parts = [];
      for (var i = lo; i < native.words.length && native.words[i].t < end; i++) parts.push(native.words[i].text);
      var joined = parts.join("").replace(/\s+/g, " ").trim();
      if (joined) return joined;
    }
    // 无逐词时间时只取重叠最多的一条, 不拼接多条滚动行
    var best = "", bestOv = 0;
    native.cues.forEach(function (c) {
      var ov = Math.min(end, c.start + (c.dur || 0)) - Math.max(unit.start, c.start);
      if (ov > bestOv) { bestOv = ov; best = c.text.replace(/\n/g, " ").trim(); }
    });
    return best;
  }

  // 谷歌翻译一批 (多句以换行拼接, 行数对不上整批放弃)
  function googleBatch(batch) {
    var text = batch.map(function (c) { return c.text.replace(/\n/g, " "); }).join("\n");
    var url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=zh-CN&dt=t&q=" +
      encodeURIComponent(text);
    return fetchText(url, 6000).then(function (raw) {
      if (!raw) return null;
      try {
        var data = JSON.parse(raw);
        var out = (data[0] || []).map(function (seg) { return seg[0] || ""; }).join("");
        var lines = out.split("\n");
        while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
        if (lines.length !== batch.length) {
          var nonEmpty = lines.filter(function (l) { return l.trim(); });
          if (nonEmpty.length === batch.length) lines = nonEmpty;
          else return null;
        }
        var res = {};
        batch.forEach(function (c, i) { if (lines[i].trim()) res[c.index] = lines[i].trim(); });
        return res;
      } catch (e) { return null; }
    });
  }

  function googleSegmented(list) {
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
      if (next >= batches.length || Date.now() >= DEADLINE) return Promise.resolve();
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
  var googleList = isLong ? units.slice(0, 800) : units;
  var googleP = googleSegmented(googleList);

  Promise.all([nativeP, googleP]).then(function (results) {
    var native = results[0], google = results[1];
    if (!native && !Object.keys(google).length && Date.now() < DEADLINE) {
      return nativePromise().then(function (n) { finish(n, google); });
    }
    finish(native, google);
  }).catch(function () { $done({}); });

  function finish(native, google) {
    try {
      if (isASR) {
        // 重建 body: 不重叠短句, 每句中英两行
        var headEnd = body.indexOf("<body>");
        var head = headEnd >= 0 ? body.slice(0, headEnd + 6) : body;
        var win = /<w\s[^>]*\/>/.exec(body);
        var ps = units.map(function (g) {
          var zh = google[g.index] || nativeFor(native, g);
          var text = (zh && zh !== g.text) ? zh + "\n" + g.text : g.text;
          return '<p t="' + g.start + '" d="' + g.dur + '" w="1">' + escapeXml(text).replace(/\n/g, "&#x000A;") + "</p>";
        });
        $done({ body: head + "\n" + (win ? win[0] + "\n" : "") + ps.join("\n") + "\n</body>\n</timedtext>" });
        return;
      }
      // 非 ASR: 原地替换, 时长截到下一条开始防重叠
      var out = body;
      for (var i = cues.length - 1; i >= 0; i--) {
        var c = cues[i];
        var zh = google[c.index] || nativeFor(native, c);
        var attrs = c.attrs;
        if (i + 1 < cues.length && c.dur && c.start + c.dur > cues[i + 1].start) {
          attrs = attrs.replace(/\sd="\d+"/, ' d="' + Math.max(300, cues[i + 1].start - c.start - 40) + '"');
        }
        if (!zh || zh === c.text) {
          if (attrs !== c.attrs) out = out.slice(0, c.index) + "<p" + attrs + ">" + c.inner + "</p>" + out.slice(c.index + c.full.length);
          continue;
        }
        var combined = escapeXml(zh) + "&#x000A;" + escapeXml(c.text);
        var inner = c.segs.length ? "<s>" + combined + "</s>" : combined;
        out = out.slice(0, c.index) + "<p" + attrs + ">" + inner + "</p>" + out.slice(c.index + c.full.length);
      }
      $done({ body: out });
    } catch (e) { $done({}); }
  }
})();
