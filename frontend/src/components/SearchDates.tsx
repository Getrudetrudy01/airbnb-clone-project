import { useEffect, useId, useRef, useState } from "react";

import { formatShortDate } from "../lib/format";
import { RangeCalendar, type Range } from "./RangeCalendar";

interface SearchDatesProps {
  checkIn: string;
  checkOut: string;
  onChange: (dates: { check_in: string; check_out: string }) => void;
}

/**
 * The search bar's check-in and check-out fields. Both open the same range calendar as the
 * stay page, so choosing dates looks and works the same everywhere. Renders two grid cells
 * of the search bar (the wrapper uses `display: contents`) plus the pop-up calendar.
 */
export function SearchDates({ checkIn, checkOut, onChange }: SearchDatesProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const popoverId = useId();

  const close = (returnFocus: boolean) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    // Move focus into the calendar so the next Tab lands on its days.
    popoverRef.current?.focus();
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const toggle = (button: HTMLButtonElement) => {
    triggerRef.current = button;
    setOpen((current) => !current);
  };

  const choose = (range: Range) => {
    onChange({ check_in: range.start ?? "", check_out: range.end ?? "" });
    if (range.start && range.end) close(true);
  };

  const field = (id: string, label: string, value: string) => (
    <div className="search-field">
      <label htmlFor={id}>{label}</label>
      <button
        id={id}
        type="button"
        className={`search-date${value ? "" : " is-empty"}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={popoverId}
        onClick={(event) => toggle(event.currentTarget)}
      >
        {value ? formatShortDate(value) : "Add date"}
      </button>
    </div>
  );

  return (
    <div className="search-dates" ref={rootRef}>
      {field("search-in", "Check-in", checkIn)}
      {field("search-out", "Check-out", checkOut)}
      {open && (
        <div
          id={popoverId}
          ref={popoverRef}
          className="search-popover"
          role="dialog"
          aria-label="Choose your dates"
          tabIndex={-1}
        >
          <RangeCalendar value={{ start: checkIn || undefined, end: checkOut || undefined }} onChange={choose} booked={[]} />
          <div className="search-popover-actions">
            {(checkIn || checkOut) && (
              <button type="button" className="btn btn--ghost btn--sm" onClick={() => choose({})}>
                Clear dates
              </button>
            )}
            <button type="button" className="btn btn--primary btn--sm" onClick={() => close(true)}>
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
