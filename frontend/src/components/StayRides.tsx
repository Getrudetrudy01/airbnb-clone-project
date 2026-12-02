import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "../api/client";
import { useListing, useRides } from "../api/queries";
import type { Booking, Ride } from "../api/types";
import { formatMoney, today } from "../lib/format";
import { paymentErrorMessage, usePayForRide } from "../lib/payments";
import { useNow } from "../lib/useNow";
import { RideForm } from "./RideForm";
import { RideTicket } from "./RideTicket";
import { Notice, Spinner } from "./ui";

const ACTIVE: Ride["status"][] = ["pending", "requested", "accepted"];

/** The rides section of a stay: its rides, and booking a new one. For the stay's guest. */
export function StayRides({ booking }: { booking: Booking }) {
  const rides = useRides();
  const listing = useListing(booking.property);
  const [formOpen, setFormOpen] = useState(false);

  const mine = (rides.data?.results ?? [])
    .filter((r) => r.stay.booking === booking.id)
    .sort((a, b) => a.pickup_at.localeCompare(b.pickup_at));
  const upcoming = mine.filter((r) => ACTIVE.includes(r.status));
  const earlier = mine.filter((r) => !ACTIVE.includes(r.status));

  const stayOver = booking.check_out < today();
  const canBook = booking.status === "confirmed" && !stayOver && listing.data?.rides_available;

  return (
    <section className="stay-rides" id="rides" aria-labelledby="rides-title">
      <div className="stay-rides-head">
        <h2 id="rides-title" className="section-title section-title--sm">
          Rides
        </h2>
        {canBook && !formOpen && (
          <button type="button" className="btn btn--primary btn--sm" onClick={() => setFormOpen(true)}>
            Book a ride
          </button>
        )}
      </div>

      {rides.isPending || listing.isPending ? (
        <Spinner label="Loading rides" />
      ) : rides.isError ? (
        <Notice tone="error">{rides.error.message}</Notice>
      ) : (
        <>
          {formOpen && listing.data && (
            <RideForm booking={booking} listing={listing.data} onCancel={() => setFormOpen(false)} />
          )}

          {mine.length === 0 && !formOpen && (
            <p className="muted">
              {canBook
                ? `Need a ride from the airport or station, or back again? A Keyhouse driver can take you, at a fixed fare you see before you pay.`
                : booking.status === "pending"
                  ? "Once your stay is confirmed, you can book rides to and from it here."
                  : booking.status === "cancelled" || stayOver
                    ? "No rides for this stay."
                    : "Rides aren't available for this place yet."}
            </p>
          )}

          {upcoming.length > 0 && (
            <div className="rides">
              {upcoming.map((ride) => (
                <RideTicket key={ride.id} ride={ride} viewer="guest">
                  <GuestRideActions ride={ride} />
                </RideTicket>
              ))}
            </div>
          )}

          {earlier.length > 0 && (
            <details className="rides-earlier" open={upcoming.length === 0 && !formOpen}>
              <summary>
                Completed and cancelled <span className="tab-count">{earlier.length}</span>
              </summary>
              <div className="rides">
                {earlier.map((ride) => (
                  <RideTicket key={ride.id} ride={ride} viewer="guest" />
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </section>
  );
}

function GuestRideActions({ ride }: { ride: Ride }) {
  const queryClient = useQueryClient();
  const pay = usePayForRide();
  const cancel = useMutation({
    mutationFn: () => api<Ride>(`/api/rides/${ride.id}/cancel/`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["rides"] }),
  });

  const now = useNow();
  const canCancel = Date.parse(ride.cancel_deadline) > now;
  const confirmCancel = () => {
    const refund = ride.paid ? ` You'll be refunded ${formatMoney(ride.fare)}.` : "";
    if (window.confirm(`Cancel this ride?${refund}`)) cancel.mutate();
  };

  return (
    <>
      {pay.isError && <Notice tone="error">{paymentErrorMessage(pay.error, "ride")}</Notice>}
      {cancel.isError && <Notice tone="error">{cancel.error.message}</Notice>}
      {ride.status === "pending" && (
        <button
          type="button"
          className="btn btn--primary btn--sm"
          onClick={() => pay.mutate(ride.id)}
          disabled={pay.isPending || pay.isSuccess}
        >
          {pay.isPending || pay.isSuccess ? "Opening checkout…" : `Pay ${formatMoney(ride.fare)}`}
        </button>
      )}
      {canCancel ? (
        <button type="button" className="btn btn--danger btn--sm" onClick={confirmCancel} disabled={cancel.isPending}>
          {cancel.isPending ? "Cancelling…" : "Cancel ride"}
        </button>
      ) : (
        <p className="muted small">It's too close to pickup to cancel.</p>
      )}
    </>
  );
}
