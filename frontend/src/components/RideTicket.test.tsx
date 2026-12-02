import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { makeRide } from "../test/fixtures";
import { directionsUrl, RideTicket } from "./RideTicket";

const routeStops = () => within(screen.getByRole("list")).getAllByRole("listitem").map((li) => li.textContent);

describe("RideTicket", () => {
  it("shows the pickup time in the stay's time zone, whatever the viewer's", () => {
    // The tests run in UTC; the ride is at 11:30 UTC, which is 14:30 in Nairobi.
    render(<RideTicket ride={makeRide({ pickup_at: "2026-12-07T11:30:00Z" })} viewer="guest" />);

    expect(screen.getByText("14:30")).toBeInTheDocument();
    expect(screen.getByText("Nairobi time")).toBeInTheDocument();
    expect(screen.getByText(/To the stay · Mon, 7 Dec 2026/)).toBeInTheDocument();
  });

  it("puts the stay at the right end of the route", () => {
    const { rerender } = render(<RideTicket ride={makeRide()} viewer="guest" />);
    expect(routeStops()).toEqual([
      "PickupJomo Kenyatta International Airport, Embakasi, Nairobi, Kenya",
      "Drop-offArgwings Kodhek Road, Nairobi",
    ]);

    const ride = makeRide({ direction: "from_stay" });
    rerender(<RideTicket ride={{ ...ride, pickup: ride.dropoff, dropoff: ride.pickup }} viewer="guest" />);
    expect(screen.getByText(/From the stay/)).toBeInTheDocument();
    expect(routeStops()[0]).toBe("PickupArgwings Kodhek Road, Nairobi");
  });

  it("shows guests their driver and car once a driver accepts", () => {
    const { rerender } = render(<RideTicket ride={makeRide()} viewer="guest" />);
    expect(screen.getByText("Finding a driver")).toBeInTheDocument();
    expect(screen.getByText("Not yet")).toBeInTheDocument();

    const driver = {
      id: 12,
      name: "Joseph K.",
      vehicle: { make: "Toyota", model: "Noah", colour: "Silver", plate: "KDM 482Q", seats: 6 },
    };
    rerender(<RideTicket ride={makeRide({ status: "accepted", driver })} viewer="guest" />);

    expect(screen.getByText("Driver assigned")).toBeInTheDocument();
    expect(screen.getByText(/Joseph K\. drives a silver Toyota Noah, plate/)).toHaveTextContent("KDM 482Q");
  });

  it("shows drivers the guest and their note", () => {
    render(<RideTicket ride={makeRide()} viewer="driver" showStay />);

    expect(screen.getByText("Sam M.")).toBeInTheDocument();
    expect(screen.getByText("From the guest")).toBeInTheDocument();
    expect(screen.getByText("Flight KQ 101")).toBeInTheDocument();
    expect(screen.getByText("Garden cottage in Kilimani")).toBeInTheDocument();
  });

  it("explains why a ride was cancelled", () => {
    render(<RideTicket ride={makeRide({ status: "cancelled", cancel_reason: "no_driver" })} viewer="guest" />);

    expect(screen.getByText("Cancelled")).toBeInTheDocument();
    expect(screen.getByText(/No driver was free in time/)).toBeInTheDocument();
  });

  it("links to directions between the two ends", () => {
    const ride = makeRide();
    expect(directionsUrl(ride.pickup, ride.dropoff)).toBe(
      "https://www.google.com/maps/dir/?api=1&origin=-1.316949,36.928857&destination=-1.294500,36.784000",
    );
  });
});
