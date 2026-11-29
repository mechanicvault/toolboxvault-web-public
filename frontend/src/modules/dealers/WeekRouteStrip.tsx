import { useEffect, useMemo, useState } from "react";
import { useT } from "../../i18n/LocaleContext";
import { formatMoney } from "../../lib/money";
import { useMyModules } from "../core/MyModules";
import { listAccounts } from "../truck-accounts/api";
import type { TruckAccount } from "../truck-accounts/types";
import { dayLabel } from "./rosterFormat";
import type { PreferredAgent } from "./types";

/**
 * The week strip (row 288, owner 2026-11-22): a box directly
 * under the Dealers page header — seven even day boxes,
 * Monday through Sunday. Each box is headed with the day
 * name and that day's date (MM/DD), a divider under the
 * header, then the agent(s) scheduled to stop that day on
 * their route, with the payment amount due that week under
 * the agent's name when the viewer owes one.
 *
 * Placement is by route day: an agent's next visit's weekday
 * IS his route day (the roster's standing computation, the
 * same one the Home widget's Visiting tab reads), so he
 * stands under that weekday of THIS week's strip. The due
 * amount is the weekly payment on the viewer's own open
 * truck account(s) with that agent, summed when he runs
 * more than one — shown only while a balance stands.
 *
 * The strip renders only when at least one connected agent
 * has a route day to show; a page with no routed agents
 * carries no empty week of boxes.
 */
export function WeekRouteStrip({
  preferred,
}: {
  preferred: PreferredAgent[];
}) {
  const t = useT();
  const { modules: myModules } = useMyModules();
  // The due amounts ride the truck module; the strip itself
  // (agents by route day) is dealers data. When the truck
  // module is out of reach the accounts read is never fired
  // (audit #2, 2026-11-29) and the amounts simply never show.
  const truckInReach = !!myModules?.some(
    (m) => m.id === "truck_accounts",
  );
  const [accounts, setAccounts] = useState<TruckAccount[]>([]);

  useEffect(() => {
    if (!truckInReach) return;
    let cancelled = false;
    listAccounts()
      .then((rows) => {
        if (!cancelled) setAccounts(rows);
      })
      .catch(() => {
        if (!cancelled) setAccounts([]);
      });
    return () => {
      cancelled = true;
    };
  }, [truckInReach]);

  const days = useMemo(() => {
    const today = new Date();
    const startOfDay = (d: Date) =>
      new Date(d.getFullYear(), d.getMonth(), d.getDate());
    const monday = startOfDay(today);
    monday.setDate(monday.getDate() - ((today.getDay() + 6) % 7));
    const myAccounts = accounts.filter(
      (a) => a.my_role === "customer" && a.status !== "closed",
    );
    const dueFor = (entry: PreferredAgent) => {
      const mine = myAccounts.filter(
        (a) =>
          a.dealer_company_id === entry.company_id &&
          (entry.private_agent_id
            ? a.private_agent_id === entry.private_agent_id
            : a.agent_name === entry.name),
      );
      let total = 0;
      let currency = "USD";
      for (const a of mine) {
        if (Number(a.balance || 0) > 0 && a.payment_amount) {
          total += Number(a.payment_amount || 0);
          currency = a.currency ?? "USD";
        }
      }
      return total > 0 ? { total, currency } : null;
    };
    return Array.from({ length: 7 }, (_, i) => {
      const date = new Date(monday);
      date.setDate(monday.getDate() + i);
      const stops = preferred
        .filter((entry) => {
          if (entry.tenure_ended_at || !entry.next_visit) return false;
          const visit = new Date(
            `${entry.next_visit.slice(0, 10)}T12:00:00`,
          );
          return visit.getDay() === date.getDay();
        })
        .map((entry) => ({ entry, due: dueFor(entry) }));
      return { date, stops };
    });
  }, [preferred, accounts]);

  if (!days.some((d) => d.stops.length > 0)) return null;

  const today = new Date();
  const sameDay = (a: Date, b: Date) =>
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate();
  const mmdd = (d: Date) =>
    `${String(d.getMonth() + 1).padStart(2, "0")}/${String(d.getDate()).padStart(2, "0")}`;

  return (
    <section className="tv-week-strip" aria-label={t("dealers.week.title")}>
      {days.map(({ date, stops }) => (
        <div
          key={date.toISOString()}
          className={
            sameDay(date, today)
              ? "tv-week-day tv-week-day--today"
              : "tv-week-day"
          }
        >
          <p className="tv-week-day-head">
            <span className="tv-week-day-name">
              {/* The roster day keys run Monday=0..Sunday=6
                  (the route-day convention), not JS getDay. */}
              {dayLabel(t as never, (date.getDay() + 6) % 7)}
            </span>
            <span className="tv-week-day-date">{mmdd(date)}</span>
          </p>
          <div className="tv-week-day-body">
            {stops.length === 0 ? (
              <p className="tv-week-empty">{t("dealers.week.noStops")}</p>
            ) : (
              stops.map(({ entry, due }) => (
                <div key={entry.id} className="tv-week-stop">
                  <p className="tv-week-agent">{entry.name}</p>
                  {entry.company_name && (
                    <p className="tv-week-company">{entry.company_name}</p>
                  )}
                  {due && (
                    <p className="tv-week-due">
                      {t("dealers.week.dueThisWeek").replace(
                        "{amount}",
                        formatMoney(due.total, due.currency, true),
                      )}
                    </p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      ))}
    </section>
  );
}
