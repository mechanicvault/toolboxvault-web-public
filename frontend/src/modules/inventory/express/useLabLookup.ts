/**
 * Tool-input lab: the REAL lookup, wrapped once for all ten flows.
 *
 *  run()      quick lookup (seconds); if the server answers
 *             "working", the background job is polled and the
 *             result fills in when it lands.
 *  deep()     the full import: set pieces, all photos, specs,
 *             warranty (can take a while on big sets).
 *  identify() a photo of the tool or its label → AI read → the
 *             same grounded lookup.
 *  byName()   free text ("matco 3/8 ratchet") → AI identify →
 *             grounded lookup.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../../../lib/api";
import {
  fetchAiStatus,
  flagBadMatch as postBadMatch,
  identifyItem,
  identifyPhoto,
  IDENTIFY_PHOTO_MAX_BYTES,
  lookupJob,
  lookupMoreMatches,
  lookupProduct,
  type LookupExcludeEntry,
  type LookupResult,
} from "../../catalog/api";
import { lookupField, verdictOf, type LookupVerdict } from "./draft";

export interface LookupQuery {
  brand?: string;
  model?: string;
  upc?: string;
  link?: string;
}

export type LabPhase =
  | "idle"
  | "identifying"
  | "searching"
  | "working"
  | "deep"
  | "done"
  | "error";

export interface LabLookupState {
  phase: LabPhase;
  result: LookupResult | null;
  verdict: LookupVerdict | null;
  deepDone: boolean;
  /** Row 261: the full pass has answered and the progress
   *  bar is running its completion sweep to 100% (the bar
   *  stays up a minimum of 1 second even when the library
   *  answers in a split second); the result lands when the
   *  sweep finishes. */
  finishing: boolean;
  error: string;
  query: LookupQuery;
  /** The AI's stated confidence after a photo read. */
  confidence: string;
  aiConfigured: boolean | null;
  /** Row 327: further matches from "Find more matches" —
   *  the original match stays in `result`; these are the
   *  additional options the user can pick from. */
  more: LookupResult[];
  moreBusy: boolean;
  /** True once a "Find more matches" search came back with
   *  nothing new — the button gives way to the plain note. */
  moreExhausted: boolean;
}

const INITIAL: LabLookupState = {
  phase: "idle",
  result: null,
  verdict: null,
  deepDone: false,
  finishing: false,
  error: "",
  query: {},
  confidence: "",
  aiConfigured: null,
  more: [],
  moreBusy: false,
  moreExhausted: false,
};

/** Row 327: a shown match's identity — what the server
 *  excludes on the next "Find more matches" pass, and the
 *  client-side key the same match is deduped by. */
function identityOf(r: LookupResult): LookupExcludeEntry {
  return {
    brand: lookupField(r, "brand"),
    model: lookupField(r, "model"),
    name: lookupField(r, "name"),
    source_url: r.source_url ?? null,
  };
}

function identityKey(r: LookupResult): string {
  const e = identityOf(r);
  return [e.brand ?? "", e.model ?? "", e.name ?? "", e.source_url ?? ""]
    .join("|")
    .toLowerCase();
}

function hasFields(r: LookupResult | null | undefined): boolean {
  return Boolean(r && r.fields && Object.keys(r.fields).length > 0);
}

function errText(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  return "The lookup didn't answer. Try again, or skip it and type the details.";
}

export function useLabLookup() {
  const [state, setState] = useState<LabLookupState>(INITIAL);
  const gen = useRef(0);
  /** Row 261: a full-pass result waiting for the progress
   *  bar's completion sweep before it may land. */
  const pendingDeep = useRef<{ my: number; result: LookupResult } | null>(null);

  useEffect(() => {
    let live = true;
    fetchAiStatus()
      .then((s) => live && setState((p) => ({ ...p, aiConfigured: s.configured })))
      .catch(() => live && setState((p) => ({ ...p, aiConfigured: false })));
    return () => {
      live = false;
      gen.current += 1;
    };
  }, []);

  const land = useCallback((my: number, result: LookupResult, deepDone: boolean) => {
    if (my !== gen.current) return;
    setState((p) => ({
      ...p,
      phase: "done",
      result,
      verdict: verdictOf(result),
      deepDone,
      finishing: false,
      error: "",
    }));
  }, []);

  /** Row 261: the progress bar's sweep reached 100% — land
   *  the full-pass result it was holding. */
  const finishDeep = useCallback(() => {
    const pending = pendingDeep.current;
    if (!pending) return;
    pendingDeep.current = null;
    land(pending.my, pending.result, true);
  }, [land]);

  const poll = useCallback(
    (my: number, jobId: string, base: LookupResult, deep = false) => {
      let n = 0;
      const tick = async () => {
        if (my !== gen.current) return;
        n += 1;
        try {
          const job = await lookupJob(jobId);
          if (my !== gen.current) return;
          if (job.status === "done" && job.result) {
            land(my, job.result, deep);
            return;
          }
          if (job.status === "failed") {
            land(my, base, deep);
            return;
          }
        } catch {
          /* keep polling a little longer */
        }
        if (n < 40) window.setTimeout(() => void tick(), 3000);
        else land(my, base, deep);
      };
      window.setTimeout(() => void tick(), 3000);
    },
    [land],
  );

  const run = useCallback(
    async (q: LookupQuery) => {
      const my = ++gen.current;
      pendingDeep.current = null;
      setState((p) => ({ ...p, phase: "searching", result: null, verdict: null, deepDone: false, finishing: false, error: "", query: q, confidence: "", more: [], moreBusy: false, moreExhausted: false }));
      try {
        const r = await lookupProduct({ ...q, depth: "quick" });
        if (my !== gen.current) return null;
        if (r.status === "working" && r.job_id) {
          setState((p) => ({ ...p, phase: "working", result: r, verdict: verdictOf(r) }));
          poll(my, r.job_id, r);
          return r;
        }
        land(my, r, false);
        return r;
      } catch (err) {
        if (my === gen.current) setState((p) => ({ ...p, phase: "error", error: errText(err) }));
        return null;
      }
    },
    [land, poll],
  );

  const deep = useCallback(async () => {
    const q = state.query;
    const my = ++gen.current;
    pendingDeep.current = null;
    setState((p) => ({ ...p, phase: "deep", finishing: false, error: "" }));
    try {
      const r = await lookupProduct({ ...q, depth: "full" });
      if (my !== gen.current) return null;
      // Row 334: a full pass that hands the hunt to a
      // background job (the miss case — the chain keeps
      // digging server-side) is polled like a quick pass's
      // job, landed as a deep result when it finishes. The
      // bar keeps running in the deep phase meanwhile.
      if (r.status === "working" && r.job_id) {
        poll(my, r.job_id, r, true);
        return r;
      }
      // Row 261: the answer waits in the wings while the
      // progress bar sweeps to 100% — a library answer that
      // lands in a split second still gets its full bar.
      pendingDeep.current = { my, result: r };
      setState((p) => ({ ...p, finishing: true }));
      return r;
    } catch (err) {
      if (my === gen.current) setState((p) => ({ ...p, phase: "done", finishing: false, error: errText(err) }));
      return null;
    }
  }, [state.query, poll]);

  const identify = useCallback(
    async (file: File) => {
      if (file.size > IDENTIFY_PHOTO_MAX_BYTES) {
        setState((p) => ({ ...p, phase: "error", error: "That photo is over 8 MB. Try a smaller one." }));
        return null;
      }
      const my = ++gen.current;
      setState((p) => ({ ...p, phase: "identifying", result: null, verdict: null, error: "", confidence: "" }));
      try {
        const id = await identifyPhoto(file);
        if (my !== gen.current) return null;
        const brand = lookupField(id, "brand");
        const model = lookupField(id, "model");
        setState((p) => ({ ...p, confidence: id.confidence ?? "" }));
        if (!model && !brand) {
          land(my, id, false);
          return id;
        }
        gen.current = my - 1; // let run() take the next generation
        return await run({ brand, model });
      } catch (err) {
        if (my === gen.current) setState((p) => ({ ...p, phase: "error", error: errText(err) }));
        return null;
      }
    },
    [land, run],
  );

  const byName = useCallback(
    async (text: string) => {
      const my = ++gen.current;
      setState((p) => ({ ...p, phase: "identifying", result: null, verdict: null, error: "" }));
      try {
        const id = await identifyItem(text);
        if (my !== gen.current) return null;
        const brand = lookupField(id, "brand");
        const model = lookupField(id, "model");
        if (!model) {
          land(my, id, false);
          return id;
        }
        gen.current = my - 1;
        return await run({ brand, model });
      } catch (err) {
        if (my === gen.current) setState((p) => ({ ...p, phase: "error", error: errText(err) }));
        return null;
      }
    },
    [land, run],
  );

  const reset = useCallback(() => {
    gen.current += 1;
    pendingDeep.current = null;
    setState((p) => ({ ...INITIAL, aiConfigured: p.aiConfigured }));
  }, []);

  /** Rows 303 + 304 (owner, 2026-11-23): "Not a good match" —
   *  the click is logged against the searched model number
   *  and the result on screen (five distinct users flagging
   *  the same pair retires that result for that search), then
   *  the form resets so the user can start over. The flag is
   *  fire-and-forget: a failed post never traps the user on a
   *  result they just rejected. */
  const flagBadMatch = useCallback(() => {
    const r = state.result;
    if (r) {
      void postBadMatch({
        query_model: state.query.model ?? "",
        result_brand: lookupField(r, "brand"),
        result_model: lookupField(r, "model"),
        result_name: lookupField(r, "name"),
      }).catch(() => undefined);
    }
    reset();
  }, [state.result, state.query, reset]);

  /** Row 327 (owner, 2026-11-23): "Find more matches" —
   *  the current match stays on screen; the quick pass runs
   *  again with every match shown so far excluded (the
   *  server walks library → manufacturer's site → other
   *  sources and never repeats a shown match), and the new
   *  match is appended for the user to pick from. A search
   *  that finds nothing new marks the well dry. A quick
   *  answer of "working" polls its background job; the
   *  job's result counts only when it is a match that is
   *  not already on screen. */
  const findMore = useCallback(async () => {
    const primary = state.result;
    if (!primary || state.moreBusy) return null;
    const my = gen.current;
    const shown = [primary, ...state.more];
    const shownKeys = new Set(shown.map(identityKey));
    setState((p) => ({ ...p, moreBusy: true }));
    const landMore = (r: LookupResult | null) => {
      if (my !== gen.current) return;
      if (hasFields(r) && !shownKeys.has(identityKey(r!))) {
        setState((p) => ({ ...p, more: [...p.more, r!], moreBusy: false }));
      } else {
        setState((p) => ({ ...p, moreBusy: false, moreExhausted: true }));
      }
    };
    try {
      const r = await lookupMoreMatches({
        brand: state.query.brand,
        model: state.query.model,
        upc: state.query.upc,
        exclude: shown.map(identityOf),
      });
      if (my !== gen.current) return null;
      if (r.status === "working" && r.job_id) {
        const jobId = r.job_id;
        let n = 0;
        const tick = async () => {
          if (my !== gen.current) return;
          n += 1;
          try {
            const job = await lookupJob(jobId);
            if (my !== gen.current) return;
            if (job.status === "done") {
              landMore(job.result ?? null);
              return;
            }
            if (job.status === "failed") {
              landMore(null);
              return;
            }
          } catch {
            /* keep polling a little longer */
          }
          if (n < 40) window.setTimeout(() => void tick(), 3000);
          else landMore(null);
        };
        window.setTimeout(() => void tick(), 3000);
        return r;
      }
      landMore(r);
      return r;
    } catch {
      if (my === gen.current) {
        setState((p) => ({ ...p, moreBusy: false, moreExhausted: true }));
      }
      return null;
    }
  }, [state.result, state.more, state.moreBusy, state.query]);

  /** Row 328 (owner, 2026-11-23): a list row's Report —
   *  the not-a-match report against THAT match (the same
   *  rows 303/304 machinery: five distinct users reporting
   *  the same match for the same search retires it for
   *  everyone), then the match leaves the list. Reporting
   *  the primary promotes the next match into its seat;
   *  reporting the last one empties the list. */
  const reportMatch = useCallback(
    (m: LookupResult) => {
      void postBadMatch({
        query_model: state.query.model ?? "",
        result_brand: lookupField(m, "brand"),
        result_model: lookupField(m, "model"),
        result_name: lookupField(m, "name"),
      }).catch(() => undefined);
      if (m === state.result) {
        // A background job or deep pass for the reported
        // match must not land it back on screen.
        gen.current += 1;
        pendingDeep.current = null;
      }
      setState((p) => {
        if (p.result === m) {
          const [next, ...rest] = p.more;
          return {
            ...p,
            phase: "done",
            result: next ?? null,
            verdict: next ? verdictOf(next) : null,
            deepDone: false,
            finishing: false,
            more: rest,
          };
        }
        return { ...p, more: p.more.filter((x) => x !== m) };
      });
    },
    [state.query.model, state.result],
  );

  /** Row 327: picking one of the further matches makes it
   *  the working result — everything downstream (the form
   *  fill, the save's lookup job) reads the primary result,
   *  so the picked match takes that seat and the previous
   *  match joins the list it came from. */
  const promote = useCallback((m: LookupResult) => {
    setState((p) => {
      if (!p.result) return p;
      const rest = p.more.filter((x) => x !== m);
      return {
        ...p,
        result: m,
        verdict: verdictOf(m),
        deepDone: false,
        more: [p.result, ...rest],
        moreExhausted: false,
      };
    });
  }, []);

  const busy =
    state.phase === "searching" ||
    state.phase === "identifying" ||
    state.phase === "deep";

  return { ...state, busy, run, deep, finishDeep, identify, byName, reset, flagBadMatch, findMore, promote, reportMatch };
}

export type LabLookup = ReturnType<typeof useLabLookup>;
