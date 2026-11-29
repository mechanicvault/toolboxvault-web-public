/**
 * Tool-input lab: once the user says "use this", later updates to
 * the same lookup (the background job landing, or the full import
 * finishing) flow into the draft by themselves.
 */
import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

import type { LookupResult } from "../../catalog/api";
import { applyLookup, type Draft } from "./draft";
import type { LabLookup } from "./useLabLookup";

export function useApplied(lk: LabLookup, setDraft: Dispatch<SetStateAction<Draft>>) {
  const [applied, setApplied] = useState(false);
  const last = useRef<LookupResult | null>(null);

  const use = useCallback(() => {
    if (!lk.result) return;
    last.current = lk.result;
    setDraft((d) => applyLookup(d, lk.result!));
    setApplied(true);
  }, [lk.result, setDraft]);

  /** Row 327: apply a specific match (one of the "Find
   *  more matches" results the user picked) rather than
   *  whichever result the lookup currently holds. */
  const useResult = useCallback(
    (r: LookupResult) => {
      last.current = r;
      setDraft((d) => applyLookup(d, r));
      setApplied(true);
    },
    [setDraft],
  );

  useEffect(() => {
    if (!applied || !lk.result || lk.result === last.current) return;
    last.current = lk.result;
    setDraft((d) => applyLookup(d, lk.result!));
  }, [applied, lk.result, setDraft]);

  const reset = useCallback(() => {
    setApplied(false);
    last.current = null;
  }, []);

  return { applied, use, useResult, reset };
}
