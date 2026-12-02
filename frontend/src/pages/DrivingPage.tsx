import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError } from "../api/client";
import { useOpenRides, useRides } from "../api/queries";
import type { Ride } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { directionsUrl, RideTicket } from "../components/RideTicket";
import { EmptyState, Notice, Spinner } from "../components/ui";
import { useNow } from "../lib/useNow";

type Tab = "open" | "mine" | "done";

const byPickup = (a: Ride, b: Ride) => a.pickup_at.localeCompare(b.pickup_at);

/** For Keyhouse drivers: paid rides waiting for a driver, and their own schedule. */
export function DrivingPage() {
  const { user } = useAuth();
  const isDriver = user?.role === "driver";
  const open = useOpenRides(isDriver);
  const rides = useRides(isDriver);
  const [tab, setTab] = useState<Tab>("open");

  if (!isDriver) {
    return (
      <div className="page page--narrow">
        <EmptyState title="Driving is for Keyhouse drivers">
          Driver accounts are set up by Keyhouse staff. To book a ride, open one of your trips.
        </EmptyState>
      </div>
    );
  }

  const driving = (rides.data?.results ?? []).filter((r) => r.driver?.id === user.id);
  const lists: Record<Tab, Ride[]> = {
    open: [...(open.data?.results ?? [])].sort(byPickup),
    mine: driving.filter((r) => r.status === "accepted").sort(byPickup),
    done: driving.filter((r) => r.status === "completed").sort((a, b) => byPickup(b, a)),
  };
  const tabs: { id: Tab; label: string }[] = [
    { id: "open", label: "Waiting for a driver" },
    { id: "mine", label: "Your rides" },
    { id: "done", label: "Completed" },
  ];
  const query = tab === "open" ? open : rides;
  const visible = lists[tab];

  return (
    <div className="page">
      <header className="page-head">
        <h1 className="page-title">Driving</h1>
      </header>

      {user.is_demo && (
        <Notice>
          You're the shared demo driver, so you'll see rides booked by the demo guest. To see one arrive:{" "}
          explore as the demo guest, book and pay for a stay, then book a ride from that trip.
        </Notice>
      )}

      <div className="tabs" role="tablist" aria-label="Rides">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            className="tab"
            onClick={() => setTab(t.id)}
          >
            {t.label}
            <span className="tab-count">{lists[t.id].length}</span>
          </button>
        ))}
      </div>

      {query.isPending ? (
        <Spinner label="Loading rides" />
      ) : query.isError ? (
        <Notice tone="error">{query.error.message}</Notice>
      ) : visible.length === 0 ? (
        <EmptyState
          title={tab === "open" ? "No rides waiting" : tab === "mine" ? "No rides yet" : "Nothing completed yet"}
        >
          {tab === "open"
            ? "Paid rides that need a driver show up here. This list refreshes by itself."
            : tab === "mine"
              ? "Rides you accept show up here, soonest first."
              : undefined}
        </EmptyState>
      ) : (
        <div className="rides">
          {visible.map((ride) => (
            <RideTicket key={ride.id} ride={ride} viewer="driver" showStay>
              {tab === "open" ? (
                <AcceptButton ride={ride} onAccepted={() => setTab("mine")} />
              ) : tab === "mine" ? (
                <DriverActions ride={ride} />
              ) : null}
            </RideTicket>
          ))}
        </div>
      )}
    </div>
  );
}

function AcceptButton({ ride, onAccepted }: { ride: Ride; onAccepted: () => void }) {
  const queryClient = useQueryClient();
  const accept = useMutation({
    mutationFn: () => api<Ride>(`/api/rides/${ride.id}/accept/`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["rides"] });
      onAccepted();
    },
    // Taken by someone else meanwhile: refresh so it drops off the list.
    onError: (error) => {
      if (error instanceof ApiError && error.status === 400) queryClient.invalidateQueries({ queryKey: ["rides", "open"] });
    },
  });

  return (
    <>
      {accept.isError && <Notice tone="error">{accept.error.message}</Notice>}
      <button type="button" className="btn btn--primary btn--sm" onClick={() => accept.mutate()} disabled={accept.isPending}>
        {accept.isPending ? "Accepting…" : "Accept ride"}
      </button>
    </>
  );
}

function DriverActions({ ride }: { ride: Ride }) {
  const queryClient = useQueryClient();
  const complete = useMutation({
    mutationFn: () => api<Ride>(`/api/rides/${ride.id}/complete/`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["rides"] }),
  });
  const now = useNow();
  const started = Date.parse(ride.pickup_at) <= now;

  return (
    <>
      {complete.isError && <Notice tone="error">{complete.error.message}</Notice>}
      <a className="btn btn--ghost btn--sm" href={directionsUrl(ride.pickup, ride.dropoff)} target="_blank" rel="noreferrer">
        Route in Google Maps
      </a>
      {started ? (
        <button
          type="button"
          className="btn btn--primary btn--sm"
          onClick={() => complete.mutate()}
          disabled={complete.isPending}
        >
          {complete.isPending ? "Saving…" : "Mark as completed"}
        </button>
      ) : (
        <p className="muted small">
          You can mark it completed once pickup time has passed. If you can't make it, tell Keyhouse staff so they can
          give it to another driver.
        </p>
      )}
    </>
  );
}
