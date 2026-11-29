import { forwardRef, type InputHTMLAttributes, type ReactNode } from "react";

import medallionOff from "../assets/medallion-off.png";
import medallionOn from "../assets/medallion-on.png";

export interface CheckboxProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "type"> {
  label?: ReactNode;
  /** Box-only rendering: no visible label text. The input still
   * needs an accessible name — pass `aria-label`. */
  bare?: boolean;
  /** The checkbox face. "box" is the classic accent box.
   * "medallion" is Ryan's picked on/off pair (sheet row 387,
   * 2026-11-25; art replaced sheet row 404, 2026-11-26 with
   * Ryan's square-frame picks): the green-check box when
   * checked, the red-X box when not — one matched pair. */
  face?: "box" | "medallion";
}

/** Labeled checkbox. Accent-tinted check via tokens. */
export const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>(function Checkbox(
  { label, bare = false, face = "box", id, ...rest },
  ref,
) {
  const inputId = id ?? `cb-${rest.name ?? Math.random().toString(36).slice(2, 8)}`;
  if (face === "medallion") {
    return (
      <label className="tv-check tv-check--medallion" htmlFor={inputId}>
        <input ref={ref} id={inputId} type="checkbox" {...rest} />
        <span className="tv-check-face" aria-hidden="true">
          <img
            className="tv-check-face-off"
            src={medallionOff}
            alt=""
            draggable={false}
          />
          <img
            className="tv-check-face-on"
            src={medallionOn}
            alt=""
            draggable={false}
          />
        </span>
        {!bare && label ? <span>{label}</span> : null}
      </label>
    );
  }
  return (
    <label className="tv-check" htmlFor={inputId}>
      <input ref={ref} id={inputId} type="checkbox" {...rest} />
      {!bare && label ? <span>{label}</span> : null}
    </label>
  );
});
