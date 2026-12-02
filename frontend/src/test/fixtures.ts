import type { Booking, Listing, Ride } from "../api/types";

export const listing: Listing = {
  id: 4,
  host: { id: 2, name: "Amara O." },
  title: "Garden cottage in Kilimani",
  description: "",
  address: "Argwings Kodhek Road",
  city: "Nairobi",
  country: "Kenya",
  price_per_night: "74.00",
  max_guests: 2,
  latitude: "-1.294500",
  longitude: "36.784000",
  timezone: "Africa/Nairobi",
  rides_available: true,
  images: [],
  average_rating: null,
  review_count: 0,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

export const booking: Booking = {
  id: 37,
  property: 4,
  property_title: listing.title,
  guest: { id: 5, name: "Sam M." },
  check_in: "2026-12-07",
  check_out: "2026-12-11",
  nights: 4,
  guests: 3,
  total_price: "296.00",
  status: "confirmed",
  created_at: "2026-11-01T00:00:00Z",
};

export const jkia = {
  label: "Jomo Kenyatta International Airport, Embakasi, Nairobi, Kenya",
  latitude: "-1.316949",
  longitude: "36.928857",
};

export function makeRide(overrides: Partial<Ride> = {}): Ride {
  return {
    id: 9,
    stay: { booking: booking.id, property: listing.id, title: listing.title, check_in: booking.check_in, check_out: booking.check_out },
    direction: "to_stay",
    pickup: jkia,
    dropoff: { label: "Argwings Kodhek Road, Nairobi", latitude: listing.latitude!, longitude: listing.longitude! },
    // 11:30 UTC is 14:30 in Nairobi.
    pickup_at: "2026-12-07T14:30:00+03:00",
    timezone: "Africa/Nairobi",
    passengers: 2,
    notes: "Flight KQ 101",
    distance_km: "21.2",
    duration_minutes: 47,
    fare: "27.32",
    currency: "usd",
    paid: true,
    status: "requested",
    cancel_reason: "",
    cancel_deadline: "2026-12-07T12:30:00+03:00",
    guest: { id: 5, name: "Sam M." },
    driver: null,
    created_at: "2026-11-01T00:00:00Z",
    ...overrides,
  };
}
