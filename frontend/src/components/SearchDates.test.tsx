import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatLongDate } from "../lib/format";
import { SearchDates } from "./SearchDates";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 2, 10, 12));
});
afterEach(() => {
  vi.useRealTimers();
});

const day = (iso: string) => screen.getByRole("button", { name: formatLongDate(iso) });

/** The search bar keeps the dates in its own state; this does the same. */
function renderSearchDates(initial = { check_in: "", check_out: "" }) {
  const onChange = vi.fn<(dates: { check_in: string; check_out: string }) => void>();
  function Harness() {
    const [dates, setDates] = useState(initial);
    return (
      <>
        <SearchDates
          checkIn={dates.check_in}
          checkOut={dates.check_out}
          onChange={(next) => {
            onChange(next);
            setDates(next);
          }}
        />
        <button type="button">Somewhere else</button>
      </>
    );
  }
  render(<Harness />);
  return { onChange, user: userEvent.setup() };
}

const checkIn = () => screen.getByRole("button", { name: "Check-in" });
const checkOut = () => screen.getByRole("button", { name: "Check-out" });
const dialog = () => screen.queryByRole("dialog", { name: "Choose your dates" });

describe("SearchDates", () => {
  it("shows empty fields and opens the calendar with focus inside it", async () => {
    const { user } = renderSearchDates();
    expect(checkIn()).toHaveTextContent("Add date");
    expect(checkIn()).toHaveAttribute("aria-expanded", "false");

    await user.click(checkIn());

    expect(dialog()).toBeInTheDocument();
    expect(dialog()).toHaveFocus();
    expect(checkIn()).toHaveAttribute("aria-expanded", "true");
    expect(checkOut()).toHaveAttribute("aria-expanded", "true");
  });

  it("fills both fields, then closes and returns focus to the field that opened it", async () => {
    const { onChange, user } = renderSearchDates();

    await user.click(checkOut());
    await user.click(day("2026-03-16"));
    expect(dialog()).toBeInTheDocument(); // still waiting for check-out
    await user.click(day("2026-03-19"));

    expect(onChange.mock.calls).toEqual([
      [{ check_in: "2026-03-16", check_out: "" }],
      [{ check_in: "2026-03-16", check_out: "2026-03-19" }],
    ]);
    expect(dialog()).not.toBeInTheDocument();
    expect(checkOut()).toHaveFocus();
    expect(checkIn()).not.toHaveTextContent("Add date");
    expect(checkOut()).not.toHaveTextContent("Add date");
  });

  it("closes on Escape and returns focus", async () => {
    const { user } = renderSearchDates();
    await user.click(checkIn());

    await user.keyboard("{Escape}");

    expect(dialog()).not.toBeInTheDocument();
    expect(checkIn()).toHaveFocus();
  });

  it("closes when clicking elsewhere on the page", async () => {
    const { user } = renderSearchDates();
    await user.click(checkIn());

    await user.click(screen.getByRole("button", { name: "Somewhere else" }));

    expect(dialog()).not.toBeInTheDocument();
  });

  it("clears both dates", async () => {
    const { onChange, user } = renderSearchDates({ check_in: "2026-03-16", check_out: "2026-03-19" });
    await user.click(checkIn());

    await user.click(screen.getByRole("button", { name: "Clear dates" }));

    expect(onChange).toHaveBeenLastCalledWith({ check_in: "", check_out: "" });
    expect(checkIn()).toHaveTextContent("Add date");
    expect(screen.queryByRole("button", { name: "Clear dates" })).not.toBeInTheDocument();
  });

  it("offers no Clear button when there's nothing to clear", async () => {
    const { user } = renderSearchDates();
    await user.click(checkIn());

    expect(screen.queryByRole("button", { name: "Clear dates" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Done" }));
    expect(dialog()).not.toBeInTheDocument();
  });
});
