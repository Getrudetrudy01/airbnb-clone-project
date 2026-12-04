import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import {
  ApiError,
  api,
  errorMessage,
  fieldErrors,
  handleSessionExpired,
  hasSession,
  setAccessToken,
  watchOtherTabs,
} from "./client";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

type FetchMock = Mock<(url: string, init: RequestInit) => Promise<Response>>;

let fetchMock: FetchMock;
let sessionExpired: Mock<() => void>;

beforeEach(() => {
  setAccessToken(null);
  localStorage.clear();
  fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
  vi.stubGlobal("fetch", fetchMock);
  sessionExpired = vi.fn<() => void>();
  handleSessionExpired(sessionExpired);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const headersOf = (call: [string, RequestInit]) => call[1].headers as Record<string, string>;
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
    setAccessToken("abc");
    fetchMock.mockResolvedValue(json(200, { ok: true }));

    const data = await api("/api/properties/", { params: { city: "Lisbon", guests: 2, max_price: "", page: null } });

    expect(data).toEqual({ ok: true });
    expect(urls()).toEqual(["/api/properties/?city=Lisbon&guests=2"]);
    expect(headersOf(fetchMock.mock.calls[0]).Authorization).toBe("Bearer abc");
  });

  it("sends JSON bodies with a content type, and FormData without one", async () => {
    fetchMock.mockImplementation(async () => json(201, {}));

    await api("/api/a/", { method: "POST", body: { name: "Kyoto" } });
    await api("/api/b/", { method: "POST", body: new FormData() });

    expect(headersOf(fetchMock.mock.calls[0])["Content-Type"]).toBe("application/json");
    expect((fetchMock.mock.calls[0][1] as RequestInit).body).toBe('{"name":"Kyoto"}');
    expect(headersOf(fetchMock.mock.calls[1])["Content-Type"]).toBeUndefined();
  });

  it("returns undefined for 204 No Content", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(api("/api/bookings/1/", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("refreshes an expired access token with the cookie, then retries once", async () => {
    setAccessToken("old");
    serverWithExpiredToken();

    await expect(api("/api/users/me/")).resolves.toEqual({ url: "/api/users/me/" });

    expect(urls()).toEqual(["/api/users/me/", "/api/auth/refresh/", "/api/users/me/"]);
    // No refresh token in the request: the browser sends the HttpOnly cookie by itself.
    expect((fetchMock.mock.calls[1][1] as RequestInit).body).toBeUndefined();
    expect(headersOf(fetchMock.mock.calls[2]).Authorization).toBe("Bearer new");
    expect(sessionExpired).not.toHaveBeenCalled();
  });

  it("shares one refresh between requests that fail at the same time", async () => {
    setAccessToken("old");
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

  it("takes turns with other tabs when the browser supports locks", async () => {
    type LockRequest = (name: string, task: () => Promise<unknown>) => Promise<unknown>;
    const request = vi.fn<LockRequest>(async (_name, task) => task());
    Object.defineProperty(navigator, "locks", { value: { request }, configurable: true });
    try {
      setAccessToken("old");
      serverWithExpiredToken();

      await api("/api/users/me/");

      expect(request).toHaveBeenCalledWith("keyhouse-refresh", expect.any(Function));
    } finally {
      Reflect.deleteProperty(navigator, "locks");
    }
  });

  it("signs out when the refresh cookie is rejected too", async () => {
    setAccessToken("old");
    serverWithExpiredToken(() => json(401, { detail: "You're not logged in." }));

    const error = await api("/api/users/me/").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(401);
    expect(hasSession()).toBe(false);
    expect(sessionExpired).toHaveBeenCalledTimes(1);
  });

  it("stays signed in when the refresh fails for another reason", async () => {
    setAccessToken("old");
    serverWithExpiredToken(() => json(503, null));

    await expect(api("/api/users/me/")).rejects.toThrow("Token expired");

    expect(hasSession()).toBe(true);
    expect(sessionExpired).not.toHaveBeenCalled();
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

describe("the session flag", () => {
  it("records that someone is logged in, but never a token", () => {
    localStorage.setItem("keyhouse.tokens", '{"access":"a","refresh":"r"}'); // Left by an earlier version.

    setAccessToken("secret-access-token");

    expect(hasSession()).toBe(true);
    expect(JSON.stringify({ ...localStorage })).not.toContain("secret");
    expect(localStorage.getItem("keyhouse.tokens")).toBeNull();
  });

  it("assumes a session might exist when storage is unavailable", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("SecurityError");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("QuotaExceededError");
    });

    expect(() => setAccessToken("a")).not.toThrow();
    expect(hasSession()).toBe(true);
  });

  it("notices another tab logging out", () => {
    const ended = vi.fn<() => void>();
    const stop = watchOtherTabs(ended);
    setAccessToken("a");

    localStorage.removeItem("keyhouse.session"); // What the other tab does.
    window.dispatchEvent(new StorageEvent("storage", { key: "keyhouse.session", newValue: null }));
    stop();

    expect(ended).toHaveBeenCalledTimes(1);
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
