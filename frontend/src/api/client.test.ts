import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { ApiError, api, errorMessage, fieldErrors, getTokens, handleSessionExpired, setTokens } from "./client";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

type FetchMock = Mock<(url: string, init: RequestInit) => Promise<Response>>;

let fetchMock: FetchMock;
let sessionExpired: Mock<() => void>;

beforeEach(() => {
  fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
  vi.stubGlobal("fetch", fetchMock);
  sessionExpired = vi.fn<() => void>();
  handleSessionExpired(sessionExpired);
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const authHeader = (call: [string, RequestInit]) => call[1].headers as Record<string, string>;
const urls = () => fetchMock.mock.calls.map((call) => call[0]);

/** A server whose access tokens are "old" (expired) or "new"; refreshing swaps one for the other. */
function serverWithExpiredToken(refresh: () => Promise<Response> | Response = () => json(200, { access: "new" })) {
  fetchMock.mockImplementation(async (url, init) => {
    if (url === "/api/auth/refresh/") return refresh();
    const auth = (init.headers as Record<string, string>).Authorization;
    return auth === "Bearer new" ? json(200, { url }) : json(401, { detail: "Token expired" });
  });
}

describe("api", () => {
  it("sends the access token and drops empty query parameters", async () => {
    setTokens({ access: "abc", refresh: "r" });
    fetchMock.mockResolvedValue(json(200, { ok: true }));

    const data = await api("/api/properties/", { params: { city: "Lisbon", guests: 2, max_price: "", page: null } });

    expect(data).toEqual({ ok: true });
    expect(urls()).toEqual(["/api/properties/?city=Lisbon&guests=2"]);
    expect(authHeader(fetchMock.mock.calls[0]).Authorization).toBe("Bearer abc");
  });

  it("sends JSON bodies with a content type, and FormData without one", async () => {
    fetchMock.mockImplementation(async () => json(201, {}));

    await api("/api/a/", { method: "POST", body: { name: "Kyoto" } });
    await api("/api/b/", { method: "POST", body: new FormData() });

    expect(authHeader(fetchMock.mock.calls[0])["Content-Type"]).toBe("application/json");
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBe('{"name":"Kyoto"}');
    expect(authHeader(fetchMock.mock.calls[1])["Content-Type"]).toBeUndefined();
  });

  it("returns undefined for 204 No Content", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(api("/api/bookings/1/", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("refreshes an expired access token and retries the request once", async () => {
    setTokens({ access: "old", refresh: "r1" });
    serverWithExpiredToken();

    await expect(api("/api/users/me/")).resolves.toEqual({ url: "/api/users/me/" });

    expect(urls()).toEqual(["/api/users/me/", "/api/auth/refresh/", "/api/users/me/"]);
    expect(JSON.parse((fetchMock.mock.calls[1][1] as RequestInit).body as string)).toEqual({ refresh: "r1" });
    expect(getTokens()).toEqual({ access: "new", refresh: "r1" });
    expect(sessionExpired).not.toHaveBeenCalled();
  });

  it("shares one refresh between requests that fail at the same time", async () => {
    setTokens({ access: "old", refresh: "r1" });
    let finishRefresh!: () => void;
    serverWithExpiredToken(() => new Promise((resolve) => (finishRefresh = () => resolve(json(200, { access: "new" })))));

    const requests = Promise.all([api("/api/a/"), api("/api/b/"), api("/api/c/")]);
    await vi.waitFor(() => expect(urls()).toContain("/api/auth/refresh/"));
    // Let the other two 401s arrive while the refresh is still in flight.
    await vi.waitFor(() => expect(urls().filter((u) => u !== "/api/auth/refresh/")).toHaveLength(3));
    finishRefresh();

    await expect(requests).resolves.toEqual([{ url: "/api/a/" }, { url: "/api/b/" }, { url: "/api/c/" }]);
    expect(urls().filter((u) => u === "/api/auth/refresh/")).toHaveLength(1);
  });

  it("signs out when the refresh token is rejected too", async () => {
    setTokens({ access: "old", refresh: "r1" });
    serverWithExpiredToken(() => json(401, { detail: "Token is blacklisted" }));

    const error = await api("/api/users/me/").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(401);
    expect(getTokens()).toBeNull();
    expect(sessionExpired).toHaveBeenCalledTimes(1);
  });

  it("doesn't try to refresh when nobody is signed in", async () => {
    fetchMock.mockResolvedValue(json(401, { detail: "Authentication credentials were not provided." }));

    await expect(api("/api/bookings/")).rejects.toThrow("Authentication credentials were not provided.");
    expect(urls()).toEqual(["/api/bookings/"]);
    expect(sessionExpired).not.toHaveBeenCalled();
  });

  it("turns a network failure into a readable error with status 0", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    const error = (await api("/api/properties/").catch((e: unknown) => e)) as ApiError;

    expect(error.status).toBe(0);
    expect(error.message).toBe("Can't reach the server. Check your connection and try again.");
  });

  it("copes with an error page that isn't JSON", async () => {
    fetchMock.mockResolvedValue(new Response("<h1>Bad gateway</h1>", { status: 502 }));

    await expect(api("/api/properties/")).rejects.toThrow("The server ran into a problem. Try again in a moment.");
  });
});

describe("token storage", () => {
  it("survives storage being unavailable", () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });

    expect(getTokens()).toBeNull();
    expect(() => setTokens({ access: "a", refresh: "r" })).not.toThrow();

    getItem.mockRestore();
    setItem.mockRestore();
  });
});

describe("errorMessage", () => {
  it("uses DRF's detail message", () => {
    expect(errorMessage({ detail: "Not found." }, 404)).toBe("Not found.");
  });

  it("uses the first field error, including nested ones", () => {
    expect(errorMessage({ check_out: ["Check-out must be after check-in."] })).toBe("Check-out must be after check-in.");
    expect(errorMessage({ non_field_errors: [{ dates: "Those dates are taken." }] })).toBe("Those dates are taken.");
  });

  it("falls back to a message for the status", () => {
    expect(errorMessage(null, 429)).toBe("Too many attempts. Wait a minute, then try again.");
    expect(errorMessage(null, 500)).toBe("The server ran into a problem. Try again in a moment.");
    expect(errorMessage(null, 400)).toBe("Something went wrong. Try again.");
  });
});

describe("fieldErrors", () => {
  it("maps each field to its first message", () => {
    const error = new ApiError(400, { email: ["Enter a valid email address.", "Too long."], password: "Too short." });

    expect(fieldErrors(error)).toEqual({ email: "Enter a valid email address.", password: "Too short." });
  });

  it("returns nothing for errors that aren't from the API", () => {
    expect(fieldErrors(new Error("boom"))).toEqual({});
  });
});
