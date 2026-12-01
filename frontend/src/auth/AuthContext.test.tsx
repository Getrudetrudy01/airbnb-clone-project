import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { getTokens, setTokens } from "../api/client";
import { AuthProvider, useAuth } from "./AuthContext";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const me = { id: 1, email: "guest@example.com", first_name: "Ada", last_name: "Okafor", role: "guest", is_demo: false };

let fetchMock: Mock<(url: string, init: RequestInit) => Promise<Response>>;

beforeEach(() => {
  vi.useFakeTimers();
  fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Probe() {
  const { status, user } = useAuth();
  return (
    <p>
      {status}
      {user && ` as ${user.email}`}
    </p>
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
  it("starts signed out when there are no saved tokens", () => {
    renderAuth();

    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("keeps retrying while the server wakes up, then signs in", async () => {
    setTokens({ access: "a", refresh: "r" });
    fetchMock
      .mockResolvedValueOnce(json(502, null))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(json(200, me));

    renderAuth();
    expect(screen.getByText("loading")).toBeInTheDocument();

    await wait(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await wait(2_000); // first retry
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByText("loading")).toBeInTheDocument();
    await wait(4_000); // second retry succeeds

    expect(screen.getByText("signed-in as guest@example.com")).toBeInTheDocument();
    expect(getTokens()).toEqual({ access: "a", refresh: "r" });
  });

  it("signs out straight away when the session is rejected", async () => {
    setTokens({ access: "a", refresh: "r" });
    fetchMock.mockImplementation(async () => json(401, { detail: "Token is invalid or expired" }));

    renderAuth();
    await wait(0);

    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(getTokens()).toBeNull();
    // The me request and one refresh attempt; no retries.
    expect(fetchMock.mock.calls.map((call) => call[0])).toEqual(["/api/users/me/", "/api/auth/refresh/"]);
    await wait(60_000);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("gives up after about a minute but keeps the tokens for next time", async () => {
    setTokens({ access: "a", refresh: "r" });
    fetchMock.mockImplementation(async () => json(503, null));

    renderAuth();
    await wait(0);
    await wait(2_000 + 4_000 + 8_000 + 15_000 + 30_000);

    expect(fetchMock).toHaveBeenCalledTimes(6);
    expect(screen.getByText("signed-out")).toBeInTheDocument();
    expect(getTokens()).toEqual({ access: "a", refresh: "r" });
  });
});
