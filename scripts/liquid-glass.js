// Source: https://github.com/xingjiu29/XinG9/blob/HEAD/liquid-glass.js
/**
 * True Optical Liquid Glass Engine
 *
 * Generates real Snell-style convex rounded-capsule displacement maps on an
 * offscreen canvas, injects chromatic-dispersion SVG <filter> graphs into
 * #lg-filter-defs, binds them via backdrop-filter: url(#...), and tracks
 * pointer coordinates for physical Fresnel/caustic rim reflections.
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const XLINK_NS = "http://www.w3.org/1999/xlink";

export function supportsBackdropSvgFilter() {
  if (typeof CSS === "undefined" || typeof CSS.supports !== "function") return false;
  const isChromium =
    typeof navigator !== "undefined" &&
    /Chrome|Edg|Chromium|Arc|Brave|Opera/i.test(navigator.userAgent) &&
    !/Firefox/i.test(navigator.userAgent);
  return isChromium && CSS.supports("backdrop-filter", "url(#lg-probe)");
}

function sdfRoundedRect(px, py, halfW, halfH, radius) {
  const qx = Math.abs(px) - (halfW - radius);
  const qy = Math.abs(py) - (halfH - radius);
  return Math.hypot(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - radius;
}

/**
 * Generates an RGBA displacement map where R = X refraction, G = Y refraction.
 * Curved perimeter acts as a crystal convex lens (Apple iOS 26 Liquid Glass profile).
 */
function buildDisplacementMapDataUrl(width, height, bevelRatio = 0.32) {
  const w = Math.max(28, Math.round(width));
  const h = Math.max(24, Math.round(height));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return "";

  const img = ctx.createImageData(w, h);
  const data = img.data;
  const halfW = w / 2;
  const halfH = h / 2;
  const radius = Math.min(halfW, halfH);
  const bevel = Math.max(6, Math.min(radius * bevelRatio * 2, radius * 0.92));
  const eps = 0.75;

  for (let y = 0; y < h; y++) {
    const py = y + 0.5 - halfH;
    for (let x = 0; x < w; x++) {
      const px = x + 0.5 - halfW;
      const idx = (y * w + x) * 4;

      const d = sdfRoundedRect(px, py, halfW, halfH, radius);
      if (d >= 0) {
        data[idx] = 128;
        data[idx + 1] = 128;
        data[idx + 2] = 128;
        data[idx + 3] = 255;
        continue;
      }

      const distIn = -d;
      if (distIn >= bevel) {
        // Ultra-subtle central crystal lens magnification
        const gentleX = (px / halfW) * 0.035;
        const gentleY = (py / halfH) * 0.035;
        data[idx] = Math.round(128 - gentleX * 127);
        data[idx + 1] = Math.round(128 - gentleY * 127);
        data[idx + 2] = 128;
        data[idx + 3] = 255;
        continue;
      }

      const t = 1 - distIn / bevel;
      const smooth = t * t * (3 - 2 * t);
      const lensSlope = Math.pow(smooth, 1.48);

      const gx =
        sdfRoundedRect(px + eps, py, halfW, halfH, radius) -
        sdfRoundedRect(px - eps, py, halfW, halfH, radius);
      const gy =
        sdfRoundedRect(px, py + eps, halfW, halfH, radius) -
        sdfRoundedRect(px, py - eps, halfW, halfH, radius);
      const glen = Math.hypot(gx, gy) || 1;

      const dx = -(gx / glen) * lensSlope;
      const dy = -(gy / glen) * lensSlope;

      data[idx] = Math.max(0, Math.min(255, Math.round(128 + dx * 127)));
      data[idx + 1] = Math.max(0, Math.min(255, Math.round(128 + dy * 127)));
      data[idx + 2] = 128;
      data[idx + 3] = 255;
    }
  }

  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL("image/png");
}

function createSvgEl(tag, attrs = {}) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "href") {
      el.setAttributeNS(XLINK_NS, "xlink:href", v);
      el.setAttribute("href", v);
    } else {
      el.setAttribute(k, String(v));
    }
  }
  return el;
}

function upsertOpticalFilter(defsEl, filterId, width, height, strength, bevelRatio) {
  const mapUrl = buildDisplacementMapDataUrl(width, height, bevelRatio);
  if (!mapUrl) return;

  const existing = document.getElementById(filterId);
  if (existing) existing.remove();

  const filter = createSvgEl("filter", {
    id: filterId,
    x: "0%",
    y: "0%",
    width: "100%",
    height: "100%",
    "color-interpolation-filters": "sRGB",
  });

  filter.appendChild(
    createSvgEl("feImage", {
      href: mapUrl,
      x: "0",
      y: "0",
      width: Math.round(width),
      height: Math.round(height),
      preserveAspectRatio: "none",
      result: "dispMap",
    })
  );

  // Subtle RGB chromatic dispersion along curved glass perimeter
  const scaleR = (strength * 1.07).toFixed(2);
  const scaleG = strength.toFixed(2);
  const scaleB = (strength * 0.93).toFixed(2);

  filter.appendChild(
    createSvgEl("feDisplacementMap", {
      in: "SourceGraphic",
      in2: "dispMap",
      scale: scaleR,
      xChannelSelector: "R",
      yChannelSelector: "G",
      result: "dispR",
    })
  );
  filter.appendChild(
    createSvgEl("feColorMatrix", {
      in: "dispR",
      type: "matrix",
      values: "1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0",
      result: "onlyR",
    })
  );

  filter.appendChild(
    createSvgEl("feDisplacementMap", {
      in: "SourceGraphic",
      in2: "dispMap",
      scale: scaleG,
      xChannelSelector: "R",
      yChannelSelector: "G",
      result: "dispG",
    })
  );
  filter.appendChild(
    createSvgEl("feColorMatrix", {
      in: "dispG",
      type: "matrix",
      values: "0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0",
      result: "onlyG",
    })
  );

  filter.appendChild(
    createSvgEl("feDisplacementMap", {
      in: "SourceGraphic",
      in2: "dispMap",
      scale: scaleB,
      xChannelSelector: "R",
      yChannelSelector: "G",
      result: "dispB",
    })
  );
  filter.appendChild(
    createSvgEl("feColorMatrix", {
      in: "dispB",
      type: "matrix",
      values: "0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0",
      result: "onlyB",
    })
  );

  filter.appendChild(
    createSvgEl("feBlend", {
      in: "onlyR",
      in2: "onlyG",
      mode: "screen",
      result: "rg",
    })
  );
  filter.appendChild(
    createSvgEl("feBlend", {
      in: "rg",
      in2: "onlyB",
      mode: "screen",
      result: "chromatic",
    })
  );

  // Ultra-light optical smoothing so glass remains crystal-clear
  filter.appendChild(
    createSvgEl("feGaussianBlur", {
      in: "chromatic",
      stdDeviation: "0.28",
    })
  );

  defsEl.appendChild(filter);
}

/**
 * Registers shared high-performance optical pill filters for import buttons.
 */
function initSharedPillFilters(defsEl) {
  upsertOpticalFilter(defsEl, "lg-opt-import-single", 56, 30, 10, 0.36);
  upsertOpticalFilter(defsEl, "lg-opt-import-split", 80, 30, 10, 0.34);
}

export function bindImportPillOptics(root = document) {
  if (!supportsBackdropSvgFilter()) return;
  root.querySelectorAll(".import-control").forEach((el) => {
    const filterRef = el.classList.contains("has-more")
      ? "url(#lg-opt-import-split)"
      : "url(#lg-opt-import-single)";
    el.style.setProperty("--lg-pill-filter", filterRef);
    el.classList.add("lg-pill-optical");
  });
}

export function refreshSurfaceOptics(el) {
  const defsEl = document.getElementById("lg-filter-defs");
  if (!defsEl || !supportsBackdropSvgFilter() || !el) return;
  const rect = el.getBoundingClientRect();
  if (rect.width < 20 || rect.height < 20) return;

  const id = `lg-opt-${el.dataset.lgId}`;
  const strength = Number(el.dataset.lgStrength || 20);
  const bevel = Number(el.dataset.lgBevel || 0.32);

  upsertOpticalFilter(defsEl, id, rect.width, rect.height, strength, bevel);
  el.style.setProperty("--lg-backdrop-url", `url(#${id})`);
  el.classList.add("lg-optical-ready");
}

/**
 * Initializes all [data-lg-id] Liquid Glass surfaces and shared pill optics.
 */
export function initLiquidGlass() {
  const defsEl = document.getElementById("lg-filter-defs");
  const surfaces = Array.from(document.querySelectorAll("[data-lg-id]"));
  if (!defsEl) return;

  const canUseOpticalBackdrop = supportsBackdropSvgFilter();
  if (canUseOpticalBackdrop) {
    initSharedPillFilters(defsEl);
    bindImportPillOptics(document);
  }

  const ro =
    canUseOpticalBackdrop && typeof ResizeObserver !== "undefined"
      ? new ResizeObserver((entries) => {
          for (const entry of entries) {
            refreshSurfaceOptics(entry.target);
          }
        })
      : null;

  for (const el of surfaces) {
    if (canUseOpticalBackdrop) {
      refreshSurfaceOptics(el);
      if (ro) ro.observe(el);
    }

    el.addEventListener("pointermove", (ev) => {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const mx = ((ev.clientX - rect.left) / rect.width) * 100;
      const my = ((ev.clientY - rect.top) / rect.height) * 100;
      el.style.setProperty("--mx", `${mx.toFixed(1)}%`);
      el.style.setProperty("--my", `${my.toFixed(1)}%`);
      el.style.setProperty("--lg-spec-opacity", "0.82");
    });

    el.addEventListener("pointerleave", () => {
      el.style.setProperty("--mx", "22%");
      el.style.setProperty("--my", "16%");
      el.style.setProperty("--lg-spec-opacity", "0.38");
    });
  }
}
