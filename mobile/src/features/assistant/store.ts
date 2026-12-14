import { useSyncExternalStore } from 'react';
import type { AssistantMessage } from '@/api/schemas';
import { getItem, setItem } from '@/lib/storage';

/** Küçük ortak durum: sohbet sayfası ve alt sayfa aynı sohbeti paylaşır. */
function createStore<T>(init: T) {
  let state = init;
  const subs = new Set<() => void>();
  return {
    get: () => state,
    set(patch: Partial<T> | ((s: T) => Partial<T>)) {
      const p = typeof patch === 'function' ? patch(state) : patch;
      state = { ...state, ...p };
      subs.forEach((f) => f());
    },
    subscribe(f: () => void) {
      subs.add(f);
      return () => subs.delete(f);
    },
  };
}

export type Id = string | number;
export type ChatState = { threadId: Id | null; msgs: AssistantMessage[]; jobId: string | null; busy: boolean; reason: string };
const EMPTY: ChatState = { threadId: null, msgs: [], jobId: null, busy: false, reason: '' };

export const chat = createStore<ChatState>(EMPTY);
export const useChat = () => useSyncExternalStore(chat.subscribe, chat.get, chat.get);
export const resetChat = () => chat.set({ ...EMPTY, jobId: chat.get().jobId });

export const BUBBLE_KEYS = { enabled: 'tph_bubble', pos: 'tph_bubble_pos' } as const;

type Prefs = { enabled: boolean; loaded: boolean };
export const bubblePrefs = createStore<Prefs>({ enabled: true, loaded: false });
export const useBubblePrefs = () => useSyncExternalStore(bubblePrefs.subscribe, bubblePrefs.get, bubblePrefs.get);

export async function loadBubblePrefs() {
  const v = await getItem(BUBBLE_KEYS.enabled).catch(() => null);
  bubblePrefs.set({ enabled: v !== '0', loaded: true });
}

export async function setBubbleEnabled(on: boolean) {
  bubblePrefs.set({ enabled: on, loaded: true });
  await setItem(BUBBLE_KEYS.enabled, on ? '1' : '0').catch(() => {});
}

/** Testler için. */
export function __resetAssistantStores() {
  chat.set(EMPTY);
  bubblePrefs.set({ enabled: true, loaded: false });
}
