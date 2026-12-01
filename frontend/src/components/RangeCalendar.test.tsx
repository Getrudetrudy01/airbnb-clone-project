import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DateRange } from "../api/types";
import { formatLongDate } from "../lib/format";
import { RangeCalendar, type Range } from "./RangeCalendar";

// Today is Tuesday 10 March 2026. Only Date is faked, so user-event's own timers still run.
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 2, 10, 12));
});
afterEach(() => {
  vi.useRealTimers();
});

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** A day's button, found by the start of its accessible name ("Tue, 10 Mar 2026", maybe ", booked"). */
const day = (iso: string) => screen.getByRole("button", { name: new RegExp(`^${escape(formatLongDate(iso))}`) });

/** Renders the calendar with real state, like the stay page does, and records every change. */
function renderCalendar(booked: DateRange[] = [], initial: Range = {}) {
  const changes: Range[] = [];
  function Harness() {
    const [value, setValue] = useState<Range>(initial);
    return (
      <RangeCalendar
        value={value}
        booked={booked}
        onChange={(range) => {
          changes.push(range);
          setValue(range);
        }}
      />
    );
  }
  render(<Harness />);
  return { changes, user: userEvent.setup() };
}

describe("RangeCalendar", () => {
  it("opens on the current month and blocks past days", () => {
    renderCalendar();

    expect(screen.getByText("March 2026")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous month" })).toBeDisabled();
    expect(day("2026-03-09")).toBeDisabled();
    expect(day("2026-03-10")).toBeEnabled();
    expect(screen.getByText("Choose your check-in day.")).toBeInTheDocument();
  });

  it("selects a check-in day, then a check-out day", async () => {
    const { changes, user } = renderCalendar();

    await user.click(day("2026-03-16"));
    expect(screen.getByText("Now choose your check-out day.")).toBeInTheDocument();
    await user.click(day("2026-03-19"));

    expect(changes).toEqual([
      { start: "2026-03-16", end: undefined },
      { start: "2026-03-16", end: "2026-03-19" },
    ]);
    expect(day("2026-03-16")).toHaveAttribute("aria-pressed", "true");
    expect(day("2026-03-19")).toHaveAttribute("aria-pressed", "true");
    expect(day("2026-03-17")).toHaveClass("is-in-range");
  });

  it("marks booked nights but leaves the check-out day free for the next guest", () => {
    renderCalendar([{ check_in: "2026-03-12", check_out: "2026-03-15" }]);

    for (const night of ["2026-03-12", "2026-03-13", "2026-03-14"]) {
      expect(day(night)).toBeDisabled();
      expect(day(night)).toHaveAccessibleName(`${formatLongDate(night)}, booked`);
    }
    expect(day("2026-03-15")).toBeEnabled();
    expect(screen.getByText(/Struck-through days are booked/)).toBeInTheDocument();
  });

  it("lets a stay end on the day another guest arrives", async () => {
    const { changes, user } = renderCalendar([{ check_in: "2026-03-12", check_out: "2026-03-15" }]);

    await user.click(day("2026-03-10"));
    // The 12th is a booked night, but checking out that morning is fine.
    expect(day("2026-03-12")).toBeEnabled();
    await user.click(day("2026-03-12"));

    expect(changes.at(-1)).toEqual({ start: "2026-03-10", end: "2026-03-12" });
  });

  it("never selects a stay across a booked night", async () => {
    const { changes, user } = renderCalendar([{ check_in: "2026-03-12", check_out: "2026-03-15" }]);

    await user.click(day("2026-03-10"));
    // The 16th can't be a check-out (the 12th–14th are in the way), so it starts a new stay.
    await user.click(day("2026-03-16"));

    expect(changes.at(-1)).toEqual({ start: "2026-03-16", end: undefined });
  });

  it("starts again when a day is picked after both dates are set", async () => {
    const { changes, user } = renderCalendar([], { start: "2026-03-16", end: "2026-03-19" });
    expect(screen.getByText("Dates set. Pick a new day to start again.")).toBeInTheDocument();

    await user.click(day("2026-03-20"));

    expect(changes).toEqual([{ start: "2026-03-20", end: undefined }]);
  });

  it("moves between months", async () => {
    const { user } = renderCalendar();

    await user.click(screen.getByRole("button", { name: "Next month" }));

    expect(screen.getByText("April 2026")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "April 2026" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous month" })).toBeEnabled();
  });

  it("opens on the month of a chosen check-in", () => {
    renderCalendar([], { start: "2026-06-02" });

    expect(screen.getByText("June 2026")).toBeInTheDocument();
  });
});
