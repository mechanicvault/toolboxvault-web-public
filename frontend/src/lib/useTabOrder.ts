import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api } from "./api";

/**
 * TAB ORDER — the per-user arrangement of a page's tab strip
 * (owner directive, sheet row 433, 2026-11-28: on any page
 * with tabs, a long press picks a tab up and it drags to its
 * new place; the order is the user's and it is KEPT).
 *
 * Storage rides the page-layout store (GET/PUT
 * /core/layouts/{pageKey}) — the same owner-scoped store the
 * Home widgets use, no new backend: the layout for page key
 * `tabs-<page>` is one block entry per tab id, in the user's
 * order ({key: tabId, visible: true} — visibility is not a
 * tab concept; the field is the store's shape).
 *
 * Resolution matches the layout store's standing rules:
 * stored ids that still exist keep their stored relative
 * order; tabs the stored order does not carry (new since
 * the user arranged) follow in their registered order;
 * stored ids for tabs that no longer exist are ignored.
 * Signed out (or the read failing) = registered order, and
 * a save is skipped — the arrangement still applies for the
 * session from local state.
 */

interface StoredLayoutResponse {
  page_key: string;
  blocks: { key: string; visible: boolean }[];
}

/** Pure resolution: registered ids + stored order → render order. */
export function resolveTabOrder(
  ids: readonly string[],
  stored: readonly string[] | null,
): string[] {
  if (!stored || stored.length === 0) return [...ids];
  const known = new Set(ids);
  const out: string[] = [];
  const taken = new Set<string>();
  for (const id of stored) {
    if (known.has(id) && !taken.has(id)) {
      out.push(id);
      taken.add(id);
    }
  }
  for (const id of ids) {
    if (!taken.has(id)) out.push(id);
  }
  return out;
}

export interface TabOrder {
  /** Tab ids in the order to render (registered order until
   *  the stored order lands, then the user's). */
  orderedIds: string[];
  /** Commit a new order: local state at once, then the store. */
  commitOrder: (ids: string[]) => void;
}

export function useTabOrder(
  orderKey: string | undefined,
  ids: readonly string[],
): TabOrder {
  const [stored, setStored] = useState<string[] | null>(null);
  const idsKey = ids.join(",");
  const idsRef = useRef(ids);
  idsRef.current = ids;

  useEffect(() => {
    if (!orderKey) return;
    // Signed out there is no per-user store to read; the api
    // helper would 401 — never fire the request at all.
    if (!localStorage.getItem("tv-token")) return;
    let live = true;
    api<StoredLayoutResponse>(`/core/layouts/${orderKey}`)
      .then((data) => {
        if (!live) return;
        const keys = Array.isArray(data?.blocks)
          ? data.blocks
              .map((b) => b?.key)
              .filter((k): k is string => typeof k === "string")
          : [];
        setStored(keys);
      })
      .catch(() => {
        // A failed read renders the registered order — the
        // page never breaks because an arrangement couldn't
        // load (the layout store's standing rule).
        if (live) setStored([]);
      });
    return () => {
      live = false;
    };
  }, [orderKey]);

  const orderedIds = useMemo(
    () => resolveTabOrder(idsRef.current, stored),
    // ids are captured via their key signature: callers rebuild
    // the tab array per render but the id set is stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [idsKey, stored],
  );

  const commitOrder = useCallback(
    (next: string[]) => {
      setStored(next);
      if (!orderKey) return;
      if (!localStorage.getItem("tv-token")) return;
      api(`/core/layouts/${orderKey}`, {
        method: "PUT",
        body: JSON.stringify({
          blocks: next.map((id) => ({ key: id, visible: true })),
        }),
      }).catch(() => {
        // The session keeps the order from local state; a
        // failed save is not worth breaking the page over.
      });
    },
    [orderKey],
  );

  return { orderedIds, commitOrder };
}
