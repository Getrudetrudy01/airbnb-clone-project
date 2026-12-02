import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

/** Render inside a fresh query client (no retries) and a router. */
export function renderWithClient(ui: ReactNode, route = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

type Handler = (url: URL, init: RequestInit) => unknown | Promise<unknown>;

export const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/**
 * A fake API: `routes` maps "METHOD /path/" to a handler returning a body (status 200) or a Response.
 * Every request is recorded, with its parsed JSON body.
 */
export function fakeApi(routes: Record<string, Handler>) {
  const calls: { method: string; path: string; params: URLSearchParams; body: unknown }[] = [];
  const fetchMock = vi.fn<(input: string, init?: RequestInit) => Promise<Response>>(async (input, init = {}) => {
    const url = new URL(input, "http://localhost");
    const method = init.method ?? "GET";
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path: url.pathname, params: url.searchParams, body });
    const handler = routes[`${method} ${url.pathname}`];
    if (!handler) return json(404, { detail: `No fake for ${method} ${url.pathname}` });
    const result = await handler(url, init);
    return result instanceof Response ? result : json(200, result);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

export const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });
