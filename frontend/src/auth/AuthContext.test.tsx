import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { hasSession, setAccessToken } from "../api/client";
import { AuthProvider, useAuth } from "./AuthContext";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const me = { id: 1, email: "guest@example.com", first_name: "Ada", last_name: "Okafor", role: "guest", is_demo: false };

let fetchMock: Mock<(url: string, init: RequestInit) => Promise<Response>>;

beforeEach(() => {
  vi.useFakeTimers();
  setAccessToken(null);
  localStorage.clear();
  fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** A previous visit left someone logged in: the flag is set, and the browser holds the cookie. */
const loggedInBefore = () => localStorage.setItem("keyhouse.session", "1");

/** A server that answers each path from a list of responses, repeating the last one. */
function server(routes: Record<string, (() => Response | Promise<Response>)[]>) {
  fetchMock.mockImplementation(async (url) => {
    const queue = routes[url];
    if (!queue) return json(404, null);
    return (queue.length > 1 ? queue.shift()! : queue[0])();
  });
}

const urls = () => fetchMock.mock.calls.map((call) => call[0]);

function Probe() {
  const { status, user, logIn, logOut } = useAuth();
  return (
    <>
      <p>
        {status}
        {user && ` as ${user.email}`}
      </p>
      <button onClick={() => void logIn("guest@example.com", "pw")}>Log in</button>
      <button onClick={logOut}>Log out</button>
    </>
  );
}

function renderAuth() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AuthProvider>
        <Probe />
      </AuthProvider>
    </QueryClientProvider>,
  );
}

/** Let pending fetches settle, then move the clock on. */
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

describe("restoring a session on page load", () => {
  it("starts signed out, without asking the server, when nobody logged in before", () => {
    renderAuth();

    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("gets a new access token with the cookie, then loads the profile", async () => {
    loggedInBefore();
    server({ "/api/auth/refresh/": [() => json(200, { access: "fresh" })], "/api/users/me/": [() => json(200, me)] });

    renderAuth();
    expect(screen.getByText("loading")).toBeInTheDocument();
    await wait(0);

    expect(screen.getByText("signed-in as guest@example.com")).toBeInTheDocument();
    expect(urls()).toEqual(["/api/auth/refresh/", "/api/users/me/"]);
    expect((fetchMock.mock.calls[1][1].headers as Record<string, string>).Authorization).toBe("Bearer fresh");
  });

  it("keeps retrying while the server wakes up, then signs in", async () => {
    loggedInBefore();
    server({
      "/api/auth/refresh/": [
        () => json(502, null),
        () => Promise.reject(new TypeError("Failed to fetch")),
        () => json(200, { access: "fresh" }),
      ],
      "/api/users/me/": [() => json(200, me)],
    });

    renderAuth();
    await wait(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await wait(2_000); // first retry
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByText("loading")).toBeInTheDocument();
    await wait(4_000); // second retry succeeds

    expect(screen.getByText("signed-in as guest@example.com")).toBeInTheDocument();
  });

  it("signs out straight away when the cookie is refused", async () => {
    loggedInBefore();
    server({ "/api/auth/refresh/": [() => json(401, { detail: "You're not logged in." })] });

    renderAuth();
    await wait(0);

    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(hasSession()).toBe(false);
    await wait(60_000);
    expect(urls()).toEqual(["/api/auth/refresh/"]); // No retries.
  });

  it("gives up after about a minute but remembers the session for next time", async () => {
    loggedInBefore();
    server({ "/api/auth/refresh/": [() => json(503, null)] });

    renderAuth();
    await wait(0);
    await wait(2_000 + 4_000 + 8_000 + 15_000 + 30_000);

    expect(fetchMock).toHaveBeenCalledTimes(6);
    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(hasSession()).toBe(true);
  });
});

describe("logging in and out", () => {
  it("logs in with the access token only, and logging out tells the server", async () => {
    server({
      "/api/auth/login/": [() => json(200, { access: "fresh" })],
      "/api/users/me/": [() => json(200, me)],
      "/api/auth/logout/": [() => new Response(null, { status: 204 })],
    });
    renderAuth();

    await act(async () => screen.getByRole("button", { name: "Log in" }).click());
    await wait(0);
    expect(screen.getByText("signed-in as guest@example.com")).toBeInTheDocument();
    expect(hasSession()).toBe(true);

    await act(async () => screen.getByRole("button", { name: "Log out" }).click());
    await wait(0);

    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(hasSession()).toBe(false);
    expect(urls()).toEqual(["/api/auth/login/", "/api/users/me/", "/api/auth/logout/"]);
  });

  it("signs out when another tab logs out", async () => {
    loggedInBefore();
    server({ "/api/auth/refresh/": [() => json(200, { access: "fresh" })], "/api/users/me/": [() => json(200, me)] });
    renderAuth();
    await wait(0);
    expect(screen.getByText("signed-in as guest@example.com")).toBeInTheDocument();

    act(() => {
      localStorage.removeItem("keyhouse.session");
      window.dispatchEvent(new StorageEvent("storage", { key: "keyhouse.session", newValue: null }));
    });

    expect(screen.getByText("signed-out")).toBeInTheDocument();
  });
});
