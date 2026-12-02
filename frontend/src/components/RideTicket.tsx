import type { ReactNode } from "react";

import type { Place, Ride } from "../api/types";
import { formatDateIn, formatDuration, formatMoney, formatTimeIn, zoneCity } from "../lib/format";

const STATUS_LABEL: Record<Ride["status"], string> = {
  pending: "Awaiting payment",
  requested: "Finding a driver",
  accepted: "Driver assigned",
  completed: "Completed",
  cancelled: "Cancelled",
};

const CANCEL_REASON: Record<Ride["cancel_reason"], string> = {
  "": "",
  guest: "You cancelled this ride.",
  unpaid: "It wasn't paid in time.",
  no_driver: "No driver was free in time. If you paid, you've been refunded in full.",
  stay_cancelled: "The stay was cancelled, so its rides were too.",
};

/** Status tones reuse the booking tags' colours. */
const STATUS_TONE: Record<Ride["status"], string> = {
  pending: "pending",
  requested: "pending",
  accepted: "confirmed",
  completed: "confirmed",
  cancelled: "cancelled",
};

const point = (p: Place) => `${p.latitude},${p.longitude}`;

/** Directions in Google Maps between two points; works on any phone without an API key. */
export function directionsUrl(from: Place, to: Place) {
  return `https://www.google.com/maps/dir/?api=1&origin=${point(from)}&destination=${point(to)}`;
}

interface RideTicketProps {
  ride: Ride;
  /** "guest" shows the driver and car; "driver" shows the guest, notes and directions. */
  viewer: "guest" | "driver";
  /** Show which stay the ride belongs to (on lists that mix stays). */
  showStay?: boolean;
  children?: ReactNode;
}

/** A ride as a transit ticket: the stub carries the local pickup time, the body the route. */
export function RideTicket({ ride, viewer, showStay = false, children }: RideTicketProps) {
  const tone = STATUS_TONE[ride.status];
  return (
    <article className={`rideticket rideticket--${tone}`} aria-label={`Ride ${STATUS_LABEL[ride.status].toLowerCase()}`}>
      <div className="rideticket-stub">
        <span className="rideticket-time">{formatTimeIn(ride.pickup_at, ride.timezone)}</span>
        <span className="rideticket-zone">{zoneCity(ride.timezone)} time</span>
      </div>

      <div className="rideticket-body">
        <div className="rideticket-head">
          <div>
            <p className="rideticket-eyebrow">
              {ride.direction === "to_stay" ? "To the stay" : "From the stay"} · {formatDateIn(ride.pickup_at, ride.timezone)}
            </p>
            {showStay && <p className="rideticket-stay">{ride.stay.title}</p>}
          </div>
          <span className={`status status--${tone}`}>{STATUS_LABEL[ride.status]}</span>
        </div>

        <ol className="rideticket-route">
          <li>
            <span className="rideticket-route-label">Pickup</span>
            {ride.pickup.label}
          </li>
          <li>
            <span className="rideticket-route-label">Drop-off</span>
            {ride.dropoff.label}
          </li>
        </ol>

        <dl className="rideticket-facts">
          <div>
            <dt>Passengers</dt>
            <dd>{ride.passengers}</dd>
          </div>
          <div>
            <dt>Trip</dt>
            <dd>
              {ride.distance_km} km · {formatDuration(ride.duration_minutes)}
            </dd>
          </div>
          <div>
            <dt>Fare</dt>
            <dd>{formatMoney(ride.fare)}</dd>
          </div>
          {viewer === "driver" ? (
            <div>
              <dt>Guest</dt>
              <dd>{ride.guest.name}</dd>
            </div>
          ) : (
            <div>
              <dt>Driver</dt>
              <dd>{ride.driver ? ride.driver.name : ride.status === "cancelled" ? "None" : "Not yet"}</dd>
            </div>
          )}
        </dl>

        {viewer === "guest" && ride.driver?.vehicle && ride.status !== "cancelled" && (
          <p className="rideticket-car">
            {ride.driver.name} drives a {ride.driver.vehicle.colour.toLowerCase()} {ride.driver.vehicle.make}{" "}
            {ride.driver.vehicle.model}, plate <span className="mono">{ride.driver.vehicle.plate}</span>.
          </p>
        )}
        {ride.notes && (viewer === "driver" || ride.status !== "cancelled") && (
          <p className="rideticket-notes">
            <span className="rideticket-route-label">{viewer === "driver" ? "From the guest" : "Your note"}</span>
            {ride.notes}
          </p>
        )}
        {ride.status === "cancelled" && ride.cancel_reason && (
          <p className="muted small">{CANCEL_REASON[ride.cancel_reason]}</p>
        )}

        {children && <div className="rideticket-actions">{children}</div>}
      </div>
    </article>
  );
}
