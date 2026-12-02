import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { browser } from "../lib/payments";
import { booking, jkia, listing } from "../test/fixtures";
import { fakeApi, json, renderWithClient } from "../test/utils";
import { RideForm } from "./RideForm";

const station = { label: "Nairobi Central Railway Station", latitude: "-1.290600", longitude: "36.828100" };
const quote = { distance_km: "21.2", duration_minutes: 47, fare: "27.32", currency: "usd" };

let goTo: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  goTo = vi.spyOn(browser, "goTo").mockImplementation(() => {});
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function setup(routes = {}) {
  const api = fakeApi({
    "GET /api/places/": () => [jkia, station],
    "POST /api/rides/quote/": () => quote,
    "POST /api/rides/": () => json(201, { id: 9 }),
    "POST /api/payments/checkout/": () => json(201, { checkout_url: "https://checkout.stripe.test/cs_1" }),
    ...routes,
  });
  const onCancel = vi.fn<() => void>();
  renderWithClient(<RideForm booking={booking} listing={listing} onCancel={onCancel} />);
  return { ...api, onCancel, user: userEvent.setup() };
}

const searchBox = () => screen.getByRole("searchbox", { name: "Where should we pick you up?" });

describe("RideForm", () => {
  it("searches only when asked, near the stay", async () => {
    const { calls, user } = setup();

    await user.type(searchBox(), "airport");
    expect(calls).toHaveLength(0); // no search-as-you-type

    await user.keyboard("{Enter}");

    expect(await screen.findByRole("radio", { name: jkia.label })).toBeInTheDocument();
    const search = calls.find((c) => c.path === "/api/places/")!;
    expect(search.params.get("q")).toBe("airport");
    expect(search.params.get("near_latitude")).toBe("-1.294500");
    expect(search.params.get("near_longitude")).toBe("36.784000");
  });

  it("asks for a longer search and for the missing details", async () => {
    const { calls, user } = setup();

    await user.type(searchBox(), "ai");
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByText(/at least 3 characters/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Book and pay" }));

    expect(screen.getByText("Search for the place and choose it from the results.")).toBeInTheDocument();
    expect(screen.getByText("Choose a pickup time.")).toBeInTheDocument();
    expect(calls).toHaveLength(0);
  });

  it("quotes, books in the stay's local time, then opens checkout", async () => {
    const { calls, user } = setup();

    await user.type(searchBox(), "JKIA{Enter}");
    await user.click(await screen.findByRole("radio", { name: jkia.label }));
    expect(await screen.findByText("$27.32")).toBeInTheDocument();
    expect(screen.getByText(/About 21.2 km · 47 min/)).toBeInTheDocument();
    expect(screen.getByText("Nairobi time, where the stay is.")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Day"), "2026-12-08");
    await user.type(screen.getByLabelText("Pickup time"), "14:30");
    await user.selectOptions(screen.getByLabelText("Passengers"), "2");
    await user.type(screen.getByLabelText("Note for the driver"), " Flight KQ 101 ");
    await user.click(screen.getByRole("button", { name: "Book and pay $27.32" }));

    await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith("https://checkout.stripe.test/cs_1"));
    expect(calls.find((c) => c.method === "POST" && c.path === "/api/rides/")!.body).toEqual({
      booking: 37,
      direction: "to_stay",
      place: jkia,
      pickup_at: "2026-12-08T14:30", // no offset: the server reads it as Nairobi time
      passengers: 2,
      notes: "Flight KQ 101",
    });
    expect(calls.find((c) => c.path === "/api/payments/checkout/")!.body).toEqual({ ride: 9 });
  });

  it("defaults departures to check-out day and offers only the stay's days", async () => {
    const { user } = setup();
    const day = screen.getByLabelText<HTMLSelectElement>("Day");
    expect(day.value).toBe("2026-12-07");
    expect([...day.options].map((o) => o.value)).toEqual([
      "2026-12-07",
      "2026-12-08",
      "2026-12-09",
      "2026-12-10",
      "2026-12-11",
    ]);

    await user.click(screen.getByRole("radio", { name: "From the stay" }));

    expect(day.value).toBe("2026-12-11");
    expect(screen.getByRole("searchbox", { name: "Where are you going?" })).toBeInTheDocument();
  });

  it("offers at most the stay's guests as passengers", () => {
    setup();
    const options = [...screen.getByLabelText<HTMLSelectElement>("Passengers").options].map((o) => o.value);
    expect(options).toEqual(["1", "2", "3"]);
  });

  it("shows the server's reason next to the field", async () => {
    const { user } = setup({
      "POST /api/rides/": () => json(400, { pickup_at: "Book rides at least 3 hours ahead." }),
    });

    await user.type(searchBox(), "JKIA{Enter}");
    await user.click(await screen.findByRole("radio", { name: jkia.label }));
    await user.type(screen.getByLabelText("Pickup time"), "09:00");
    await user.click(await screen.findByRole("button", { name: "Book and pay $27.32" }));

    expect(await screen.findByText("Book rides at least 3 hours ahead.")).toBeInTheDocument();
    expect(goTo).not.toHaveBeenCalled();
  });

  it("says so when nothing matches, and when search is down", async () => {
    const { user } = setup({ "GET /api/places/": () => [] });
    await user.type(searchBox(), "Nowhere lane{Enter}");
    expect(await screen.findByText(/Nothing found for “Nowhere lane”/)).toBeInTheDocument();
  });

  it("reports address search being unavailable", async () => {
    const { user } = setup({
      "GET /api/places/": () => json(503, { detail: "Address search isn't responding. Try again in a moment." }),
    });
    await user.type(searchBox(), "JKIA{Enter}");
    expect(await screen.findByText("Address search isn't responding. Try again in a moment.")).toBeInTheDocument();
  });
});
