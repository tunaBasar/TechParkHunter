/**
 * Canlı oturum WebSocket bağlantısı: kareler, durum, yeniden bağlanma (üstel bekleme),
 * uygulama arka plana gidince kapatma / öne gelince yeniden bağlanma.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';
import { liveSocketUrl } from '@/api/client';
import { backoffMs, closeInfo, decodeText, encode, TERMINAL, type ClientMsg, type LiveState } from './protocol';

export type Conn = 'connecting' | 'open' | 'retrying' | 'paused' | 'ended';
/**
 * Kare: Blob (yerelde BlobModule tutar, JS'e yalnızca tanıtıcı gelir). `arraybuffer` kipinde RN
 * her kareyi JS'te base64'ten çözüyordu; hızlı akışta JS iş parçacığı kilitlenip dokunmalar
 * saniyelerce gecikiyordu (APK 1.0.0 hatası). Dinleyici Blob'u kapatmaktan (close) sorumludur.
 */
export type FrameListener = (data: Blob) => void;
const isBlob = (d: unknown): d is Blob => typeof d === 'object' && d !== null && typeof (d as Blob).size === 'number' && typeof (d as Blob).slice === 'function';

/**
 * Sunucu yetkisizde 4401, oturum yoksa 4404 ile kapatır (yeniden denenmez). Hiç açılamayan
 * bağlantı (1006: ağ, proxy) sonrası `probe` ile HTTP'den oturum/yetki yoklanır.
 */
export type Probe = () => Promise<'ok' | 'gone' | 'auth'>;

/** Yerel Blob belleğini bırakır (web'de close yoktur, çöp toplayıcı halleder). */
export function closeBlob(b: Blob | null | undefined) {
  try {
    (b as Blob & { close?: () => void })?.close?.();
  } catch {
    // zaten kapalı
  }
}

export function useLiveSocket(sessionId: string, enabled: boolean, probe?: Probe) {
  const [conn, setConn] = useState<Conn>('connecting');
  const [live, setLive] = useState<LiveState | null>(null);
  const [note, setNote] = useState('');
  /** Son kalıcı kapanış kodu (4401: giriş gerekli, 4404: oturum yok). */
  const [endCode, setEndCode] = useState<number | null>(null);
  const ws = useRef<WebSocket | null>(null);
  const frameListeners = useRef(new Set<FrameListener>());
  const attempt = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const ended = useRef(false);
  const fg = useRef(AppState.currentState === 'active' || AppState.currentState == null);
  const probeRef = useRef(probe);
  probeRef.current = probe;

  const clearTimer = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  };

  const drop = useCallback(() => {
    const s = ws.current;
    ws.current = null;
    if (s) {
      s.onopen = s.onclose = s.onerror = s.onmessage = null;
      try {
        s.close();
      } catch {
        // zaten kapalı
      }
    }
  }, []);

  const connect = useCallback(() => {
    clearTimer();
    drop();
    if (ended.current || !fg.current) return;
    setConn(attempt.current ? 'retrying' : 'connecting');
    let sock: WebSocket;
    try {
      sock = new WebSocket(liveSocketUrl(sessionId));
    } catch {
      setNote('Canlı görünüme bağlanılamadı.');
      return;
    }
    sock.binaryType = 'blob';
    ws.current = sock;
    let opened = false;
    sock.onopen = () => {
      opened = true;
      attempt.current = 0;
      setConn('open');
      setNote('');
    };
    sock.onmessage = (ev: WebSocketMessageEvent) => {
      const d: unknown = ev.data;
      if (typeof d === 'string') {
        const m = decodeText(d);
        if (!m) return;
        setLive(m);
        if (TERMINAL.has(m.state)) ended.current = true;
        return;
      }
      if (!isBlob(d)) return;
      if (frameListeners.current.size === 0) closeBlob(d);
      else frameListeners.current.forEach((f) => f(d));
    };
    sock.onclose = (ev: WebSocketCloseEvent) => {
      if (ws.current !== sock) return;
      ws.current = null;
      const info = closeInfo(ev.code ?? 1006);
      const finish = (text: string, code: number) => {
        ended.current = true;
        setEndCode(code);
        setConn('ended');
        setNote(text);
      };
      if (ended.current || !info.retry) {
        finish(info.text, ev.code ?? 1000);
        return;
      }
      if (!fg.current) {
        setConn('paused');
        return;
      }
      const wait = backoffMs(attempt.current++);
      setConn('retrying');
      setNote(`${info.text} (${Math.ceil(wait / 1000)} sn)`);
      const schedule = () => {
        if (!ended.current && fg.current) timer.current = setTimeout(connect, wait);
      };
      const p = probeRef.current;
      if (opened || !p) {
        schedule();
        return;
      }
      p()
        .then((r) => {
          if (r === 'gone') finish(closeInfo(4404).text, 4404);
          else if (r === 'auth') finish(closeInfo(4401).text, 4401);
          else schedule();
        })
        .catch(schedule);
    };
    sock.onerror = () => {
      // onclose ardından gelir; yeniden deneme orada.
    };
  }, [sessionId, drop]);

  useEffect(() => {
    if (!enabled) return;
    ended.current = false;
    attempt.current = 0;
    connect();
    const sub = AppState.addEventListener('change', (st) => {
      const active = st === 'active';
      if (active === fg.current) return;
      fg.current = active;
      if (!active) {
        clearTimer();
        drop();
        if (!ended.current) setConn('paused');
      } else if (!ended.current) {
        attempt.current = 0;
        connect();
      }
    });
    return () => {
      sub.remove();
      clearTimer();
      drop();
    };
  }, [enabled, connect, drop]);

  const send = useCallback((msg: ClientMsg): boolean => {
    const s = ws.current;
    const raw = encode(msg);
    if (!raw || !s || s.readyState !== 1) return false;
    s.send(raw);
    return true;
  }, []);

  const onFrame = useCallback((f: FrameListener) => {
    frameListeners.current.add(f);
    return () => {
      frameListeners.current.delete(f);
    };
  }, []);

  const end = useCallback(() => {
    ended.current = true;
    clearTimer();
    drop();
    setConn('ended');
  }, [drop]);

  return { conn, live, note, endCode, send, onFrame, end, reconnect: connect };
}
