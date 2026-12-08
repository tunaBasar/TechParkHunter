import { QueryClient, focusManager, onlineManager } from '@tanstack/react-query';
import { AppState, Platform } from 'react-native';
import { ApiError } from '@/api/client';

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        retry: (count, err) => {
          if (err instanceof ApiError && (err.kind === 'schema' || (err.status >= 400 && err.status < 500))) return false;
          return count < 2;
        },
      },
      mutations: { retry: false },
    },
  });
}

/** Uygulama öne gelince sorgular tazelenir (RN'de pencere odağı yok). */
export function bindAppFocus() {
  if (Platform.OS === 'web') return () => {};
  const sub = AppState.addEventListener('change', (s) => focusManager.setFocused(s === 'active'));
  onlineManager.setOnline(true);
  return () => sub.remove();
}
