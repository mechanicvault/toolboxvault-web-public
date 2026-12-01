/**
 * One-piece folder tabs (owner, 2026-11-30) — see
 * theme/themes/railsteel-tabs.css.
 *
 * Each tabbed box draws its tab + panel as ONE clip-path shape.
 * The shape needs to know how wide the tab is, and the tab is as
 * wide as its title, so this measures every tabbed box's title
 * and writes the width into the box's --tvt-tab-w. It re-measures
 * when boxes mount/change (MutationObserver), when the window
 * resizes, and once the web fonts have loaded.
 *
 * The HOME header's tab is sized the same way from its title row
 * (arrows + HOME), plus TAB_TAIL of room before the slope.
 */

const WIDGET_SEL = ".tv-home-frame .tv-home-widget";
const HOME_SEL = ".tv-panel:has(> .tv-secpage-head .tv-home-add-wrap)";
const TITLE_SEL = ".tv-widget-title, .tv-panel-title";
/** Space after the title text before the slope starts (px). */
const TAB_TAIL = 22;

function sizeBox(box: HTMLElement, title: Element | null, extraLeft = 0) {
  if (!title) return;
  const b = box.getBoundingClientRect();
  // The title's text width (a block-level title stretches; measure its content).
  const range = document.createRange();
  range.selectNodeContents(title);
  const t = range.getBoundingClientRect();
  if (!t.width) return;
  const w = Math.ceil(Math.max(t.right, b.left + extraLeft) - b.left + TAB_TAIL);
  const next = `${w}px`;
  if (box.style.getPropertyValue("--tvt-tab-w") !== next) {
    box.style.setProperty("--tvt-tab-w", next);
  }
}

function measureAll() {
  // Row 475 (owner, 2026-11-30): every widget tab is the SAME
  // width — uniform. Measure each title, then set every
  // widget box's tab width to the widest one on the page.
  const boxes = [...document.querySelectorAll<HTMLElement>(WIDGET_SEL)];
  let uniform = 0;
  const widths = boxes.map((box) => {
    const title = box.querySelector(TITLE_SEL);
    if (!title) return 0;
    const b = box.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(title);
    const t = range.getBoundingClientRect();
    if (!t.width) return 0;
    const w = Math.ceil(t.right - b.left + TAB_TAIL);
    if (w > uniform) uniform = w;
    return w;
  });
  boxes.forEach((box, i) => {
    if (!widths[i] || !uniform) return;
    const next = `${uniform}px`;
    if (box.style.getPropertyValue("--tvt-tab-w") !== next) {
      box.style.setProperty("--tvt-tab-w", next);
    }
  });
  let home: HTMLElement | null = null;
  try {
    home = document.querySelector<HTMLElement>(HOME_SEL);
  } catch {
    home = null; // a browser without :has() keeps the CSS default width
  }
  if (home) {
    sizeBox(home, home.querySelector(".tv-secpage-title"));
    alignHomeToSearch(home);
  }
}

/**
 * The HOME tab's slope runs parallel to the search tab's slope
 * (both 45°), SLOPE_GAP px apart measured along the row. Only when
 * the search is in its desktop drop tab; otherwise the HOME tab
 * stays sized to its title.
 */
const SLOPE_GAP = 96;
function alignHomeToSearch(home: HTMLElement) {
  const search = document.querySelector<HTMLElement>(".tv-topbar .tv-hsearch");
  const bar = document.querySelector<HTMLElement>(".tv-topbar");
  if (!search || !bar || getComputedStyle(search).position !== "absolute") return;
  const s = search.getBoundingClientRect();
  const hb = bar.getBoundingClientRect().bottom;
  const p = home.getBoundingClientRect();
  // Search slope: x - y = s.left - hb. HOME slope top corner at y = p.top.
  const end = s.left + (p.top - hb) - SLOPE_GAP;
  const w = Math.round(end - p.left);
  const current = parseFloat(home.style.getPropertyValue("--tvt-tab-w")) || 0;
  if (w > current) home.style.setProperty("--tvt-tab-w", `${w}px`);
}

let queued = false;
function schedule() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => {
    queued = false;
    measureAll();
  });
}

export function installTabShapes() {
  if (typeof window === "undefined") return;
  schedule();
  window.addEventListener("resize", schedule);
  if (document.fonts?.ready) document.fonts.ready.then(schedule).catch(() => {});
  const mo = new MutationObserver(schedule);
  mo.observe(document.body, { childList: true, subtree: true, characterData: true });
}
