/** Row 242 (owner-directed 2026-11-21): the Find it screen's
 *  brand box is a dropdown of the user's DEALER COMPANIES — the
 *  tool dealers listed on their account (the pick list: directory
 *  companies on their list, their private companies, their own
 *  list entries) — never dealer agents. The first item in
 *  everyone's dropdown is "Add dealer", carrying a slight
 *  theme-color glow (a soft highlight, not a full one); it takes
 *  the user to the add-a-dealer page (/dealers/new), because a
 *  tool bought from a dealer who isn't listed yet means that
 *  dealer should be added. Picking a dealer tells the lookup
 *  where to start: a manufacturer's name becomes the lookup
 *  brand (the row 194 rule — dealer first, brand follows), and
 *  the pick rides the draft so the saved tool carries the
 *  dealer tag and the Confirm screen shows the same pick.
 *  A failed pick-list load (dealers module off) reports
 *  onUnavailable so the strip can fall back to the plain brand
 *  box — the lookup never depends on the dealers module. */
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useT } from "../../../i18n/LocaleContext";
import { getPickList, useListEntry } from "../../dealers/api";
import type { DealerCompany, DealerListEntry } from "../../dealers/types";

export function DealerLookupDropdown({
  value,
  onPick,
  onResolved,
  onUnavailable,
}: {
  /** The draft's dealer_company_id ("" = no dealer picked). */
  value: string;
  /** A dealer was picked. (Null only from the standing-value
   *  resolution when the value matches no company — the panel
   *  itself no longer offers an unpick, row 244.) */
  onPick: (company: DealerCompany | null) => void;
  /** The company behind `value` once the list has loaded —
   *  lets the strip seed the lookup brand from the standing
   *  pick (e.g. the wizard-default dealer) exactly once. */
  onResolved: (company: DealerCompany | null) => void;
  /** The pick list could not be loaded (module off / error). */
  onUnavailable: () => void;
}) {
  const t = useT();
  const navigate = useNavigate();
  const [companies, setCompanies] = useState<DealerCompany[] | null>(null);
  const [entries, setEntries] = useState<DealerListEntry[]>([]);
  const [open, setOpen] = useState(false);
  const [busyEntry, setBusyEntry] = useState(false);
  const [error, setError] = useState("");
  const rootRef = useRef<HTMLDivElement | null>(null);
  const resolvedRef = useRef(false);
  const unavailableRef = useRef(false);

  useEffect(() => {
    let live = true;
    const timeout = new Promise<never>((_, reject) =>
      setTimeout(() => reject(new Error("pick list timed out")), 10000),
    );
    Promise.race([getPickList(), timeout])
      .then((result) => {
        if (!live) return;
        setCompanies(result.companies);
        setEntries(result.entries);
      })
      .catch(() => {
        if (!live || unavailableRef.current) return;
        unavailableRef.current = true;
        onUnavailable();
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Resolve the standing value once the list lands.
  useEffect(() => {
    if (companies === null || resolvedRef.current) return;
    resolvedRef.current = true;
    onResolved(companies.find((c) => c.id === value) ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companies]);

  // Close on outside click / Escape.
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open ]);

  const picked = companies?.find((c) => c.id === value) ?? null;
  /* Row 310 (owner, 2026-11-23): the list groups the user's
   * PREFERRED dealers at the top, with ALL DEALERS below —
   * the same two groups the Confirm step's dealer picker
   * shows. (Row 270's My/Other split is superseded here;
   * dealers the user turned off stay listed, inside All
   * Dealers, as row 270 required.) */
  const preferred = (companies ?? []).filter((c) => c.is_preferred);
  const allDealers = (companies ?? []).filter((c) => !c.is_preferred);

  const choose = (company: DealerCompany | null) => {
    setError("");
    setOpen(false);
    onPick(company);
  };

  const chooseEntry = (entry: DealerListEntry) => {
    if (busyEntry) return;
    setBusyEntry(true);
    setError("");
    useListEntry(entry.id)
      .then((company) => {
        setEntries((rows) => rows.filter((e) => e.id !== entry.id));
        setCompanies((rows) => [...(rows ?? []), company]);
        setBusyEntry(false);
        choose(company);
      })
      .catch(() => {
        setBusyEntry(false);
        setError(t("wizard.dealer.useFailed"));
      });
  };

  return (
    <div className="lab-dealer-dd" ref={rootRef}>
      <button
        type="button"
        className="lab-dealer-btn"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={t("wizard.dealer.select")}
        disabled={companies === null}
        onClick={() => setOpen((o) => !o)}
      >
        <span className={picked ? undefined : "lab-dealer-btn--placeholder"}>
          {picked ? picked.name : t("wizard.dealer.select")}
        </span>
        <span className="lab-dealer-chevron" aria-hidden="true">
          ▾
        </span>
      </button>
      {open && companies !== null && (
        <div className="lab-dealer-panel" role="listbox">
          <button
            type="button"
            className="lab-dealer-row lab-dealer-row--add"
            onClick={() => {
              setOpen(false);
              navigate("/dealers/new");
            }}
          >
            ＋ {t("wizard.dealer.addNew")}
          </button>
          {/* Row 244: no "No dealer tagged" escape row — the
              dealer pick is required to enter a tool, so the
              dropdown offers dealers and Add dealer only.
              Row 310: PREFERRED DEALERS first, then ALL
              DEALERS (every other company, plus the user's
              list entries). */}
          {preferred.length > 0 && (
            <>
              <div className="lab-dealer-group">
                {t("wizard.dealer.groupPreferred")}
              </div>
              {preferred.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`lab-dealer-row${c.id === value ? " is-on" : ""}`}
                  onClick={() => choose(c)}
                >
                  {c.name}
                </button>
              ))}
            </>
          )}
          {(allDealers.length > 0 || entries.length > 0) && (
            <>
              <div className="lab-dealer-group">
                {t("wizard.dealer.groupAll")}
              </div>
              {allDealers.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`lab-dealer-row${c.id === value ? " is-on" : ""}`}
                  onClick={() => choose(c)}
                >
                  {c.name}
                </button>
              ))}
              {entries.map((e) => (
                <button
                  key={e.id}
                  type="button"
                  className="lab-dealer-row"
                  disabled={busyEntry}
                  onClick={() => chooseEntry(e)}
                >
                  {e.name}
                </button>
              ))}
            </>
          )}
          {error && <p className="lab-error lab-dealer-error">{error}</p>}
        </div>
      )}
    </div>
  );
}
