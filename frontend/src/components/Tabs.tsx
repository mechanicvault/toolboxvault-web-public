import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";

import { AlertPill } from "../lib/alertCounts";
import { useTabOrder } from "../lib/useTabOrder";

export interface TabItem {
  id: string;
  label: string;
  content: ReactNode;
  disabled?: boolean;
  /** Notification count bubble on the tab (sheet row 190): the
   *  shared red pill beside the label. Absent or 0 = no bubble. */
  badge?: number;
  /** Extra class on this one tab's button, for a build
   *  that needs a single tab to wear something extra. */
  className?: string;
}

interface TabsProps {
  tabs: TabItem[];
  /** Controlled active tab id; omit for internal state. */
  activeId?: string;
  onChange?: (id: string) => void;
  defaultActiveId?: string;
  /** Optional extra content rendered in the SAME row as the
   *  tab strip, after the tabs — a sibling of the tablist, never
   *  inside it (ARIA: a tablist holds tabs only). Inventory uses
   *  it for the starred-category shortcut links. Absent = the
   *  strip renders exactly as it always has. */
  stripExtra?: ReactNode;
  /** Wrap the strip onto as many rows as it needs instead of
   *  scrolling sideways (sheet row 291): every tab stays
   *  visible and reachable, nothing hides off the right edge.
   *  For long fixed section lists (Admin) where a hidden tab
   *  is a section the user cannot find. Absent = the strip
   *  scrolls sideways exactly as it always has. */
  wrap?: boolean;
  /** With `stripExtra`: render the extra BETWEEN the tabs —
   *  right after the tab with this id — instead of after all of
   *  them. The strip splits into two tablists around the extra
   *  (each still holds tabs only). Inventory's row is All ·
   *  starred categories (owner spec 2026-10-25). Absent
   *  = the extra rides after the tabs, as before. */
  stripExtraAfterId?: string;
  /** Per-user tab order (sheet row 433): the page-layout store
   *  key this strip's arrangement is saved under (e.g.
   *  "tabs-inventory"). When present, a long press picks a tab
   *  up and it drags to a new position; the order is kept for
   *  the user. Absent = the strip renders in registered order
   *  with no drag, exactly as before. */
  orderKey?: string;
}

/** How long a press must hold before a tab picks up (row 433).
 *  Long enough that a tap or the start of a scroll never arms
 *  it; short enough to feel responsive. Movement past 8px
 *  before the timer fires disarms — that was a scroll. */
const LONG_PRESS_MS = 420;
const PRESS_MOVE_TOLERANCE = 8;

interface PendingPress {
  id: string;
  pointerId: number;
  x: number;
  y: number;
  timer: number;
}

interface TabDrag {
  id: string;
  pointerId: number;
  /** Pointer position minus the tab's visual top-left at arm
   *  time: where inside the tab the user grabbed it. */
  grabDX: number;
  grabDY: number;
  /** The order when the drag began (drop commits only a
   *  CHANGED order; Escape returns here). */
  fromOrder: string[];
  /** The live order while dragging — mirrored synchronously
   *  in this ref (the synchronous-truth rule: a drop in the
   *  same task as the last retarget must read the freshest
   *  order, not a render-synced copy). */
  order: string[];
}

/** Tab strip + panel. Accent underlines the active tab (and glows in steel).
 *
 * ARIA tab pattern (F2-10): only the active tab is in the Tab order
 * (roving tabindex); ArrowLeft/ArrowRight move focus AND selection
 * between enabled tabs, wrapping at the ends; Home/End jump.
 *
 * Tab reorder (row 433): with an `orderKey`, a long press on a
 * tab picks it up — it lifts, follows the pointer, and the
 * other tabs yield live (FLIP) to the slot it hovers; dropping
 * commits the new order to the user's layout store. A plain
 * click still just selects, and a press that moves early is a
 * scroll, never a pickup. */
export function Tabs({ tabs, activeId, onChange, defaultActiveId, stripExtra, stripExtraAfterId, wrap, orderKey }: TabsProps) {
  const [local, setLocal] = useState(defaultActiveId ?? tabs[0]?.id);
  const active = activeId ?? local;

  const { orderedIds, commitOrder } = useTabOrder(
    orderKey,
    tabs.map((t) => t.id),
  );
  const [liveOrder, setLiveOrder] = useState<string[] | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const renderIds = liveOrder ?? orderedIds;
  const byId = new Map(tabs.map((t) => [t.id, t]));
  const renderTabs = renderIds
    .map((id) => byId.get(id))
    .filter((t): t is TabItem => t !== undefined);

  // `selected` is the tab that wears the active state; it can be
  // NONE when a controlled caller passes an activeId that matches
  // no tab (Inventory's shelf: a starred-category filter is the
  // active thing, not the "All" tab). `current` still falls back
  // to the first tab so the panel always has content to show.
  const selected = renderTabs.find((t) => t.id === active);
  const current = selected ?? renderTabs[0];
  const btnRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  /* ---- row 433 drag state (refs: gestures live outside render) ---- */
  const pendingRef = useRef<PendingPress | null>(null);
  const dragRef = useRef<TabDrag | null>(null);
  /** The tab wearing the lift (the dragged tab, and briefly the
   *  settling tab on drop while it glides home). */
  const liftedRef = useRef<string | null>(null);
  /** True between drop/cancel and the settle glide finishing:
   *  the lifted tab animates to its slot at scale 1. */
  const settlingRef = useRef(false);
  /** Applied transforms, per tab id — the FLIP math reads an
   *  element's layout position as rect minus its transform. */
  const txRef = useRef(new Map<string, { x: number; y: number }>());
  /** Visual positions captured just before an order change;
   *  the layout effect FLIPs every tab from there. */
  const beforeRef = useRef(new Map<string, { x: number; y: number }>());
  /** The click a drag leaves behind (pointerup fires one on the
   *  button) must not also select the tab it lands on. */
  const suppressClickRef = useRef(false);
  const renderIdsRef = useRef(renderIds);
  renderIdsRef.current = renderIds;

  function setTx(id: string, x: number, y: number, animate: boolean) {
    const el = btnRefs.current[id];
    if (!el) return;
    txRef.current.set(id, { x, y });
    const lifted = liftedRef.current === id && !settlingRef.current;
    el.style.transform =
      x === 0 && y === 0 && !lifted
        ? ""
        : `translate(${x}px, ${y}px)${lifted ? " scale(1.04)" : ""}`;
    if (animate) {
      el.classList.add("tv-tab--flip");
      el.addEventListener(
        "transitionend",
        function h(ev) {
          if (ev.propertyName !== "transform") return;
          el.removeEventListener("transitionend", h);
          const t = txRef.current.get(id);
          if (t && t.x === 0 && t.y === 0 && liftedRef.current !== id) {
            el.style.transform = "";
            el.classList.remove("tv-tab--flip");
          }
        },
      );
    } else {
      el.classList.remove("tv-tab--flip");
    }
  }

  function captureVisuals() {
    const map = new Map<string, { x: number; y: number }>();
    for (const id of renderIdsRef.current) {
      const el = btnRefs.current[id];
      if (!el) continue;
      const r = el.getBoundingClientRect();
      map.set(id, { x: r.left, y: r.top });
    }
    beforeRef.current = map;
  }

  // FLIP: after any render that followed a capture, every tab
  // starts where it visually was and glides to where it now
  // sits. The dragged tab is re-glued to the pointer instead
  // (its next pointermove takes it from there).
  useLayoutEffect(() => {
    if (beforeRef.current.size === 0) return;
    const before = beforeRef.current;
    beforeRef.current = new Map();
    const drag = dragRef.current;
    for (const tab of renderTabs) {
      const el = btnRefs.current[tab.id];
      const prev = before.get(tab.id);
      if (!el || !prev) continue;
      const rect = el.getBoundingClientRect();
      const cur = txRef.current.get(tab.id) ?? { x: 0, y: 0 };
      const nx = prev.x - (rect.left - cur.x);
      const ny = prev.y - (rect.top - cur.y);
      if (drag && tab.id === drag.id) {
        setTx(tab.id, nx, ny, false);
      } else if (Math.abs(nx) > 0.5 || Math.abs(ny) > 0.5) {
        setTx(tab.id, nx, ny, false);
        void el.offsetWidth;
        setTx(tab.id, 0, 0, true);
      } else if (cur.x !== 0 || cur.y !== 0) {
        setTx(tab.id, 0, 0, false);
      }
    }
    // renderTabs is rebuilt per render; the effect keys off the
    // capture flag, not the array identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  });

  function armDrag() {
    const pending = pendingRef.current;
    if (!pending) return;
    pendingRef.current = null;
    const el = btnRefs.current[pending.id];
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const order = [...renderIdsRef.current];
    dragRef.current = {
      id: pending.id,
      pointerId: pending.pointerId,
      grabDX: pending.x - rect.left,
      grabDY: pending.y - rect.top,
      fromOrder: order,
      order,
    };
    liftedRef.current = pending.id;
    settlingRef.current = false;
    setDragId(pending.id);
    setLiveOrder(order);
    setTx(pending.id, 0, 0, false);
  }

  function endDrag(commit: boolean) {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    captureVisuals();
    suppressClickRef.current = true;
    if (commit) {
      const changed =
        drag.order.length !== drag.fromOrder.length ||
        drag.order.some((id, i) => id !== drag.fromOrder[i]);
      if (changed) commitOrder(drag.order);
    }
    settlingRef.current = true;
    setLiveOrder(null);
    setDragId(null);
    window.setTimeout(() => {
      if (liftedRef.current === drag.id) {
        liftedRef.current = null;
        settlingRef.current = false;
        const el = btnRefs.current[drag.id];
        if (el) el.style.transform = "";
        txRef.current.delete(drag.id);
      }
    }, 260);
  }

  /** Where the dragged tab would land for a pointer at (x, y):
   *  an index into the order WITHOUT the dragged tab. Reading
   *  order decides "before": an earlier row, or the same row
   *  band and left of the tab's centre — so wrapped strips
   *  (Admin) retarget correctly too. */
  function insertionIndex(x: number, y: number, drag: TabDrag): number {
    const others = drag.order.filter((id) => id !== drag.id);
    for (let i = 0; i < others.length; i++) {
      const el = btnRefs.current[others[i]];
      if (!el) continue;
      const r = el.getBoundingClientRect();
      const cur = txRef.current.get(others[i]) ?? { x: 0, y: 0 };
      const cx = r.left - cur.x + r.width / 2;
      const cy = r.top - cur.y + r.height / 2;
      const halfH = r.height / 2;
      if (y < cy - halfH) return i;
      if (Math.abs(y - cy) <= halfH && x < cx) return i;
    }
    return others.length;
  }

  // Window gesture listeners (the HomeShell carry idiom):
  // registered once; every decision reads the refs.
  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      const pending = pendingRef.current;
      if (pending && e.pointerId === pending.pointerId) {
        if (
          Math.hypot(e.clientX - pending.x, e.clientY - pending.y) >
          PRESS_MOVE_TOLERANCE
        ) {
          // A press that moves early is a scroll, not a pickup.
          window.clearTimeout(pending.timer);
          pendingRef.current = null;
        }
        return;
      }
      const drag = dragRef.current;
      if (!drag || e.pointerId !== drag.pointerId) return;
      const el = btnRefs.current[drag.id];
      if (!el) return;
      const cur = txRef.current.get(drag.id) ?? { x: 0, y: 0 };
      const rect = el.getBoundingClientRect();
      setTx(
        drag.id,
        e.clientX - drag.grabDX - (rect.left - cur.x),
        e.clientY - drag.grabDY - (rect.top - cur.y),
        false,
      );
      const at = insertionIndex(e.clientX, e.clientY, drag);
      const others = drag.order.filter((id) => id !== drag.id);
      const next = [...others];
      next.splice(at, 0, drag.id);
      if (next.some((id, i) => id !== drag.order[i])) {
        captureVisuals();
        drag.order = next;
        setLiveOrder(next);
      }
    };
    const onUp = (e: PointerEvent) => {
      const pending = pendingRef.current;
      if (pending && e.pointerId === pending.pointerId) {
        window.clearTimeout(pending.timer);
        pendingRef.current = null;
        return;
      }
      if (dragRef.current && e.pointerId === dragRef.current.pointerId) {
        endDrag(true);
      }
    };
    const onCancel = (e: PointerEvent) => {
      const pending = pendingRef.current;
      if (pending && e.pointerId === pending.pointerId) {
        window.clearTimeout(pending.timer);
        pendingRef.current = null;
      }
      if (dragRef.current && e.pointerId === dragRef.current.pointerId) {
        endDrag(false);
      }
    };
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (pendingRef.current) {
        window.clearTimeout(pendingRef.current.timer);
        pendingRef.current = null;
      }
      if (dragRef.current) endDrag(false);
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onCancel);
      window.removeEventListener("keydown", onKey);
    };
    // The handlers speak only through refs and setState; the
    // registration is mount-once by design.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function onTabPointerDown(e: ReactPointerEvent, tab: TabItem) {
    if (!orderKey || tab.disabled || tabs.length < 2) return;
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (pendingRef.current || dragRef.current) return;
    const { pointerId, clientX: x, clientY: y } = e;
    const timer = window.setTimeout(() => {
      if (pendingRef.current?.pointerId === pointerId) armDrag();
    }, LONG_PRESS_MS);
    pendingRef.current = { id: tab.id, pointerId, x, y, timer };
  }

  function select(id: string) {
    if (activeId === undefined) setLocal(id);
    onChange?.(id);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    const enabled = renderTabs.filter((t) => !t.disabled);
    if (enabled.length === 0) return;
    const currentIdx = Math.max(0, enabled.findIndex((t) => t.id === current?.id));
    let nextIdx = currentIdx;
    if (e.key === "Home") nextIdx = 0;
    else if (e.key === "End") nextIdx = enabled.length - 1;
    else if (e.key === "ArrowRight") nextIdx = (currentIdx + 1) % enabled.length;
    else if (e.key === "ArrowLeft") nextIdx = (currentIdx - 1 + enabled.length) % enabled.length;
    const next = enabled[nextIdx];
    if (!next) return;
    e.preventDefault();
    select(next.id);
    btnRefs.current[next.id]?.focus();
  }

  function renderTab(tab: TabItem) {
    return (
      <button
        key={tab.id}
        ref={(el) => { btnRefs.current[tab.id] = el; }}
        role="tab"
        id={`tab-${tab.id}`}
        aria-selected={selected?.id === tab.id}
        aria-controls={`tabpanel-${tab.id}`}
        tabIndex={selected?.id === tab.id ? 0 : -1}
        disabled={tab.disabled}
        className={
          (tab.className ? `tv-tab ${tab.className}` : "tv-tab") +
          (dragId === tab.id ? " tv-tab--drag" : "")
        }
        onPointerDown={(e) => onTabPointerDown(e, tab)}
        onClick={() => {
          if (suppressClickRef.current) {
            suppressClickRef.current = false;
            return;
          }
          select(tab.id);
        }}
      >
        {tab.label}
        {tab.badge ? <AlertPill count={tab.badge} /> : null}
      </button>
    );
  }

  // The split strip (stripExtraAfterId): two tablists around the
  // extra, so the visual order is tabs-head · extra · tabs-tail
  // while each tablist still holds tabs only. Keyboard nav is
  // unchanged — the handler works off the full tab list and is
  // attached to both tablists. The split follows the RENDER
  // order, so a dragged tab carries the extra's anchor with it
  // exactly as a click-order change would.
  const splitAt =
    stripExtra && stripExtraAfterId
      ? renderTabs.findIndex((t) => t.id === stripExtraAfterId)
      : -1;
  const headTabs = splitAt >= 0 ? renderTabs.slice(0, splitAt + 1) : renderTabs;
  const tailTabs = splitAt >= 0 ? renderTabs.slice(splitAt + 1) : [];

  const stripClass = (base: string) =>
    dragId ? `${base} tv-tabs--dragging` : base;

  return (
    <div>
      <div
        className={stripExtra ? "tv-tabs-row tv-tabs-row--extra" : "tv-tabs-row"}
        onContextMenu={(e) => {
          // A long press on touch must not summon the context
          // menu mid-gesture.
          if (pendingRef.current || dragRef.current) e.preventDefault();
        }}
      >
        <div className={stripClass(wrap ? "tv-tabs tv-tabs--wrap" : "tv-tabs")} role="tablist" aria-label="Sections" onKeyDown={onKeyDown}>
          {headTabs.map(renderTab)}
        </div>
        {stripExtra}
        {tailTabs.length > 0 && (
          <div className={stripClass("tv-tabs")} role="tablist" aria-label="Sections" onKeyDown={onKeyDown}>
            {tailTabs.map(renderTab)}
          </div>
        )}
      </div>
      {current && (
        <div
          className="tv-tabpanel"
          role="tabpanel"
          id={`tabpanel-${current.id}`}
          aria-labelledby={`tab-${current.id}`}
        >
          {current.content}
        </div>
      )}
    </div>
  );
}
