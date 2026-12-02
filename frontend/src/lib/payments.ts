import { useMutation } from "@tanstack/react-query";

import { api, ApiError } from "../api/client";

/** Leaving for Stripe's checkout page. An object, so tests can replace it. */
export const browser = {
  goTo(url: string) {
    window.location.assign(url);
  },
};

/** Starts Stripe Checkout for a booking and sends the browser there. */
export function usePayForBooking() {
  return useMutation({
    mutationFn: (bookingId: number) =>
      api<{ checkout_url: string }>("/api/payments/checkout/", { method: "POST", body: { booking: bookingId } }),
    onSuccess: ({ checkout_url }) => browser.goTo(checkout_url),
  });
}

/** Starts Stripe Checkout for a ride and sends the browser there. */
export function usePayForRide() {
  return useMutation({
    mutationFn: (rideId: number) =>
      api<{ checkout_url: string }>("/api/payments/checkout/", { method: "POST", body: { ride: rideId } }),
    onSuccess: ({ checkout_url }) => browser.goTo(checkout_url),
  });
}

export function paymentErrorMessage(error: unknown, kind: "booking" | "ride" = "booking") {
  if (error instanceof ApiError && error.status === 503) {
    return kind === "ride"
      ? "Online payment isn't set up on this server yet, so rides can't be paid for here."
      : "Online payment isn't set up on this server yet. Your booking stays reserved, and your host can confirm it.";
  }
  return error instanceof Error ? error.message : "Payment couldn't start. Try again.";
}
