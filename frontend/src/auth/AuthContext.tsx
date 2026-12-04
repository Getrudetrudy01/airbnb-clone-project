import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import {
  ApiError,
  api,
  handleSessionExpired,
  hasSession,
  refreshSession,
  setAccessToken,
  watchOtherTabs,
} from "../api/client";
import type { Role, User } from "../api/types";

type Status = "loading" | "signed-out" | "signed-in";

const RESTORE_RETRY_DELAYS_MS = [2_000, 4_000, 8_000, 15_000, 30_000];

interface RegisterInput {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
  role: Exclude<Role, "admin">;
}

interface AuthValue {
  user: User | null;
  status: Status;
  logIn: (email: string, password: string) => Promise<User>;
  register: (input: RegisterInput) => Promise<User>;
  logInAsDemo: (role: "guest" | "host" | "driver") => Promise<User>;
  logOut: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>(() => (hasSession() ? "loading" : "signed-out"));
  // Logging in waits for a logout still in flight, so its response can't remove the new cookie.
  const loggingOut = useRef<Promise<unknown>>(Promise.resolve());

  const loadMe = useCallback(async () => {
    const me = await api<User>("/api/users/me/");
    setUser(me);
    setStatus("signed-in");
    return me;
  }, []);

  /** Forget the session in this tab, without telling the server. */
  const signOutHere = useCallback(() => {
    setAccessToken(null);
    setUser(null);
    setStatus("signed-out");
    queryClient.clear();
  }, [queryClient]);

  const logOut = useCallback(() => {
    // Revoke the refresh token and remove its cookie. Signing out here doesn't wait for it.
    loggingOut.current = api("/api/auth/logout/", { method: "POST" }).catch(() => {});
    signOutHere();
  }, [signOutHere]);

  useEffect(() => watchOtherTabs(signOutHere), [signOutHere]);

  useEffect(() => {
    handleSessionExpired(signOutHere);
    if (!hasSession()) return;

    // The access token isn't kept across page loads, so get a new one with the refresh cookie.
    const restore = async () => {
      const result = await refreshSession();
      if (result === "ended") throw new ApiError(401, null);
      if (result === "unavailable") throw new ApiError(0, null);
      return loadMe();
    };

    // Only a rejected session signs people out. Any other failure usually means the server
    // is waking up (the free hosting plan sleeps when idle), so keep trying for about a minute.
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const attempt = (retry: number) => {
      restore().catch((error: unknown) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 401) {
          signOutHere();
        } else if (retry < RESTORE_RETRY_DELAYS_MS.length) {
          timer = setTimeout(() => attempt(retry + 1), RESTORE_RETRY_DELAYS_MS[retry]);
        } else {
          // Give up for now but keep the cookie, so reloading later restores the session.
          setStatus("signed-out");
        }
      });
    };
    attempt(0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [loadMe, signOutHere]);

  const logIn = useCallback(
    async (email: string, password: string) => {
      await loggingOut.current;
      const { access } = await api<{ access: string }>("/api/auth/login/", {
        method: "POST",
        body: { email, password },
      });
      setAccessToken(access);
      queryClient.clear();
      return loadMe();
    },
    [loadMe, queryClient],
  );

  const logInAsDemo = useCallback(
    async (role: "guest" | "host" | "driver") => {
      await loggingOut.current;
      const { access } = await api<{ access: string }>("/api/auth/demo/", {
        method: "POST",
        body: { role },
      });
      setAccessToken(access);
      queryClient.clear();
      return loadMe();
    },
    [loadMe, queryClient],
  );

  const register = useCallback(
    async (input: RegisterInput) => {
      await api("/api/auth/register/", { method: "POST", body: { ...input } });
      return logIn(input.email, input.password);
    },
    [logIn],
  );

  const value = useMemo(
    () => ({ user, status, logIn, register, logInAsDemo, logOut }),
    [user, status, logIn, register, logInAsDemo, logOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}
