import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { configure, onUnauthorized } from '@/api/client';
import { unregisterPushDevice } from '@/features/push/device';
import { DEFAULT_SERVER, getItem, KEYS, normalizeServer, setItem } from '@/lib/storage';

type AuthState = {
  ready: boolean;
  server: string;
  token: string | null;
  /** Kurulumdan yeni çıkıldı: sihirbaz gösterilir. */
  fresh: boolean;
  signIn: (server: string, token: string, opts?: { fresh?: boolean }) => Promise<void>;
  signOut: (opts?: { remote?: boolean }) => Promise<void>;
  setServer: (server: string) => Promise<void>;
  clearFresh: () => void;
};

const Ctx = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error('AuthProvider eksik');
  return v;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [ready, setReady] = useState(false);
  const [server, setServerState] = useState(DEFAULT_SERVER);
  const [token, setToken] = useState<string | null>(null);
  const [fresh, setFresh] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      const [s, t] = await Promise.all([getItem(KEYS.server), getItem(KEYS.token)]);
      if (!alive) return;
      const srv = s || DEFAULT_SERVER;
      configure({ server: srv, token: t });
      setServerState(srv);
      setToken(t);
      setReady(true);
    })().catch(() => setReady(true));
    return () => {
      alive = false;
    };
  }, []);

  const signOut = useCallback(
    async ({ remote = false } = {}) => {
      if (remote) {
        await unregisterPushDevice().catch(() => {});
        await api.auth.logout().catch(() => {});
      }
      configure({ token: null });
      await setItem(KEYS.token, null);
      setToken(null);
      qc.clear();
    },
    [qc],
  );

  // 401 gelince oturumu kapat; kök layout girişe yönlendirir.
  useEffect(() => {
    onUnauthorized(() => {
      void signOut();
    });
    return () => onUnauthorized(null);
  }, [signOut]);

  const signIn = useCallback(async (srv: string, t: string, opts?: { fresh?: boolean }) => {
    const s = normalizeServer(srv);
    configure({ server: s, token: t });
    await Promise.all([setItem(KEYS.server, s), setItem(KEYS.token, t)]);
    setServerState(s);
    setFresh(!!opts?.fresh);
    setToken(t);
  }, []);

  const setServer = useCallback(async (srv: string) => {
    const s = normalizeServer(srv);
    configure({ server: s });
    await setItem(KEYS.server, s);
    setServerState(s);
  }, []);

  const value = useMemo<AuthState>(
    () => ({ ready, server, token, fresh, signIn, signOut, setServer, clearFresh: () => setFresh(false) }),
    [ready, server, token, fresh, signIn, signOut, setServer],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
