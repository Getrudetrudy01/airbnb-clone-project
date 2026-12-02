import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState, type FormEvent, type KeyboardEvent } from "react";

import { api, errorMessage, fieldErrors } from "../api/client";
import type { Booking, Listing, Place, Ride, RideDirection, RideInput, RideQuote } from "../api/types";
import { daysBetween, formatDuration, formatLongDate, formatMoney, zoneCity } from "../lib/format";
import { paymentErrorMessage, usePayForRide } from "../lib/payments";
import { Field, Notice } from "./ui";

const MAX_PASSENGERS = 6;

interface RideFormProps {
  booking: Booking;
  listing: Listing;
  onCancel: () => void;
}

/**
 * Book a ride to or from a stay. Address search runs when the guest asks for it, never as
 * they type: OpenStreetMap's free search service doesn't allow search-as-you-type.
 */
export function RideForm({ booking, listing, onCancel }: RideFormProps) {
  const queryClient = useQueryClient();
  const ids = useId();
  const [direction, setDirection] = useState<RideDirection>("to_stay");
  const [query, setQuery] = useState("");
  const [place, setPlace] = useState<Place | null>(null);
  const [day, setDay] = useState(booking.check_in);
  const [dayTouched, setDayTouched] = useState(false);
  const [time, setTime] = useState("");
  const [passengers, setPassengers] = useState(Math.min(booking.guests, MAX_PASSENGERS));
  const [notes, setNotes] = useState("");
  const [missing, setMissing] = useState<{ place?: string; time?: string }>({});
  const pay = usePayForRide();

  const search = useMutation({
    mutationFn: (q: string) =>
      api<Place[]>("/api/places/", {
        params: { q, near_latitude: listing.latitude, near_longitude: listing.longitude },
      }),
    onSuccess: (results) => setPlace(results.length === 1 ? results[0] : null),
  });

  const quote = useQuery({
    queryKey: ["ride-quote", booking.id, place?.latitude, place?.longitude],
    queryFn: () =>
      api<RideQuote>("/api/rides/quote/", { method: "POST", body: { booking: booking.id, place: { ...place! } } }),
    enabled: place !== null,
    staleTime: Infinity,
  });

  const book = useMutation({
    mutationFn: (input: RideInput) => api<Ride>("/api/rides/", { method: "POST", body: { ...input } }),
    onSuccess: (ride) => {
      queryClient.invalidateQueries({ queryKey: ["rides"] });
      pay.mutate(ride.id);
    },
  });
  const errors = fieldErrors(book.error);

  const runSearch = () => {
    const q = query.trim();
    if (q.length < 3) {
      setMissing((m) => ({ ...m, place: "Type at least 3 characters, e.g. “airport”." }));
      return;
    }
    setMissing((m) => ({ ...m, place: undefined }));
    search.mutate(q);
  };

  const onSearchKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault(); // Search, rather than submitting the whole form.
      runSearch();
    }
  };

  const chooseDirection = (next: RideDirection) => {
    setDirection(next);
    // Arrivals usually happen on check-in day and departures on check-out day.
    if (!dayTouched) setDay(next === "to_stay" ? booking.check_in : booking.check_out);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const problems = {
      place: place ? undefined : "Search for the place and choose it from the results.",
      time: time ? undefined : "Choose a pickup time.",
    };
    setMissing(problems);
    if (problems.place || problems.time || !place) return;
    book.mutate({ booking: booking.id, direction, place, pickup_at: `${day}T${time}`, passengers, notes: notes.trim() });
  };

  const placeLabel = direction === "to_stay" ? "Where should we pick you up?" : "Where are you going?";
  const busy = book.isPending || pay.isPending || pay.isSuccess;
  const results = search.data ?? [];
  const zone = zoneCity(listing.timezone);

  return (
    <form className="ride-form" onSubmit={submit} noValidate aria-labelledby={`${ids}-title`}>
      <h3 id={`${ids}-title`} className="ride-form-title">
        Book a ride
      </h3>

      <fieldset className="segmented">
        <legend className="visually-hidden">Direction</legend>
        {(["to_stay", "from_stay"] as const).map((d) => (
          <label key={d} className={direction === d ? "is-on" : ""}>
            <input
              type="radio"
              name={`${ids}-direction`}
              value={d}
              checked={direction === d}
              onChange={() => chooseDirection(d)}
            />
            {d === "to_stay" ? "To the stay" : "From the stay"}
          </label>
        ))}
      </fieldset>

      <Field
        label={placeLabel}
        htmlFor={`${ids}-q`}
        error={missing.place ?? errors.place ?? (search.isError ? errorMessage(search.error) : undefined)}
        hint="An airport, station, hotel or street address. Search, then choose the right result."
      >
        <div className="place-search">
          <input
            id={`${ids}-q`}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onSearchKey}
            placeholder={`e.g. ${listing.city} airport`}
            autoComplete="off"
          />
          <button type="button" className="btn btn--ghost" onClick={runSearch} disabled={search.isPending}>
            {search.isPending ? "Searching…" : "Search"}
          </button>
        </div>
      </Field>

      {search.isSuccess &&
        (results.length === 0 ? (
          <p className="muted small" role="status">
            Nothing found for “{search.variables}”. Try a landmark or a fuller address.
          </p>
        ) : (
          <fieldset className="place-results">
            <legend className="visually-hidden">Search results</legend>
            {results.map((r) => (
              <label key={`${r.latitude},${r.longitude}`} className={place === r ? "is-on" : ""}>
                <input type="radio" name={`${ids}-place`} checked={place === r} onChange={() => setPlace(r)} />
                {r.label}
              </label>
            ))}
          </fieldset>
        ))}

      <div className="field-row">
        <Field label="Day" htmlFor={`${ids}-day`}>
          <select
            id={`${ids}-day`}
            value={day}
            onChange={(e) => {
              setDay(e.target.value);
              setDayTouched(true);
            }}
          >
            {daysBetween(booking.check_in, booking.check_out).map((d) => (
              <option key={d} value={d}>
                {formatLongDate(d)}
                {d === booking.check_in ? " (check-in)" : d === booking.check_out ? " (check-out)" : ""}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label="Pickup time"
          htmlFor={`${ids}-time`}
          error={missing.time ?? errors.pickup_at}
          hint={`${zone} time, where the stay is.`}
        >
          <input id={`${ids}-time`} type="time" value={time} onChange={(e) => setTime(e.target.value)} />
        </Field>
      </div>

      <div className="field-row">
        <Field label="Passengers" htmlFor={`${ids}-pax`} error={errors.passengers}>
          <select id={`${ids}-pax`} value={passengers} onChange={(e) => setPassengers(Number(e.target.value))}>
            {Array.from({ length: Math.min(booking.guests, MAX_PASSENGERS) }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Note for the driver" htmlFor={`${ids}-notes`} error={errors.notes} hint="Optional">
          <input
            id={`${ids}-notes`}
            value={notes}
            maxLength={300}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Flight number, luggage, where to meet"
          />
        </Field>
      </div>

      {place && (
        <div className="ride-quote" role="status">
          {quote.isPending ? (
            <span className="muted">Working out the fare…</span>
          ) : quote.isError ? (
            <span className="field-message">{errorMessage(quote.error)}</span>
          ) : (
            <>
              <span>
                About {quote.data.distance_km} km · {formatDuration(quote.data.duration_minutes)}
              </span>
              <strong className="ride-quote-fare">{formatMoney(quote.data.fare)}</strong>
            </>
          )}
        </div>
      )}

      {book.isError && !errors.place && !errors.pickup_at && !errors.passengers && (
        <Notice tone="error">{errors.booking ?? book.error.message}</Notice>
      )}
      {pay.isError && <Notice tone="error">{paymentErrorMessage(pay.error, "ride")} Your ride is saved below.</Notice>}

      <p className="muted small">
        You pay the fixed fare now. A Keyhouse driver accepts the ride and you'll see their name and car here. If no
        driver is free by an hour before pickup, you're refunded in full. You can cancel up to 2 hours before pickup.
      </p>

      <div className="ride-form-actions">
        <button type="submit" className="btn btn--primary" disabled={busy || quote.isError}>
          {book.isPending
            ? "Booking…"
            : pay.isPending || pay.isSuccess
              ? "Opening checkout…"
              : quote.data && place
                ? `Book and pay ${formatMoney(quote.data.fare)}`
                : "Book and pay"}
        </button>
        <button type="button" className="btn btn--ghost" onClick={onCancel} disabled={busy}>
          Not now
        </button>
      </div>
    </form>
  );
}
