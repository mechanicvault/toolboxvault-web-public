import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type MouseEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import { useT } from "../i18n/LocaleContext";
import { Button } from "./Button";
import { Panel } from "./Panel";
import { Spinner } from "./Spinner";

/**
 * The flipbook PDF reader (sheet row 224, 2026-11-21) —
 * Ryan's words: PDF documents on the site open in a
 * flipbook-style reader like his FlipHTML5 example, "an
 * arrow on the left and an arrow on the right to turn
 * pages ... and the page position shown", and the reader
 * "fits INSIDE the website on a normal page that matches
 * the theme — NOT a full-sized/full-screen page of its own;
 * it must be part of the website, embedded in the page
 * like any other panel, in both themes." (Row 224's
 * animated page-flip was removed by row 320, 2026-11-23 —
 * Ryan: "get rid of the page animations of turning, just
 * make it normal" — page changes are a plain swap.)
 *
 * One shared reader for every in-site PDF: the host passes
 * a page loader (flyer pages, attachment pages) and the
 * document's page count when it knows it up front; when it
 * doesn't, the count arrives with a page response and the
 * position line fills in. Pages are JPEGs rendered by the
 * server — nothing is embedded in an iframe. The stage
 * carries the side arrows; the bar under it carries the
 * same moves as labelled buttons (Previous page / Next
 * page), the position with a jump-to-page box, and zoom.
 * Neighbouring pages preload; strip thumbnails load as
 * they scroll into view, so a 200-page manual never renders
 * 200 pages up front.
 *
 * Row 318 (2026-11-23): the reader opens FIT TO PAGE — the
 * whole page visible inside the stage at once, never a
 * width-fit page whose lower half hides below a scroll.
 * Zoom multiplies that fitted size.
 */
export type FlipbookLoadResult = { blob: Blob; count: number | null };
export type FlipbookLoader = (page: number) => Promise<FlipbookLoadResult>;

export function Flipbook({
  title,
  initialCount,
  loadPage,
  onClose,
  actions,
}: {
  title: string;
  initialCount: number | null;
  loadPage: FlipbookLoader;
  onClose?: () => void;
  /** Host actions for the header (print, download…). */
  actions?: ReactNode;
}) {
  const t = useT();
  const [count, setCount] = useState<number | null>(initialCount);
  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1);
  // Row 318: the reader opens FIT TO PAGE — the whole page
  // inside the stage (the CSS max-fit below does that at
  // zoom 1). Zooming multiplies the FITTED size, so the
  // fitted width is measured for real: the stage box via
  // ResizeObserver, the page's natural size on image load.
  const [nat, setNat] = useState<{ w: number; h: number } | null>(null);
  const [stageBox, setStageBox] = useState<{ w: number; h: number } | null>(
    null,
  );
  const [urls, setUrls] = useState<Map<number, string>>(new Map());
  const [failed, setFailed] = useState<Set<number>>(new Set());
  const [jump, setJump] = useState("");
  const urlsRef = useRef<Map<number, string>>(new Map());
  const loadingRef = useRef<Set<number>>(new Set());
  const stageRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const stripRef = useRef<HTMLDivElement>(null);

  const fetchPage = useCallback(
    async (n: number) => {
      if (n < 1) return;
      if (count !== null && n > count) return;
      if (urlsRef.current.has(n) || loadingRef.current.has(n)) return;
      loadingRef.current.add(n);
      try {
        const { blob, count: found } = await loadPage(n);
        if (found !== null) setCount((c) => c ?? found);
        const url = URL.createObjectURL(blob);
        urlsRef.current.set(n, url);
        setUrls(new Map(urlsRef.current));
        setFailed((prev) => {
          if (!prev.has(n)) return prev;
          const next = new Set(prev);
          next.delete(n);
          return next;
        });
      } catch {
        setFailed((prev) => new Set(prev).add(n));
      } finally {
        loadingRef.current.delete(n);
      }
    },
    [count, loadPage],
  );

  // Current page + its neighbours stay warm.
  useEffect(() => {
    void fetchPage(page);
    void fetchPage(page + 1);
    void fetchPage(page + 2);
    void fetchPage(page - 1);
  }, [page, fetchPage]);

  // Object URLs die with the reader.
  useEffect(() => {
    const cache = urlsRef.current;
    return () => {
      cache.forEach((url) => URL.revokeObjectURL(url));
      cache.clear();
    };
  }, []);

  // The reader opens in the page flow (row 224: embedded,
  // never a modal) — bring it into view on open so a reader
  // seated below a list is never missed.
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const panel = stage.closest(".tv-flipbook");
    (panel ?? stage).scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  // Row 318: track the stage's box so a zoom step multiplies
  // the page's fitted size (see the --tv-page-w effect).
  // Row 381: the box is measured from the stage's BORDER box
  // (offset size minus border and padding), never from
  // clientWidth/clientHeight. The client box shrinks by the
  // scrollbar's thickness when a classic bar takes its seat,
  // and the horizontal bar has no gutter reservation — at
  // borderline zooms the fitted page width straddled the
  // stage width, so the horizontal bar flipped, the measured
  // height flipped with it (819<->804 on the rig), the page
  // width chased it (1392<->1367 at 220%) and the page shook
  // in place. The border box never depends on scrollbar
  // state, so this measurement is identical whether either
  // bar is showing — the loop has no input on either axis.
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const ro = new ResizeObserver(() => {
      const cs = getComputedStyle(stage);
      const w =
        stage.offsetWidth -
        parseFloat(cs.borderLeftWidth) -
        parseFloat(cs.borderRightWidth) -
        parseFloat(cs.paddingLeft) -
        parseFloat(cs.paddingRight);
      const h =
        stage.offsetHeight -
        parseFloat(cs.borderTopWidth) -
        parseFloat(cs.borderBottomWidth) -
        parseFloat(cs.paddingTop) -
        parseFloat(cs.paddingBottom);
      setStageBox((prev) =>
        prev && Math.abs(prev.w - w) <= 1 && Math.abs(prev.h - h) <= 1
          ? prev
          : { w, h },
      );
    });
    ro.observe(stage);
    return () => ro.disconnect();
  }, []);

  // Row 318: while zoomed, hand the stage the page's exact
  // display width — fitted width × zoom — as a CSS variable
  // (the is-zoomed stage class consumes it). At zoom 1 the
  // variable is removed and the pure CSS fit rules.
  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    if (zoom > 1 && nat && stageBox) {
      const fitW = Math.min(stageBox.w, stageBox.h * (nat.w / nat.h));
      stage.style.setProperty("--tv-page-w", `${Math.round(fitW * zoom)}px`);
    } else {
      stage.style.removeProperty("--tv-page-w");
    }
  }, [zoom, nat, stageBox]);

  // Row 320: a page change is a plain swap — no turn
  // animation, no delay. Row 382 (2026-11-25) supersedes
  // the zoom half of that row's reset: a page turn KEEPS
  // the reader's zoom (Ryan: "the next page should keep
  // the zoom level i already have") — only the Reset view
  // control returns to fit. Scroll still starts at the
  // top of the new page.
  const goTo = useCallback(
    (n: number) => {
      if (count === null) return;
      const next = Math.min(count, Math.max(1, n));
      if (next === page) return;
      if (stageRef.current) {
        stageRef.current.scrollTop = 0;
        stageRef.current.scrollLeft = 0;
      }
      setPage(next);
    },
    [count, page],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null;
      if (
        el &&
        (el.tagName === "INPUT" ||
          el.tagName === "TEXTAREA" ||
          el.tagName === "SELECT" ||
          el.isContentEditable)
      ) {
        return;
      }
      if (e.key === "ArrowRight") goTo(page + 1);
      if (e.key === "ArrowLeft") goTo(page - 1);
      // Row 455 (audit #23, owner agreed 2026-11-29): Escape
      // closes the reader, like every other overlay on the
      // site. (In fullscreen the browser takes the first
      // Escape to leave fullscreen — the standard seat —
      // and this handler closes the embedded reader.)
      if (e.key === "Escape") onClose?.();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [page, goTo, onClose]);

  // Row 373 (2026-11-25): the strip NEVER moves on a page
  // change. The old "keep the picked thumbnail in view"
  // effect called scrollIntoView({inline: "center"}) on
  // every page change — it re-centered the strip on the
  // picked thumbnail AND scrolled every scrollable ancestor
  // with it, the browser window included, so in the preview
  // popup the whole view jumped and the arrows moved under
  // the pointer. Ryan's words: the thumbnail you click
  // "shouldnt center itself, it should just get highlighted
  // and show you that page in the window" — and paging must
  // never move the window. The strip's scroll position is
  // the reader's own business (scrollbar + drag, below).

  // Row 373: drag the page itself to pan — the stage wears
  // a grab hand (the CSS), and a press-and-move scrolls the
  // stage under the pointer, so a zoomed-in reader walks
  // the page around instead of hunting for scrollbars.
  // Presses that start on a control (the arrows) never pan.
  const panRef = useRef<{
    x: number;
    y: number;
    sl: number;
    st: number;
  } | null>(null);
  const [panning, setPanning] = useState(false);
  // Row 455 (audit #23): a press that begins on the stage's
  // own dark margin (not the page, not a control) and ends
  // without ever becoming a pan is a margin click — it
  // closes the reader, like the margin of every other
  // overlay on the site.
  const marginPressRef = useRef(false);
  const onStagePointerDown = (e: PointerEvent<HTMLDivElement>) => {
    marginPressRef.current = false;
    if (e.button !== 0) return;
    if ((e.target as HTMLElement).closest("button")) return;
    const stage = stageRef.current;
    if (!stage) return;
    marginPressRef.current = e.target === stage;
    panRef.current = {
      x: e.clientX,
      y: e.clientY,
      sl: stage.scrollLeft,
      st: stage.scrollTop,
    };
  };
  const onStagePointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const pan = panRef.current;
    const stage = stageRef.current;
    if (!pan || !stage) return;
    const dx = e.clientX - pan.x;
    const dy = e.clientY - pan.y;
    if (!panning && Math.abs(dx) + Math.abs(dy) > 3) setPanning(true);
    stage.scrollLeft = pan.sl - dx;
    stage.scrollTop = pan.st - dy;
  };
  const endPan = () => {
    panRef.current = null;
    marginPressRef.current = false;
    setPanning(false);
  };
  const onStagePointerUp = () => {
    // Row 455: release of a margin press that never panned
    // is a margin click — close. A real pan (the press
    // moved) never closes.
    if (marginPressRef.current && !panning) onClose?.();
    endPan();
  };

  // Row 373: the thumbnail strip drags sideways — press and
  // pull to walk the row when the thumbnails overflow it.
  // A pull that actually moved swallows the click it ends
  // with, so dragging across a thumbnail never turns a page.
  const stripDragRef = useRef<{
    x: number;
    sl: number;
    moved: boolean;
  } | null>(null);
  const stripSwallowRef = useRef(false);
  const onStripPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    const strip = stripRef.current;
    if (!strip) return;
    stripDragRef.current = { x: e.clientX, sl: strip.scrollLeft, moved: false };
  };
  const onStripPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const drag = stripDragRef.current;
    const strip = stripRef.current;
    if (!drag || !strip) return;
    const dx = e.clientX - drag.x;
    if (Math.abs(dx) > 6) drag.moved = true;
    if (drag.moved) strip.scrollLeft = drag.sl - dx;
  };
  const endStripDrag = (commit: boolean) => {
    // Only a release over the strip is followed by a click
    // worth swallowing; a drag abandoned outside it leaves
    // no click behind, and the flag must not linger to eat
    // the next genuine click.
    if (commit && stripDragRef.current?.moved) {
      stripSwallowRef.current = true;
    }
    stripDragRef.current = null;
  };
  const onStripClickCapture = (e: MouseEvent<HTMLDivElement>) => {
    if (!stripSwallowRef.current) return;
    stripSwallowRef.current = false;
    e.preventDefault();
    e.stopPropagation();
  };

  // Strip thumbnails load as they scroll into view.
  useEffect(() => {
    const strip = stripRef.current;
    if (!strip || count === null) return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            const n = Number(
              (entry.target as HTMLElement).dataset.page ?? 0,
            );
            if (n >= 1) void fetchPage(n);
          }
        }
      },
      { root: strip, rootMargin: "0px 240px 0px 240px" },
    );
    strip
      .querySelectorAll("[data-page]")
      .forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, [count, fetchPage]);

  const pageOf = (n: number) =>
    t("flipbook.pageOf")
      .replace("{page}", String(n))
      .replace("{count}", String(count ?? "…"));
  const shownPage = page;
  const currentUrl = urls.get(page);
  const currentFailed = failed.has(page);

  const headerActions = (
    <>
      {actions}
      <Button
        variant="secondary"
        size="sm"
        onClick={() => void frameRef.current?.requestFullscreen?.()}
      >
        {t("flipbook.fullScreen")}
      </Button>
      {onClose && (
        <Button variant="secondary" size="sm" onClick={onClose}>
          {t("flipbook.close")}
        </Button>
      )}
    </>
  );

  return (
    <Panel title={title} actions={headerActions} className="tv-flipbook">
      {/* Row 376: the frame wraps the scrolling stage and carries
        * the side arrows, so the arrows pin to the VIEWING WINDOW
        * (the frame never scrolls) instead of riding with the
        * zoomed page. Fullscreen targets the frame for the same
        * reason — the arrows stay on screen in fullscreen too. */}
      <div className="tv-flipbook-frame" ref={frameRef}>
      <div
        className={
          "tv-flipbook-stage" +
          (zoom > 1 ? " is-zoomed" : "") +
          (panning ? " is-panning" : "")
        }
        ref={stageRef}
        onPointerDown={onStagePointerDown}
        onPointerMove={onStagePointerMove}
        onPointerUp={onStagePointerUp}
        onPointerCancel={endPan}
        onPointerLeave={endPan}
      >
        {currentUrl ? (
          <img
            className="tv-flipbook-page"
            src={currentUrl}
            alt={pageOf(page)}
            draggable={false}
            onLoad={(e) => {
              const img = e.currentTarget;
              if (img.naturalWidth > 0) {
                setNat({ w: img.naturalWidth, h: img.naturalHeight });
              }
            }}
          />
        ) : currentFailed ? (
          <div className="tv-flipbook-missing">
            <p>{t("flipbook.pageLoadError")}</p>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void fetchPage(page)}
            >
              {t("flipbook.retry")}
            </Button>
          </div>
        ) : (
          <Spinner label="Loading…" />
        )}
      </div>
        <button
          type="button"
          className="tv-flip-arrow tv-flip-arrow--prev"
          aria-label={t("flipbook.prevPage")}
          title={t("flipbook.prevPage")}
          disabled={page <= 1}
          onClick={() => goTo(page - 1)}
        >
          <span aria-hidden="true">‹</span>
        </button>
        <button
          type="button"
          className="tv-flip-arrow tv-flip-arrow--next"
          aria-label={t("flipbook.nextPage")}
          title={t("flipbook.nextPage")}
          disabled={(count !== null && page >= count)}
          onClick={() => goTo(page + 1)}
        >
          <span aria-hidden="true">›</span>
        </button>
      </div>

      <div className="tv-flipbook-bar">
        <Button
          variant="secondary"
          size="sm"
          disabled={page <= 1}
          onClick={() => goTo(page - 1)}
        >
          {t("flipbook.prevPage")}
        </Button>
        <span className="tv-flipbook-count">{pageOf(shownPage)}</span>
        {count !== null && count > 1 && (
          <form
            className="tv-flipbook-jump"
            onSubmit={(e) => {
              e.preventDefault();
              const n = Number(jump);
              if (Number.isFinite(n) && n >= 1) goTo(Math.trunc(n));
              setJump("");
            }}
          >
            <label className="tv-flipbook-jump-label" htmlFor="tv-flip-jump">
              {t("flipbook.goToPage")}
            </label>
            <input
              id="tv-flip-jump"
              className="tv-flipbook-jump-input"
              type="number"
              min={1}
              max={count}
              value={jump}
              onChange={(e) => setJump(e.target.value)}
            />
            <Button type="submit" variant="secondary" size="sm">
              {t("flipbook.go")}
            </Button>
          </form>
        )}
        <Button
          variant="secondary"
          size="sm"
          disabled={(count !== null && page >= count)}
          onClick={() => goTo(page + 1)}
        >
          {t("flipbook.nextPage")}
        </Button>
        <span className="tv-flipbook-zoom">
          {/* Row 373: zoom is an on-screen scroll bar — a
              slider the reader drags — not stepper buttons. */}
          <label className="tv-flipbook-zoom-label" htmlFor="tv-flip-zoom">
            {t("flipbook.zoom")}
          </label>
          <input
            id="tv-flip-zoom"
            className="tv-flipbook-zoom-slider"
            type="range"
            min={1}
            max={4}
            step={0.05}
            value={zoom}
            aria-label={t("flipbook.zoom")}
            onChange={(e) => setZoom(Number(e.target.value))}
          />
          <span className="tv-flipbook-zoom-value">
            {Math.round(zoom * 100)}%
          </span>
          <Button
            variant="secondary"
            size="sm"
            disabled={zoom === 1}
            onClick={() => setZoom(1)}
          >
            {t("flipbook.resetView")}
          </Button>
        </span>
      </div>

      {/* Row 373: the strip's seat is RESERVED from the
          first render (it renders, empty, while the count
          is still arriving, and its height is fixed in the
          CSS) — the panel is one fixed height from open to
          close, so nothing under it, the stage included,
          ever shifts as pages and thumbnails load. A
          one-page document is the only reader with no
          strip at all. */}
      {count !== 1 && (
        <div
          className="tv-flipbook-strip"
          ref={stripRef}
          onPointerDown={onStripPointerDown}
          onPointerMove={onStripPointerMove}
          onPointerUp={() => endStripDrag(true)}
          onPointerCancel={() => endStripDrag(false)}
          onPointerLeave={() => endStripDrag(false)}
          onClickCapture={onStripClickCapture}
        >
          {count !== null &&
            Array.from({ length: count }, (_, i) => i + 1).map((n) => {
              const url = urls.get(n);
              return (
                <button
                  key={n}
                  type="button"
                  data-page={n}
                  className={
                    "tv-flipbook-thumb" + (n === page ? " is-active" : "")
                  }
                  aria-label={pageOf(n)}
                  aria-current={n === page ? "true" : undefined}
                  onClick={() => goTo(n)}
                >
                  {url ? (
                    <img src={url} alt="" draggable={false} />
                  ) : (
                    <span className="tv-flipbook-thumbph">{n}</span>
                  )}
                  <span className="tv-flipbook-thumbnum">{n}</span>
                </button>
              );
            })}
        </div>
      )}
    </Panel>
  );
}
