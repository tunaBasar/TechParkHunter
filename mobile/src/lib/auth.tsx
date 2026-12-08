import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { User as UserSchema, type User } from '@/api/schemas';
import { configure, onUnauthorized } from '@/api/client';
import { unregisterPushDevice } from '@/features/push/device';
import { DEFAULT_SERVER, getItem, KEYS, normalizeServer, setItem } from '@/lib/storage';

type AuthState = {
  ready: boolean;
  server: string;
  token: string | null;
  user: User | null;
  /** Kurulumdan yeni çıkıldı: sihirbaz gösterilir. */
  fresh: boolean;
  signIn: (server: string, token: string, user: User, opts?: { fresh?: boolean }) => Promise<void>;
  signOut: (opts?: { remote?: boolean }) => Promise<void>;
  setServer: (server: string) => Promise<void>;
  clearFresh: () => void;
};

const Ctx = createContext<AuthState | null>(null);

export function parseStoredUser(raw: string | null): User | null {
  if (!raw) return null;
  try {
    const r = UserSchema.safeParse(JSON.parse(raw));
    return r.success ? r.data : null;
  } catch {
    return null;
  }
}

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
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      const [s, t, u] = await Promise.all([getItem(KEYS.server), getItem(KEYS.token), getItem(KEYS.user)]);
      if (!alive) return;
      setUser(parseStoredUser(u));
      const srv = s || DEFAULT_SERVER;
      configure({ server: srv, token: t });
      setServerState(srv);
      setToken(t);
      setReady(true);
      if (t) {
        // Yönetici yetkisi ve ad sunucuda değişmiş olabilir; açılışta tazele.
        api.auth.me().then((me) => {
          if (!alive) return;
          setUser(me);
          void setItem(KEYS.user, JSON.stringify(me));
        }).catch(() => {});
      }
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
      await Promise.all([setItem(KEYS.token, null), setItem(KEYS.user, null)]);
      setToken(null);
      setUser(null);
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

  const signIn = useCallback(async (srv: string, t: string, u: User, opts?: { fresh?: boolean }) => {
    const s = normalizeServer(srv);
    configure({ server: s, token: t });
    await Promise.all([setItem(KEYS.server, s), setItem(KEYS.token, t), setItem(KEYS.user, JSON.stringify(u))]);
    setUser(u);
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
    () => ({ ready, server, token, user, fresh, signIn, signOut, setServer, clearFresh: () => setFresh(false) }),
    [ready, server, token, user, fresh, signIn, signOut, setServer],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
