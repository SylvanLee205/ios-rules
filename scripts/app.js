// Source: https://github.com/xingjiu29/XinG9/blob/HEAD/app.js
import {
  initLiquidGlass,
  refreshSurfaceOptics,
} from "./liquid-glass.js";

/* ==========================================================================
   A-Z Pinyin Initial Sorting Engine (# Placed at the Very Bottom)
   ========================================================================== */

const ALPHABET = [
  "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
  "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "#",
];

const pinyinCollator = new Intl.Collator("zh-Hans-CN-u-co-pinyin", {
  numeric: true,
  sensitivity: "base",
});

// Standard Pinyin initial boundary characters
const PINYIN_BOUNDARIES = [
  ["A", "阿"], ["B", "芭"], ["C", "擦"], ["D", "搭"], ["E", "蛾"],
  ["F", "发"], ["G", "噶"], ["H", "哈"], ["J", "击"], ["K", "喀"],
  ["L", "垃"], ["M", "妈"], ["N", "拿"], ["O", "哦"], ["P", "啪"],
  ["Q", "期"], ["R", "然"], ["S", "撒"], ["T", "塌"], ["W", "挖"],
  ["X", "昔"], ["Y", "压"], ["Z", "匝"],
];

function getInitialGroup(name) {
  const trimmed = (name || "").trim();
  if (!trimmed) return "#";
  const first = trimmed[0];

  // Letters A-Z
  if (/[a-zA-Z]/.test(first)) return first.toUpperCase();

  // Chinese characters -> Pinyin initial A-Z
  if (/[\u4e00-\u9fff]/.test(first)) {
    for (let i = PINYIN_BOUNDARIES.length - 1; i >= 0; i--) {
      if (pinyinCollator.compare(first, PINYIN_BOUNDARIES[i][1]) >= 0) {
        return PINYIN_BOUNDARIES[i][0];
      }
    }
    return "A";
  }

  // Numbers (0-9) and all other symbols -> grouped under '#' at the bottom
  return "#";
}

function getSortRank(group) {
  if (group === "#") return 999;
  return group.charCodeAt(0);
}

function comparePlugins(a, b) {
  const rankDiff = getSortRank(a.initial) - getSortRank(b.initial);
  if (rankDiff !== 0) return rankDiff;

  const aIsAscii = /^[0-9A-Za-z]/.test(a.name);
  const bIsAscii = /^[0-9A-Za-z]/.test(b.name);
  if (aIsAscii && bIsAscii) {
    return a.name.localeCompare(b.name, "en", { numeric: true, sensitivity: "base" });
  }
  return pinyinCollator.compare(a.name, b.name);
}

/* ==========================================================================
   Client Import URL Builders
   Uses official nsloon.com Universal Link (identical to XinG9102 TG channel)
   ========================================================================== */

function buildLoonUrl(rawUrl) {
  return `https://www.nsloon.com/openloon/import?plugin=${rawUrl}`;
}

/* ==========================================================================
   Formatting & Utilities
   ========================================================================== */

function formatDate(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatDateTime(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  return `${y}-${m}-${day} ${hh}:${mm}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatPlatformLabel(clients) {
  const labels = [];
  if (clients.includes("loon")) labels.push("Loon");
  if (clients.includes("surge")) labels.push("Surge");
  if (clients.includes("qx")) labels.push("QX");
  return labels.join(" · ");
}

function extractFileName(url) {
  if (!url) return "";
  try {
    const parts = url.split("/");
    return decodeURIComponent(parts[parts.length - 1]);
  } catch {
    return url;
  }
}

/* ==========================================================================
   Application State
   ========================================================================== */

const state = {
  plugins: [],
  authors: { default: {}, authors: {} },
  generatedAt: "",
  query: "",
  client: "all",
  activeLetter: "",
  activePopoverPluginId: null,
  activePopoverAnchor: null,
};

const els = {
  catalogView: document.getElementById("catalog-view"),
  detailView: document.getElementById("detail-view"),
  detailBody: document.getElementById("detail-body"),
  detailRepoLink: document.getElementById("detail-repo-link"),
  sections: document.getElementById("plugin-sections"),
  emptyState: document.getElementById("empty-state"),
  searchInput: document.getElementById("search-input"),
  searchClear: document.getElementById("search-clear"),
  clientTabsInner: document.querySelector(".client-tabs-inner"),
  clientThumb: document.getElementById("client-tab-thumb"),
  azRail: document.getElementById("az-rail"),
  azIndicator: document.getElementById("az-indicator"),
  azIndicatorChar: document.getElementById("az-indicator-char"),
  popover: document.getElementById("import-popover"),
  popoverContent: document.getElementById("import-popover-content"),
  toast: document.getElementById("toast"),
  themeToggle: document.getElementById("theme-toggle"),
  resetBtn: document.getElementById("reset-filters-btn"),
};

let toastTimer = null;
let indicatorTimer = null;
let glideTimer = null;
let azBubbleOpticsReady = false;

function getThumbMetrics(activeBtn) {
  const containerW = els.clientTabsInner?.clientWidth || 0;
  const slotLeft = activeBtn.offsetLeft;
  const slotW = activeBtn.offsetWidth;
  if (!slotW || !containerW) return { left: 0, width: 0 };

  // Make active Liquid Glass capsule generously wider (~18% wider than 1/4 slot) while staying cleanly inside bounds
  const extra = Math.min(20, Math.round(slotW * 0.18));
  const width = Math.min(containerW, slotW + extra);
  const idealLeft = slotLeft - (width - slotW) / 2;
  const left = Math.max(0, Math.min(containerW - width, idealLeft));
  return { left, width };
}

function positionClientThumb(activeBtn, animate = true) {
  const thumb = els.clientThumb;
  if (!thumb || !activeBtn) return;

  const { left, width } = getThumbMetrics(activeBtn);
  if (!width) return;

  thumb.classList.remove("is-dragging");

  if (!animate) {
    thumb.classList.remove("is-animated", "is-gliding");
    thumb.style.width = `${width}px`;
    thumb.style.transform = `translate3d(${left}px, 0, 0)`;
    thumb.classList.add("is-ready");
    return;
  }

  thumb.classList.add("is-ready", "is-animated");
  thumb.style.width = `${width}px`;
  thumb.style.transform = `translate3d(${left}px, 0, 0)`;

  // Restart clean compositor-only jelly animation on inner glass without interrupting translate3d
  thumb.classList.remove("is-gliding");
  void thumb.offsetWidth;
  thumb.classList.add("is-gliding");

  clearTimeout(glideTimer);
  glideTimer = setTimeout(() => {
    thumb.classList.remove("is-gliding");
  }, 430);
}

function showToast(msg) {
  els.toast.textContent = msg;
  els.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    els.toast.hidden = true;
  }, 2100);
}

async function copyText(text, label = "链接已复制") {
  try {
    await navigator.clipboard.writeText(text);
    showToast(label);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    showToast(label);
  }
}

function resolveAuthor(authorName) {
  const key = (authorName || "").trim();
  const hasExplicit = Boolean(state.authors.authors && Object.prototype.hasOwnProperty.call(state.authors.authors, key));
  const mapped = hasExplicit ? state.authors.authors[key] : (state.authors.default || {});
  return {
    name: key || "杏九",
    github: mapped.github ?? "",
    avatar: mapped.avatar || "https://avatars.githubusercontent.com/u/135184236?v=4",
    url: hasExplicit ? (mapped.url ?? "") : (mapped.url || "https://github.com/xingjiu29"),
  };
}

/* ==========================================================================
   Theme Management (Auto-Follows Device System Theme in Real Time)
   ========================================================================== */

function initTheme() {
  const mq =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-color-scheme: dark)")
      : null;

  const getSystemTheme = () => (mq && mq.matches ? "dark" : "light");

  // Always follow device theme on load (ignore stale overrides from previous sessions)
  try {
    localStorage.removeItem("xj_theme");
  } catch {
    // Ignore storage access restrictions
  }
  document.documentElement.dataset.theme = getSystemTheme();

  // Live-sync immediately whenever the device switches Light <-> Dark mode
  if (mq) {
    const onSystemChange = (ev) => {
      document.documentElement.dataset.theme = ev.matches ? "dark" : "light";
    };
    if (typeof mq.addEventListener === "function") {
      mq.addEventListener("change", onSystemChange);
    } else if (typeof mq.addListener === "function") {
      mq.addListener(onSystemChange);
    }
  }

  // Manual toggle remains available for temporary preview without locking out system auto-switch
  els.themeToggle.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
  });
}

/* ==========================================================================
   Filtering & Grouped A-Z + # Rendering
   ========================================================================== */

function getFilteredPlugins() {
  const q = state.query.trim().toLowerCase();
  return state.plugins.filter((p) => {
    if (state.client !== "all" && !p.clients.includes(state.client)) return false;
    if (!q) return true;
    return (
      p.name.toLowerCase().includes(q) ||
      p.repo.toLowerCase().includes(q) ||
      p.desc.toLowerCase().includes(q) ||
      p.author.toLowerCase().includes(q) ||
      p.initial.toLowerCase() === q
    );
  });
}

function renderCardActionControl(p) {
  const loonHref = buildLoonUrl(p.urls.loon);
  const chevronSvg = `
    <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M4.5 6.5 8 10l3.5-3.5"></path>
    </svg>
  `;

  // Loon tab: only single Loon import button, no dropdown
  if (state.client === "loon") {
    return `
      <div class="import-control" data-stop-card>
        <a class="import-primary" href="${escapeHtml(loonHref)}" title="一键导入到 Loon">导入</a>
      </div>
    `;
  }

  // Surge tab: only single Copy button, no dropdown
  if (state.client === "surge") {
    return `
      <div class="import-control" data-stop-card>
        <button
          class="import-primary"
          type="button"
          data-copy-url="${escapeHtml(p.urls.surge || "")}"
          data-copy-label="Surge 链接已复制"
          title="复制 Surge 模块链接"
        >复制</button>
      </div>
    `;
  }

  // QX tab: single Copy button; if .list exists, add dropdown showing ONLY QX 重写 & 分流
  if (state.client === "qx") {
    const hasList = Boolean(p.urls.list);
    return `
      <div class="import-control ${hasList ? "has-more" : ""}" data-stop-card>
        <button
          class="import-primary"
          type="button"
          data-copy-url="${escapeHtml(p.urls.qx || "")}"
          data-copy-label="Quantumult X 重写链接已复制"
          title="复制 Quantumult X 重写链接"
        >复制</button>
        ${
          hasList
            ? `<button
                class="import-more-btn"
                type="button"
                data-popover-plugin="${escapeHtml(p.id)}"
                data-popover-mode="qx"
                aria-haspopup="menu"
                aria-expanded="false"
                aria-label="展开 Quantumult X 重写与分流"
                title="展开 Quantumult X 重写与分流"
              >${chevronSvg}</button>`
            : ""
        }
      </div>
    `;
  }

  // All tab: keep existing Loon import + multi-client dropdown
  const hasMoreClients = Boolean(p.urls.surge || p.urls.qx || p.urls.list);
  return `
    <div class="import-control ${hasMoreClients ? "has-more" : ""}" data-stop-card>
      <a class="import-primary" href="${escapeHtml(loonHref)}" title="一键导入到 Loon">导入</a>
      ${
        hasMoreClients
          ? `<button
              class="import-more-btn"
              type="button"
              data-popover-plugin="${escapeHtml(p.id)}"
              data-popover-mode="all"
              aria-haspopup="menu"
              aria-expanded="false"
              aria-label="展开更多客户端"
              title="展开更多客户端"
            >${chevronSvg}</button>`
          : ""
      }
    </div>
  `;
}

function renderPluginCard(p) {
  const author = resolveAuthor(p.author);
  const versionText = p.appVersion || "";
  const initialChar = (p.name || p.repo || "?").slice(0, 1);

  const authorHtml = author.url
    ? `
      <a
        class="card-author"
        href="${escapeHtml(author.url)}"
        target="_blank"
        rel="noopener noreferrer"
        title="访问 ${escapeHtml(author.name)} 的 GitHub 主页"
        data-stop-card
      >
        <img
          class="card-author-avatar"
          src="${escapeHtml(author.avatar)}"
          alt="${escapeHtml(author.name)}"
          width="20"
          height="20"
          loading="lazy"
          referrerpolicy="no-referrer"
        />
        <span class="card-author-name">${escapeHtml(author.name)}</span>
      </a>
    `
    : `
      <span class="card-author is-static">
        <img
          class="card-author-avatar"
          src="${escapeHtml(author.avatar)}"
          alt="${escapeHtml(author.name)}"
          width="20"
          height="20"
          loading="lazy"
          referrerpolicy="no-referrer"
        />
        <span class="card-author-name">${escapeHtml(author.name)}</span>
      </span>
    `;

  return `
    <article class="plugin-card" data-plugin-id="${escapeHtml(p.id)}" tabindex="0" role="button" aria-label="查看 ${escapeHtml(p.name)} 详情">
      <div class="card-top">
        ${
          p.icon
            ? `<img class="plugin-icon" src="${escapeHtml(p.icon)}" alt="${escapeHtml(p.name)}" width="50" height="50" loading="lazy" referrerpolicy="no-referrer" onerror="this.outerHTML='<div class=\\'plugin-icon-fallback\\'>${escapeHtml(initialChar)}</div>'" />`
            : `<div class="plugin-icon-fallback">${escapeHtml(initialChar)}</div>`
        }
        <div class="card-heading">
          <h2 class="card-title" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</h2>
          ${versionText ? `<div class="card-version">${escapeHtml(versionText)}</div>` : ""}
        </div>
        ${renderCardActionControl(p)}
      </div>

      <p class="card-desc">${escapeHtml(p.desc || "暂无说明")}</p>

      <div class="card-footer">
        ${authorHtml}
        <time class="card-time" datetime="${escapeHtml(p.updatedAt)}" title="TG 频道发布于 ${escapeHtml(formatDateTime(p.updatedAt))}">
          ${escapeHtml(formatDate(p.updatedAt))}
        </time>
      </div>
    </article>
  `;
}

function renderAzRail(availableSet) {
  const searchTopBtn = `
    <div class="az-item" role="button" tabindex="0" data-az-action="top" aria-label="返回顶部搜索" title="返回顶部搜索">
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <circle cx="7.3" cy="7.3" r="3.1" fill="none" stroke="currentColor" stroke-width="1.5"></circle>
        <path d="m11.8 11.8-2.1-2.1" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"></path>
      </svg>
    </div>
  `;

  // Pure SVG centered glyphs guarantee identical pixel-exact centering on iOS Safari & Chrome
  const lettersHtml = ALPHABET.map((letter) => {
    const hasItems = availableSet.has(letter);
    const active = hasItems && state.activeLetter === letter;
    return `<div class="az-item ${hasItems ? "" : "is-empty"} ${active ? "is-active" : ""}" role="button" data-az-letter="${letter}" ${hasItems ? 'tabindex="0"' : 'aria-disabled="true"'}><svg viewBox="0 0 16 16" aria-hidden="true"><text class="az-item-glyph" x="8" y="8" text-anchor="middle" dominant-baseline="central">${letter}</text></svg></div>`;
  }).join("");

  els.azRail.innerHTML = searchTopBtn + lettersHtml;
}

function highlightRailLetter(letter) {
  if (state.activeLetter === letter) return;
  state.activeLetter = letter;
  els.azRail.querySelectorAll("[data-az-letter]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.azLetter === letter);
  });
}

function showAzBubble(letter, centerY = null) {
  els.azIndicatorChar.textContent = letter;
  let y = centerY;
  if (y === null) {
    const targetBtn = els.azRail.querySelector(`[data-az-letter="${letter}"]`);
    if (targetBtn) {
      const rect = targetBtn.getBoundingClientRect();
      y = rect.top + rect.height / 2;
    }
  }
  if (y !== null) {
    els.azIndicator.style.transform = `translate3d(0, ${(y - 17).toFixed(1)}px, 0)`;
  }
  if (els.azIndicator.hidden) {
    els.azIndicator.hidden = false;
    if (!azBubbleOpticsReady) {
      azBubbleOpticsReady = true;
      refreshSurfaceOptics(els.azIndicator);
    }
  }
  clearTimeout(indicatorTimer);
  indicatorTimer = setTimeout(() => {
    els.azIndicator.hidden = true;
  }, 550);
}

function scrollToLetter(letter, smooth = true) {
  const groupEl = document.getElementById(`group-${letter === "#" ? "hash" : letter}`);
  if (!groupEl) return;
  highlightRailLetter(letter);
  const top = Math.max(0, groupEl.offsetTop - 74);
  if (smooth) {
    window.scrollTo({ top, behavior: "smooth" });
  } else {
    window.scrollTo(0, top);
  }
}

function syncActiveLetterOnScroll() {
  if (!els.detailView.hidden) return;
  const groups = els.sections.querySelectorAll(".letter-group");
  if (!groups.length) return;

  // When scrolled to the very bottom, highlight the final group (e.g. '#')
  if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 16) {
    highlightRailLetter(groups[groups.length - 1].dataset.letter);
    return;
  }

  const threshold = 92;
  let current = groups[0].dataset.letter;
  for (const g of groups) {
    const rect = g.getBoundingClientRect();
    if (rect.top <= threshold) {
      current = g.dataset.letter;
    } else {
      break;
    }
  }
  highlightRailLetter(current);
}

function renderCatalog() {
  closePopover();
  const list = getFilteredPlugins();

  const grouped = new Map();
  for (const p of list) {
    if (!grouped.has(p.initial)) grouped.set(p.initial, []);
    grouped.get(p.initial).push(p);
  }

  // Strictly follow A-Z then # at the very bottom
  const orderedLetters = ALPHABET.filter((ch) => grouped.has(ch));
  const availableSet = new Set(orderedLetters);

  if (!orderedLetters.length) {
    els.sections.innerHTML = "";
    els.emptyState.hidden = false;
    state.activeLetter = "";
    renderAzRail(availableSet);
    return;
  }

  els.emptyState.hidden = true;
  if (!availableSet.has(state.activeLetter)) {
    state.activeLetter = orderedLetters[0];
  }

  els.sections.innerHTML = orderedLetters
    .map((letter) => {
      const items = grouped.get(letter);
      const idSuffix = letter === "#" ? "hash" : letter;
      return `
        <div class="letter-group" id="group-${idSuffix}" data-letter="${letter}">
          <h2 class="letter-heading">${letter}</h2>
          <div class="plugin-grid">
            ${items.map(renderPluginCard).join("")}
          </div>
        </div>
      `;
    })
    .join("");

  renderAzRail(availableSet);
}

/* ==========================================================================
   Multi-Client Liquid Glass Import Popover
   ========================================================================== */

function closePopover() {
  if (state.activePopoverAnchor) {
    state.activePopoverAnchor.setAttribute("aria-expanded", "false");
  }
  state.activePopoverPluginId = null;
  state.activePopoverAnchor = null;
  els.popover.hidden = true;
}

function openPopover(pluginId, anchorBtn, mode = "all") {
  if (state.activePopoverPluginId === pluginId && !els.popover.hidden) {
    closePopover();
    return;
  }

  const p = state.plugins.find((item) => item.id === pluginId);
  if (!p) return;

  closePopover();
  state.activePopoverPluginId = pluginId;
  state.activePopoverAnchor = anchorBtn;
  anchorBtn.setAttribute("aria-expanded", "true");

  const rows = [];
  let heading = "适配客户端";

  if (mode === "qx") {
    heading = "Quantumult X";
    if (p.urls.qx) {
      rows.push(`
        <div class="popover-row">
          <button class="popover-action" type="button" data-copy-url="${escapeHtml(p.urls.qx)}" data-copy-label="Quantumult X 重写链接已复制" role="menuitem">
            <span>Quantumult X 重写</span>
            <span class="popover-sub">.snippet</span>
          </button>
        </div>
      `);
    }
    if (p.urls.list) {
      rows.push(`
        <div class="popover-row">
          <button class="popover-action" type="button" data-copy-url="${escapeHtml(p.urls.list)}" data-copy-label="Quantumult X 分流链接已复制" role="menuitem">
            <span>Quantumult X 分流</span>
            <span class="popover-sub">.list</span>
          </button>
        </div>
      `);
    }
  } else {
    if (p.urls.loon) {
      rows.push(`
        <div class="popover-row">
          <a class="popover-action" href="${escapeHtml(buildLoonUrl(p.urls.loon))}" role="menuitem">
            <span>Loon 一键导入</span>
            <span class="popover-sub">.plugin</span>
          </a>
        </div>
      `);
    }
    if (p.urls.surge) {
      rows.push(`
        <div class="popover-row">
          <button class="popover-action" type="button" data-copy-url="${escapeHtml(p.urls.surge)}" data-copy-label="Surge 链接已复制" role="menuitem">
            <span>Surge 复制链接</span>
            <span class="popover-sub">.sgmodule</span>
          </button>
        </div>
      `);
    }
    if (p.urls.qx) {
      rows.push(`
        <div class="popover-row">
          <button class="popover-action" type="button" data-copy-url="${escapeHtml(p.urls.qx)}" data-copy-label="QX 链接已复制" role="menuitem">
            <span>QX 复制链接</span>
            <span class="popover-sub">.snippet</span>
          </button>
        </div>
      `);
    }
    if (p.urls.list) {
      rows.push(`
        <div class="popover-row">
          <button class="popover-action" type="button" data-copy-url="${escapeHtml(p.urls.list)}" data-copy-label="Quantumult X 分流链接已复制" role="menuitem">
            <span>Quantumult X 分流</span>
            <span class="popover-sub">.list</span>
          </button>
        </div>
      `);
    }
  }

  els.popoverContent.innerHTML = `<div class="popover-heading">${heading}</div>${rows.join("")}`;
  els.popover.hidden = false;
  refreshSurfaceOptics(els.popover);

  const rect = anchorBtn.getBoundingClientRect();
  const popRect = els.popover.getBoundingClientRect();
  const pad = 12;

  let left = rect.right - popRect.width;
  if (left < pad) left = pad;
  if (left + popRect.width > window.innerWidth - 32) {
    left = Math.max(pad, window.innerWidth - popRect.width - 32);
  }

  let top = rect.bottom + 8;
  if (top + popRect.height > window.innerHeight - 76) {
    top = Math.max(pad, rect.top - popRect.height - 8);
  }

  els.popover.style.left = `${left}px`;
  els.popover.style.top = `${top}px`;
}

/* ==========================================================================
   Plugin Detail View (#/plugin/<id>)
   ========================================================================== */

function renderDetailView(pluginId) {
  const p = state.plugins.find((item) => item.id.toLowerCase() === pluginId.toLowerCase());
  if (!p) {
    location.hash = "#/";
    return;
  }

  closePopover();
  const author = resolveAuthor(p.author);
  const initialChar = (p.name || p.repo || "?").slice(0, 1);

  els.detailRepoLink.href = p.repoUrl;
  document.title = `${p.name} · XinG9の仓库`;

  const importItems = [];
  if (p.urls.loon) {
    importItems.push(`
      <div class="detail-import-row">
        <div class="detail-import-info">
          <div class="detail-import-client">Loon 插件</div>
          <div class="detail-import-file">${escapeHtml(extractFileName(p.urls.loon))}</div>
        </div>
        <div class="detail-import-actions">
          <a class="btn-primary" href="${escapeHtml(buildLoonUrl(p.urls.loon))}">一键导入 Loon</a>
        </div>
      </div>
    `);
  }

  if (p.urls.surge) {
    importItems.push(`
      <div class="detail-import-row">
        <div class="detail-import-info">
          <div class="detail-import-client">Surge 模块</div>
          <div class="detail-import-file">${escapeHtml(extractFileName(p.urls.surge))}</div>
        </div>
        <div class="detail-import-actions">
          <button class="btn-secondary" type="button" data-copy-url="${escapeHtml(p.urls.surge)}" data-copy-label="Surge 链接已复制">复制链接</button>
        </div>
      </div>
    `);
  }

  if (p.urls.qx) {
    importItems.push(`
      <div class="detail-import-row">
        <div class="detail-import-info">
          <div class="detail-import-client">Quantumult X 重写</div>
          <div class="detail-import-file">${escapeHtml(extractFileName(p.urls.qx))}</div>
        </div>
        <div class="detail-import-actions">
          <button class="btn-secondary" type="button" data-copy-url="${escapeHtml(p.urls.qx)}" data-copy-label="QX 链接已复制">复制链接</button>
        </div>
      </div>
    `);
  }

  if (p.urls.list) {
    importItems.push(`
      <div class="detail-import-row">
        <div class="detail-import-info">
          <div class="detail-import-client">Quantumult X 分流</div>
          <div class="detail-import-file">${escapeHtml(extractFileName(p.urls.list))}</div>
        </div>
        <div class="detail-import-actions">
          <button class="btn-secondary" type="button" data-copy-url="${escapeHtml(p.urls.list)}" data-copy-label="Quantumult X 分流链接已复制">复制链接</button>
        </div>
      </div>
    `);
  }

  const args = Array.isArray(p.arguments) ? p.arguments : [];
  const collapsedLimit = 8;
  const renderArgItem = (arg, hidden) => {
    const isDefaultOn = String(arg.default).toLowerCase() === "true";
    return `
      <div class="arg-item" ${hidden ? "data-arg-extra hidden" : ""}>
        <div class="arg-main">
          <div class="arg-tag">${escapeHtml(arg.tag || arg.key)}</div>
          ${arg.desc ? `<div class="arg-desc">${escapeHtml(arg.desc)}</div>` : ""}
        </div>
        ${
          arg.type === "switch"
            ? `<span class="arg-status ${isDefaultOn ? "is-on" : ""}"><span class="arg-dot" aria-hidden="true"></span>${isDefaultOn ? "默认开启" : "默认关闭"}</span>`
            : `<span class="arg-status">${escapeHtml(arg.default || arg.type)}</span>`
        }
      </div>
    `;
  };

  const argsSection = args.length
    ? `
      <section class="detail-section">
        <h2 class="detail-section-title">
          <span>内置可自定义开关</span>
          <span class="meta-mono">${args.length} 项</span>
        </h2>
        <div class="arg-list">
          ${args.map((arg, idx) => renderArgItem(arg, idx >= collapsedLimit)).join("")}
        </div>
        ${
          args.length > collapsedLimit
            ? `<button class="arg-toggle-more" type="button" data-expand-args>展开全部 ${args.length} 项开关</button>`
            : ""
        }
      </section>
    `
    : "";

  const mitmHosts = Array.isArray(p.mitm) ? p.mitm : [];
  const files = Array.isArray(p.files) ? p.files : [];

  els.detailBody.innerHTML = `
    <div class="detail-card">
      <div class="detail-hero">
        ${
          p.icon
            ? `<img class="detail-icon" src="${escapeHtml(p.icon)}" alt="${escapeHtml(p.name)}" width="72" height="72" referrerpolicy="no-referrer" onerror="this.outerHTML='<div class=\\'plugin-icon-fallback\\' style=\\'width:72px;height:72px;font-size:26px;\\'>${escapeHtml(initialChar)}</div>'" />`
            : `<div class="plugin-icon-fallback" style="width:72px;height:72px;font-size:26px;">${escapeHtml(initialChar)}</div>`
        }
        <div class="detail-hero-info">
          <h1 class="detail-title">${escapeHtml(p.name)}</h1>
          <div class="detail-meta-row">
            <span class="meta-pill">${escapeHtml(p.tag || "去广告")}</span>
            ${p.appVersion ? `<span class="meta-mono">${escapeHtml(p.appVersion)}</span>` : ""}
            ${p.loonVersion ? `<span class="meta-mono">Loon ≥ ${escapeHtml(p.loonVersion)}</span>` : ""}
            <span class="meta-mono">发布于 ${escapeHtml(formatDate(p.updatedAt))}</span>
          </div>
        </div>
      </div>

      <div class="detail-author-bar">
        ${
          author.url
            ? `
          <a
            class="detail-author-link"
            href="${escapeHtml(author.url)}"
            target="_blank"
            rel="noopener noreferrer"
            title="前往 ${escapeHtml(author.name)} 的 GitHub 主页"
          >
            <img
              class="detail-author-avatar"
              src="${escapeHtml(author.avatar)}"
              alt="${escapeHtml(author.name)}"
              width="38"
              height="38"
              referrerpolicy="no-referrer"
            />
            <div class="detail-author-text">
              <span class="detail-author-name">${escapeHtml(author.name)}</span>
              ${author.github ? `<span class="detail-author-handle">github.com/${escapeHtml(author.github)}</span>` : ""}
            </div>
          </a>
        `
            : `
          <div class="detail-author-link">
            <img
              class="detail-author-avatar"
              src="${escapeHtml(author.avatar)}"
              alt="${escapeHtml(author.name)}"
              width="38"
              height="38"
              referrerpolicy="no-referrer"
            />
            <div class="detail-author-text">
              <span class="detail-author-name">${escapeHtml(author.name)}</span>
            </div>
          </div>
        `
        }

        ${
          author.url
            ? `
          <a
            class="detail-channel-link"
            href="${escapeHtml(p.tgPostUrl || p.homepage || "https://t.me/XinG9102")}"
            target="_blank"
            rel="noopener noreferrer"
          >
            <span>Telegram 更新频道</span>
            <svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path d="M6 3h7v7M13 3 6.5 9.5"></path>
            </svg>
          </a>
        `
            : ""
        }
      </div>

      <section class="detail-section">
        <h2 class="detail-section-title">
          <span>导入与订阅</span>
          <span class="meta-mono">${escapeHtml(p.repo)}</span>
        </h2>
        <div class="detail-import-list">
          ${importItems.join("")}
        </div>
      </section>

      <section class="detail-section">
        <h2 class="detail-section-title"><span>详细说明</span></h2>
        <p class="detail-desc-text">${escapeHtml(p.desc || "暂无详细说明。")}</p>
        ${p.original ? `<div class="detail-original-note">参考来源：${escapeHtml(p.original)}</div>` : ""}
      </section>

      ${argsSection}

      ${
        mitmHosts.length
          ? `
        <section class="detail-section">
          <h2 class="detail-section-title">
            <span>MitM 主机名</span>
            <span class="meta-mono">${mitmHosts.length} 个</span>
          </h2>
          <div class="chip-list">
            ${mitmHosts.map((h) => `<span class="mono-chip">${escapeHtml(h)}</span>`).join("")}
          </div>
        </section>
      `
          : ""
      }

      ${
        files.length
          ? `
        <section class="detail-section">
          <h2 class="detail-section-title"><span>仓库文件</span></h2>
          <div class="chip-list">
            ${files
              .map(
                (f) =>
                  `<a class="mono-chip" href="${escapeHtml(p.repoUrl)}/blob/${escapeHtml(p.branch)}/${encodeURIComponent(f)}" target="_blank" rel="noopener noreferrer">${escapeHtml(f)}</a>`
              )
              .join("")}
          </div>
        </section>
      `
          : ""
      }
    </div>
  `;

  els.catalogView.hidden = true;
  els.detailView.hidden = false;
  window.scrollTo({ top: 0, behavior: "instant" });
}

/* ==========================================================================
   Hash Router
   ========================================================================== */

let savedCatalogScrollY = 0;

function handleRoute() {
  const hash = location.hash || "#/";
  const match = hash.match(/^#\/plugin\/(.+)$/);
  if (match) {
    const id = decodeURIComponent(match[1]);
    renderDetailView(id);
  } else {
    els.detailView.hidden = true;
    els.catalogView.hidden = false;
    document.title = "杏九 · XinG9の仓库";
    window.scrollTo({ top: savedCatalogScrollY, behavior: "instant" });
  }
}

/* ==========================================================================
   Event Wiring (Including Touch-Scrubbing on Vertical A-Z # Rail)
   ========================================================================== */

function bindEvents() {
  els.searchInput.addEventListener("input", () => {
    state.query = els.searchInput.value;
    els.searchClear.hidden = !state.query;
    renderCatalog();
  });

  els.searchClear.addEventListener("click", () => {
    state.query = "";
    els.searchInput.value = "";
    els.searchClear.hidden = true;
    renderCatalog();
    els.searchInput.focus();
  });

  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      if (!els.popover.hidden) {
        closePopover();
        return;
      }
      if (!els.detailView.hidden) {
        location.hash = "#/";
        return;
      }
      if (state.query) {
        state.query = "";
        els.searchInput.value = "";
        els.searchClear.hidden = true;
        renderCatalog();
      }
      els.searchInput.blur();
      return;
    }

    if (
      ev.key === "/" &&
      !ev.ctrlKey &&
      !ev.metaKey &&
      !ev.altKey &&
      els.detailView.hidden &&
      document.activeElement !== els.searchInput
    ) {
      ev.preventDefault();
      els.searchInput.focus();
    }
  });

  // Floating Liquid Glass Client Filter Tabs — Silky 120fps Glide + Direct Finger Drag
  const activateClientTab = (tab, animate = true) => {
    if (!tab) return;
    const nextClient = tab.dataset.client;
    const changed = state.client !== nextClient;
    state.client = nextClient;
    document.querySelectorAll(".client-tab").forEach((btn) => {
      const active = btn === tab;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    positionClientThumb(tab, animate);
    if (changed) {
      // Defer DOM re-render by 1 frame so the GPU Liquid Glass glide launches with zero jank
      requestAnimationFrame(() => {
        renderCatalog();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    }
  };

  let dockDragging = false;
  let dockDragMoved = false;
  let dockStartX = 0;

  const findTabAtClientX = (clientX) => {
    const tabs = Array.from(els.clientTabsInner.querySelectorAll(".client-tab"));
    let best = tabs[0];
    let bestDist = Infinity;
    for (const t of tabs) {
      const r = t.getBoundingClientRect();
      const dist = Math.abs(clientX - (r.left + r.width / 2));
      if (dist < bestDist) {
        bestDist = dist;
        best = t;
      }
    }
    return best;
  };

  els.clientTabsInner.addEventListener("pointerdown", (ev) => {
    dockDragging = true;
    dockDragMoved = false;
    dockStartX = ev.clientX;
    els.clientTabsInner.setPointerCapture?.(ev.pointerId);
  });

  els.clientTabsInner.addEventListener("pointermove", (ev) => {
    if (!dockDragging) return;
    if (Math.abs(ev.clientX - dockStartX) > 6) {
      dockDragMoved = true;
    }
    if (!dockDragMoved) return;

    const containerRect = els.clientTabsInner.getBoundingClientRect();
    const activeTab = findTabAtClientX(ev.clientX);
    const { width } = getThumbMetrics(activeTab);
    const rawLeft = ev.clientX - containerRect.left - width / 2;
    const clampedLeft = Math.max(0, Math.min(containerRect.width - width, rawLeft));

    els.clientThumb.classList.remove("is-animated", "is-gliding");
    els.clientThumb.classList.add("is-ready", "is-dragging");
    els.clientThumb.style.width = `${width}px`;
    els.clientThumb.style.transform = `translate3d(${clampedLeft}px, 0, 0)`;

    if (activeTab && activeTab.dataset.client !== state.client) {
      state.client = activeTab.dataset.client;
      document.querySelectorAll(".client-tab").forEach((btn) => {
        const active = btn === activeTab;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-selected", String(active));
      });
    }
  });

  const finishDockDrag = (ev) => {
    if (!dockDragging) return;
    dockDragging = false;
    const targetTab = findTabAtClientX(ev.clientX);
    els.clientThumb.classList.remove("is-dragging");
    if (dockDragMoved) {
      positionClientThumb(targetTab, true);
      requestAnimationFrame(() => {
        renderCatalog();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    } else if (targetTab) {
      activateClientTab(targetTab, true);
    }
    dockDragMoved = false;
  };

  els.clientTabsInner.addEventListener("pointerup", finishDockDrag);
  els.clientTabsInner.addEventListener("pointercancel", finishDockDrag);

  if (typeof ResizeObserver !== "undefined" && els.clientTabsInner) {
    const tabRo = new ResizeObserver(() => {
      const activeTab = els.clientTabsInner.querySelector(".client-tab.is-active");
      if (activeTab && !dockDragging) positionClientThumb(activeTab, false);
    });
    tabRo.observe(els.clientTabsInner);
  }

  // Vertical A-Z # Rail — Zero-Lag O(1) Math Scrubbing (No elementFromPoint / Layout Thrashing)
  let isScrubbingRail = false;
  let railItems = [];
  let railTop = 0;
  let railHeight = 0;
  let lastRailIdx = -1;
  let pendingRailY = null;
  let railRafId = 0;

  const cacheRailMetrics = () => {
    railItems = Array.from(els.azRail.querySelectorAll(".az-item"));
    const rect = els.azRail.getBoundingClientRect();
    railTop = rect.top;
    railHeight = rect.height || 1;
  };

  const applyRailAtY = (clientY, smooth) => {
    const count = railItems.length;
    if (!count) return;
    const ratio = (clientY - railTop) / railHeight;
    const idx = Math.max(0, Math.min(count - 1, Math.floor(ratio * count)));
    if (idx === lastRailIdx) return;
    lastRailIdx = idx;

    const item = railItems[idx];
    if (!item) return;

    if (item.dataset.azAction === "top") {
      els.azIndicator.hidden = true;
      window.scrollTo({ top: 0, behavior: smooth ? "smooth" : "instant" });
      if (smooth) els.searchInput.focus();
      return;
    }

    const letter = item.dataset.azLetter;
    if (!letter) return;

    const itemCenterY = railTop + ((idx + 0.5) / count) * railHeight;
    showAzBubble(letter, itemCenterY);
    if (!item.classList.contains("is-empty")) {
      scrollToLetter(letter, smooth);
    }
  };

  const scheduleRailMove = (clientY) => {
    pendingRailY = clientY;
    if (railRafId) return;
    railRafId = requestAnimationFrame(() => {
      railRafId = 0;
      if (pendingRailY !== null && isScrubbingRail) {
        applyRailAtY(pendingRailY, false);
      }
    });
  };

  const endScrub = () => {
    isScrubbingRail = false;
    lastRailIdx = -1;
    pendingRailY = null;
    if (railRafId) {
      cancelAnimationFrame(railRafId);
      railRafId = 0;
    }
  };

  // Touch path (iOS / Android) — single clean handler, no double firing with pointer events
  els.azRail.addEventListener(
    "touchstart",
    (ev) => {
      if (!ev.touches.length) return;
      ev.preventDefault();
      isScrubbingRail = true;
      lastRailIdx = -1;
      cacheRailMetrics();
      applyRailAtY(ev.touches[0].clientY, true);
    },
    { passive: false }
  );

  els.azRail.addEventListener(
    "touchmove",
    (ev) => {
      if (!isScrubbingRail || !ev.touches.length) return;
      ev.preventDefault();
      scheduleRailMove(ev.touches[0].clientY);
    },
    { passive: false }
  );

  els.azRail.addEventListener("touchend", endScrub);
  els.azRail.addEventListener("touchcancel", endScrub);

  // Mouse / pen path (desktop)
  els.azRail.addEventListener("pointerdown", (ev) => {
    if (ev.pointerType === "touch") return;
    isScrubbingRail = true;
    lastRailIdx = -1;
    cacheRailMetrics();
    els.azRail.setPointerCapture?.(ev.pointerId);
    applyRailAtY(ev.clientY, true);
  });

  els.azRail.addEventListener("pointermove", (ev) => {
    if (!isScrubbingRail || ev.pointerType === "touch") return;
    scheduleRailMove(ev.clientY);
  });

  els.azRail.addEventListener("pointerup", (ev) => {
    if (ev.pointerType !== "touch") endScrub();
  });
  els.azRail.addEventListener("pointercancel", (ev) => {
    if (ev.pointerType !== "touch") endScrub();
  });

  // Reset filters
  els.resetBtn.addEventListener("click", () => {
    state.query = "";
    state.client = "all";
    els.searchInput.value = "";
    els.searchClear.hidden = true;
    document.querySelectorAll(".client-tab").forEach((btn) => {
      const active = btn.dataset.client === "all";
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
      if (active) positionClientThumb(btn, true);
    });
    renderCatalog();
  });

  // Sections delegation: card click vs popover vs direct copy vs author/import links
  els.sections.addEventListener("click", (ev) => {
    const moreBtn = ev.target.closest("[data-popover-plugin]");
    if (moreBtn) {
      ev.stopPropagation();
      openPopover(moreBtn.dataset.popoverPlugin, moreBtn, moreBtn.dataset.popoverMode || "all");
      return;
    }

    const copyBtn = ev.target.closest("[data-copy-url]");
    if (copyBtn) {
      ev.stopPropagation();
      copyText(copyBtn.dataset.copyUrl, copyBtn.dataset.copyLabel || "链接已复制");
      return;
    }

    if (ev.target.closest("[data-stop-card]")) {
      return;
    }

    const card = ev.target.closest(".plugin-card");
    if (card) {
      savedCatalogScrollY = window.scrollY;
      location.hash = `#/plugin/${encodeURIComponent(card.dataset.pluginId)}`;
    }
  });

  els.sections.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" && ev.key !== " ") return;
    if (ev.target.closest("[data-stop-card]")) return;
    const card = ev.target.closest(".plugin-card");
    if (card) {
      ev.preventDefault();
      savedCatalogScrollY = window.scrollY;
      location.hash = `#/plugin/${encodeURIComponent(card.dataset.pluginId)}`;
    }
  });

  // Popover copy & close
  els.popover.addEventListener("click", (ev) => {
    const copyBtn = ev.target.closest("[data-copy-url]");
    if (copyBtn) {
      ev.preventDefault();
      ev.stopPropagation();
      copyText(copyBtn.dataset.copyUrl, copyBtn.dataset.copyLabel || "链接已复制");
      closePopover();
    }
  });

  document.addEventListener("click", (ev) => {
    if (
      !els.popover.hidden &&
      !ev.target.closest("#import-popover") &&
      !ev.target.closest("[data-popover-plugin]")
    ) {
      closePopover();
    }
  });

  let scrollTick = false;
  window.addEventListener(
    "scroll",
    () => {
      if (!els.popover.hidden) closePopover();
      if (!scrollTick) {
        scrollTick = true;
        requestAnimationFrame(() => {
          syncActiveLetterOnScroll();
          scrollTick = false;
        });
      }
    },
    { passive: true }
  );

  window.addEventListener("resize", () => {
    if (!els.popover.hidden) closePopover();
  });

  // Detail view interactive delegation
  els.detailBody.addEventListener("click", (ev) => {
    const copyBtn = ev.target.closest("[data-copy-url]");
    if (copyBtn) {
      copyText(copyBtn.dataset.copyUrl, copyBtn.dataset.copyLabel || "链接已复制");
      return;
    }

    const expandBtn = ev.target.closest("[data-expand-args]");
    if (expandBtn) {
      els.detailBody.querySelectorAll("[data-arg-extra]").forEach((el) => {
        el.hidden = false;
      });
      expandBtn.remove();
    }
  });

  window.addEventListener("hashchange", handleRoute);
}

/* ==========================================================================
   Bootstrap
   ========================================================================== */

async function bootstrap() {
  initTheme();
  bindEvents();

  try {
    const [pluginsRes, authorsRes] = await Promise.all([
      fetch("./data/plugins.json", { cache: "no-store" }),
      fetch("./data/authors.json", { cache: "no-store" }).catch(() => null),
    ]);

    const payload = await pluginsRes.json();
    if (authorsRes && authorsRes.ok) {
      state.authors = await authorsRes.json();
    }

    state.generatedAt = payload.generatedAt || "";
    state.plugins = (payload.plugins || [])
      .map((p) => ({
        ...p,
        initial: getInitialGroup(p.name || p.repo),
      }))
      .sort(comparePlugins);

    renderCatalog();

    handleRoute();
    requestAnimationFrame(() => {
      const activeTab = els.clientTabsInner?.querySelector(".client-tab.is-active");
      if (activeTab) positionClientThumb(activeTab, false);
    });
  } catch (err) {
    console.error("Failed to load plugin index:", err);
    els.sections.innerHTML = `<div class="empty-state"><p class="empty-title">插件数据加载失败</p><p class="empty-sub">请确认通过 HTTP 服务或 GitHub Pages 访问本站。</p></div>`;
  }

  requestAnimationFrame(() => initLiquidGlass());
}

bootstrap();
