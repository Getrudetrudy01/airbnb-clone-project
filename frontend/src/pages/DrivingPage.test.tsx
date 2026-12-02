import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { User } from "../api/types";
import { makeRide } from "../test/fixtures";
import { fakeApi, json, page, renderWithClient } from "../test/utils";
import { DrivingPage } from "./DrivingPage";

const driver: User = {
  id: 12,
  email: "driver@example.com",
  first_name: "Joseph",
  last_name: "Kamau",
  role: "driver",
  is_demo: false,
  date_joined: "2026-01-01T00:00:00Z",
};
let currentUser: User = driver;

vi.mock("../auth/AuthContext", () => ({ useAuth: () => ({ user: currentUser, status: "signed-in" }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  currentUser = driver;
});

const vehicle = { make: "Toyota", model: "Noah", colour: "Silver", plate: "KDM 482Q", seats: 6 };

describe("DrivingPage", () => {
  it("lists waiting rides, and accepting one moves it to your rides", async () => {
    const waiting = makeRide();
    let mine: ReturnType<typeof makeRide>[] = [];
    const { calls } = fakeApi({
      "GET /api/rides/open/": () => page(mine.length ? [] : [waiting]),
      "GET /api/rides/": () => page(mine),
      "POST /api/rides/9/accept/": () => {
        mine = [makeRide({ status: "accepted", driver: { id: 12, name: "Joseph K.", vehicle } })];
        return mine[0];
      },
    });
    const user = userEvent.setup();
    renderWithClient(<DrivingPage />);

    expect(await screen.findByText("Garden cottage in Kilimani")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Waiting for a driver/ })).toHaveAttribute("aria-selected", "true");

    await user.click(screen.getByRole("button", { name: "Accept ride" }));

    expect(await screen.findByRole("link", { name: "Route in Google Maps" })).toHaveAttribute(
      "href",
      expect.stringContaining("origin=-1.316949,36.928857"),
    );
    expect(screen.getByRole("tab", { name: /Your rides/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText(/once pickup time has passed/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/rides/9/accept/")).toBe(true);
  });

  it("explains when another driver got there first", async () => {
    fakeApi({
      "GET /api/rides/open/": () => page([makeRide()]),
      "GET /api/rides/": () => page([]),
      "POST /api/rides/9/accept/": () =>
        json(400, { status: "This ride has already been taken, or it's too close to pickup." }),
    });
    const user = userEvent.setup();
    renderWithClient(<DrivingPage />);

    await user.click(await screen.findByRole("button", { name: "Accept ride" }));

    expect(await screen.findByText("This ride has already been taken, or it's too close to pickup.")).toBeInTheDocument();
  });

  it("lets drivers complete a ride once it has started", async () => {
    const started = makeRide({
      status: "accepted",
      pickup_at: new Date(Date.now() - 10 * 60_000).toISOString(),
      driver: { id: 12, name: "Joseph K.", vehicle },
    });
    const { calls } = fakeApi({
      "GET /api/rides/open/": () => page([]),
      "GET /api/rides/": () => page([started]),
      "POST /api/rides/9/complete/": () => ({ ...started, status: "completed" }),
    });
    const user = userEvent.setup();
    renderWithClient(<DrivingPage />);

    await user.click(screen.getByRole("tab", { name: /Your rides/ }));
    await user.click(await screen.findByRole("button", { name: "Mark as completed" }));

    await vi.waitFor(() => expect(calls.some((c) => c.path === "/api/rides/9/complete/")).toBe(true));
  });

  it("is only for drivers", () => {
    currentUser = { ...driver, role: "guest" };
    const { fetchMock } = fakeApi({});
    renderWithClient(<DrivingPage />);

    expect(screen.getByText("Driving is for Keyhouse drivers")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
