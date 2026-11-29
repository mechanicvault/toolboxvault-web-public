import { useEffect, useState } from "react";
import { Select, TextInput } from "../../../components";
import { getPickList } from "../../dealers/api";
import { FieldSuggest } from "./FieldSuggest";

const OTHER = "__other_brand__";

const otherInputStyle = { marginTop: "0.4rem" } as const;

/**
 * Row 236: the brand is PICKED from the known manufacturer
 * list — the dealer directory's manufacturers, under the
 * same canonical names the dealer pick pre-fills the brand
 * from (row 194) — instead of being typed freehand, so the
 * entry always lands on a known brand and the per-brand
 * lookup recipes and feeds key off it reliably.
 *
 * A brand the list doesn't know stays enterable: the
 * "Other brand" choice opens the plain text field under
 * the picker. While the list is loading — or when the
 * dealers module is off and the list can't load at all —
 * the field is the plain suggestion input, never a
 * blocked form.
 */
export function BrandPicker({
  value,
  onChange,
  id,
}: {
  value: string;
  onChange: (value: string) => void;
  id?: string;
}) {
  const [brands, setBrands] = useState<string[] | null>(null);
  const [otherOpen, setOtherOpen] = useState(false);

  useEffect(() => {
    let live = true;
    getPickList()
      .then((result) => {
        if (!live) return;
        const names = [
          ...new Set(
            result.companies
              // Row 270: the pick list now includes the user's
              // hidden directory dealers (for the dealer
              // picker's Other dealers group); the brand list
              // keeps its old behavior and skips them.
              .filter((company) => company.kind === "manufacturer" && !company.hidden)
              .map((company) => company.name),
          ),
        ].sort((a, b) => a.localeCompare(b));
        setBrands(names);
      })
      .catch(() => {
        if (live) setBrands([]);
      });
    return () => {
      live = false;
    };
  }, []);

  if (brands === null || brands.length === 0) {
    return <FieldSuggest field="brand" id={id} value={value} onChange={onChange} />;
  }

  const known = brands.includes(value);
  const showText = otherOpen || (value !== "" && !known);
  const selectValue = known ? value : showText ? OTHER : "";

  return (
    <>
      <Select
        id={id}
        value={selectValue}
        onChange={(e) => {
          const next = e.target.value;
          if (next === OTHER) {
            setOtherOpen(true);
          } else {
            setOtherOpen(false);
            onChange(next);
          }
        }}
      >
        <option value="">Select a brand</option>
        {brands.map((name) => (
          <option key={name} value={name}>
            {name}
          </option>
        ))}
        <option value={OTHER}>Other brand — type it below</option>
      </Select>
      {showText && (
        <div style={otherInputStyle}>
          <TextInput
            id={id ? `${id}-other` : undefined}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            placeholder="Brand name"
          />
        </div>
      )}
    </>
  );
}
