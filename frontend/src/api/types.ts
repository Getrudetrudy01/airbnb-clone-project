export type Role = "guest" | "host" | "driver" | "admin";

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  role: Role;
  /** One of the shared demo accounts: browsing and booking only. */
  is_demo: boolean;
  date_joined: string;
}

export interface PublicUser {
  id: number;
  name: string;
}

export interface PhotoCredit {
  author: string;
  license: string;
  license_url: string;
  source_url: string;
}

export interface ListingImage {
  id: number;
  /** Full size, for the stay page. */
  image: string;
  /** A smaller copy for listing cards (the same file for photos hosts upload). */
  thumbnail: string;
  caption: string;
  /** Set for the openly licensed demo photos, which need attribution. */
  credit: PhotoCredit | null;
  created_at: string;
}

export interface Listing {
  id: number;
  host: PublicUser;
  title: string;
  description: string;
  address: string;
  city: string;
  country: string;
  price_per_night: string;
  max_guests: number;
  /** Looked up from the address when the listing is saved; null if it couldn't be found. */
  latitude: string | null;
  longitude: string | null;
  /** IANA time zone, e.g. "Africa/Nairobi". Ride pickup times are local to it. */
  timezone: string;
  /** Rides need the place's location and time zone. */
  rides_available: boolean;
  images: ListingImage[];
  average_rating: number | null;
  review_count: number;
  created_at: string;
  updated_at: string;
}

export type ListingInput = Pick<
  Listing,
  "title" | "description" | "address" | "city" | "country" | "price_per_night" | "max_guests" | "timezone"
>;

export type BookingStatus = "pending" | "confirmed" | "cancelled";

export interface Booking {
  id: number;
  property: number;
  property_title: string;
  /** Public name only: hosts, including the shared demo host, never see the guest's email. */
  guest: PublicUser;
  check_in: string;
  check_out: string;
  nights: number;
  guests: number;
  total_price: string;
  status: BookingStatus;
  created_at: string;
}

export interface Place {
  label: string;
  latitude: string;
  longitude: string;
}

export interface Vehicle {
  make: string;
  model: string;
  colour: string;
  plate: string;
  seats: number;
}

export type RideDirection = "to_stay" | "from_stay";
export type RideStatus = "pending" | "requested" | "accepted" | "completed" | "cancelled";
export type RideCancelReason = "" | "guest" | "unpaid" | "no_driver" | "stay_cancelled";

export interface Ride {
  id: number;
  stay: { booking: number; property: number; title: string; check_in: string; check_out: string };
  direction: RideDirection;
  pickup: Place;
  dropoff: Place;
  /** With the stay's UTC offset, e.g. "2026-12-07T14:30:00+03:00". */
  pickup_at: string;
  timezone: string;
  passengers: number;
  notes: string;
  distance_km: string;
  duration_minutes: number;
  fare: string;
  currency: string;
  paid: boolean;
  status: RideStatus;
  cancel_reason: RideCancelReason;
  /** After this moment the guest can no longer cancel. */
  cancel_deadline: string;
  guest: PublicUser;
  driver: (PublicUser & { vehicle: Vehicle | null }) | null;
  created_at: string;
}

export interface RideInput {
  booking: number;
  direction: RideDirection;
  place: Place;
  /** The stay's local time, without an offset: "2026-12-07T14:30". */
  pickup_at: string;
  passengers: number;
  notes: string;
}

export interface RideQuote {
  distance_km: string;
  duration_minutes: number;
  fare: string;
  currency: string;
}

export interface Review {
  id: number;
  booking: number;
  property: number;
  author: PublicUser;
  rating: number;
  comment: string;
  created_at: string;
}

export interface DateRange {
  check_in: string;
  check_out: string;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}
