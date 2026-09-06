"use client";

/**
 * Authentication context.
 *
 * Two modes (mirrors the backend, DECISIONS.md ADR-001 / ADR-006):
 *  - `supabase`: real Supabase Auth session; the bearer token is the access token.
 *  - `dev`: a static owner token entered once and kept in localStorage.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { getSupabase, supabaseEnabled } from "@/lib/supabase";

const DEV_TOKEN_KEY = "aih_dev_token";

type AuthMode = "supabase" | "dev";

interface AuthState {
  mode: AuthMode;
  token: string | null;
  loading: boolean;
  signInWithPassword: (email: string, password: string) => Promise<void>;
  signInWithDevToken: (token: string) => void;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const mode: AuthMode = supabaseEnabled ? "supabase" : "dev";
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (mode === "dev") {
      setToken(window.localStorage.getItem(DEV_TOKEN_KEY));
      setLoading(false);
      return;
    }

    const supabase = getSupabase();
    if (!supabase) {
      setLoading(false);
      return;
    }

    supabase.auth.getSession().then(({ data }) => {
      setToken(data.session?.access_token ?? null);
      setLoading(false);
    });

    const { data: sub } = supabase.auth.onAuthStateChange((_event, session) => {
      setToken(session?.access_token ?? null);
    });
    return () => sub.subscription.unsubscribe();
  }, [mode]);

  const signInWithPassword = useCallback(async (email: string, password: string) => {
    const supabase = getSupabase();
    if (!supabase) throw new Error("Supabase Auth is not configured");
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    if (error) throw error;
  }, []);

  const signInWithDevToken = useCallback((value: string) => {
    window.localStorage.setItem(DEV_TOKEN_KEY, value);
    setToken(value);
  }, []);

  const signOut = useCallback(async () => {
    if (mode === "dev") {
      window.localStorage.removeItem(DEV_TOKEN_KEY);
      setToken(null);
      return;
    }
    await getSupabase()?.auth.signOut();
    setToken(null);
  }, [mode]);

  const value = useMemo<AuthState>(
    () => ({ mode, token, loading, signInWithPassword, signInWithDevToken, signOut }),
    [mode, token, loading, signInWithPassword, signInWithDevToken, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within <AuthProvider>");
  return ctx;
}
