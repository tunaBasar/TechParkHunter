import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from '@/theme';
import { api } from '@/api';
import { getItem, setItem } from '@/lib/storage';
import AssistantBubble from '../Bubble';
import { BubbleToggle } from '@/screens/Settings';
import { __resetAssistantStores, BUBBLE_KEYS, chat } from '../store';
import { bubbleBounds, bubbleHidden, defaultPos, isTap, jobFromRoute, parsePos, snap, TAB_BAR_H, toXY } from '../logic';

let mockPath = '/';
let mockParams: Record<string, string> = {};
let mockToken: string | null = 't';
const mockPush = jest.fn();
const mockPans: Record<string, any> = {};

jest.mock('expo-router', () => ({
  usePathname: () => mockPath,
  useGlobalSearchParams: () => mockParams,
  useLocalSearchParams: () => ({}),
  useRouter: () => ({ push: mockPush }),
}));
jest.mock('react-native-reanimated', () => {
  const { View } = require('react-native');
  const { useRef } = require('react');
  return {
    __esModule: true,
    default: { View },
    useSharedValue: (v: unknown) => useRef({ value: v }).current,
    useAnimatedStyle: (f: () => object) => f(),
    withSpring: (v: number) => v,
  };
});
jest.mock('react-native-gesture-handler', () => {
  const { View } = require('react-native');
  return {
    GestureHandlerRootView: View,
    GestureDetector: ({ children }: { children: unknown }) => children,
    usePanGesture: (cfg: any) => {
      mockPans[cfg.minDistance === 0 ? 'bubble' : 'sheet'] = cfg;
      return cfg;
    },
  };
});
jest.mock('@/lib/auth', () => ({ useAuth: () => ({ token: mockToken }) }));
jest.mock('@/lib/storage', () => ({ getItem: jest.fn(async () => null), setItem: jest.fn(async () => undefined) }));
jest.mock('@/lib/ai', () => ({ useAiName: () => 'Claude' }));
jest.mock('expo-haptics', () => ({ selectionAsync: jest.fn(() => Promise.resolve()), notificationAsync: jest.fn(() => Promise.resolve()), impactAsync: jest.fn(() => Promise.resolve()), NotificationFeedbackType: {}, ImpactFeedbackStyle: {} }));
jest.mock('expo-clipboard', () => ({ setStringAsync: jest.fn() }));
jest.mock('@/api', () => ({
  api: {
    assistant: { send: jest.fn(), threads: jest.fn(async () => []), thread: jest.fn(), remove: jest.fn() },
    jobs: { get: jest.fn() },
  },
}));

const get = getItem as jest.Mock;
const set = setItem as jest.Mock;
const jobs = api.jobs as unknown as Record<string, jest.Mock>;
const a = api.assistant as unknown as Record<string, jest.Mock>;

const ui = (node: React.ReactNode) => (
  <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 360, height: 640 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ThemeProvider>{node}</ThemeProvider>
    </QueryClientProvider>
  </SafeAreaProvider>
);

async function mount() {
  await render(ui(<AssistantBubble />));
  await act(async () => {
    fireEvent(screen.getByTestId('assistant-layer'), 'layout', { nativeEvent: { layout: { x: 0, y: 0, width: 360, height: 640 } } });
  });
}

const drag = async (dx: number, dy: number) => {
  const p = mockPans.bubble;
  await act(async () => {
    p.onBegin?.({});
    p.onUpdate?.({ translationX: dx, translationY: dy });
    p.onFinalize?.({ canceled: false });
  });
};

beforeEach(() => {
  jest.clearAllMocks();
  __resetAssistantStores();
  mockPath = '/';
  mockParams = {};
  mockToken = 't';
  get.mockResolvedValue(null);
  jobs.get.mockResolvedValue({ id: 'j7', title: 'Mobil Geliştirici', company: 'Örnek A.Ş.' });
});

describe('balon hesapları', () => {
  const b = bubbleBounds(360, 640, { top: 24, bottom: 16, left: 0, right: 0 }, true);
  it('güvenli alan ve sekme çubuğu dışarıda kalır', () => {
    expect(b.minY).toBe(24 + 12);
    expect(b.maxY).toBe(640 - (16 + TAB_BAR_H + 12) - 52);
    expect(b.maxX).toBe(360 - 12 - 52);
  });
  it('en yakın kenara yapışır ve dikeyde sınırlanır', () => {
    expect(snap(40, 200, b)).toEqual({ side: 'left', y: 200 });
    expect(snap(250, 9999, b)).toEqual({ side: 'right', y: b.maxY });
    expect(toXY({ side: 'left', y: -50 }, b)).toEqual({ x: b.minX, y: b.minY });
  });
  it('ilk konum sağ alt', () => {
    expect(toXY(defaultPos(b), b)).toEqual({ x: b.maxX, y: b.maxY });
  });
  it('6 px eşiği', () => {
    expect(isTap(3, 4)).toBe(true);
    expect(isTap(6, 0)).toBe(false);
  });
  it('bozuk kayıt yok sayılır', () => {
    expect(parsePos('{"side":"left","y":90}')).toEqual({ side: 'left', y: 90 });
    expect(parsePos('x')).toBeNull();
    expect(parsePos('{"side":"up","y":1}')).toBeNull();
  });
  it('gizlenme koşulları', () => {
    const base = { authed: true, enabled: true, keyboard: false, pathname: '/' };
    expect(bubbleHidden(base)).toBe(false);
    expect(bubbleHidden({ ...base, pathname: '/ilan/5' })).toBe(false);
    expect(bubbleHidden({ ...base, authed: false })).toBe(true);
    expect(bubbleHidden({ ...base, enabled: false })).toBe(true);
    expect(bubbleHidden({ ...base, keyboard: true })).toBe(true);
    for (const p of ['/giris', '/asistan', '/tarayici', '/web-giris/linkedin']) expect(bubbleHidden({ ...base, pathname: p })).toBe(true);
  });
  it('ilan rotasını tanır', () => {
    expect(jobFromRoute('/ilan/42', { id: '42' })).toBe('42');
    expect(jobFromRoute('/ilan/42', {})).toBe('42');
    expect(jobFromRoute('/basvurular', { id: '42' })).toBeNull();
  });
});

describe('AssistantBubble', () => {
  it('etiket ve rolüyle görünür, dokununca alt sayfa açılır', async () => {
    await mount();
    const b = await screen.findByLabelText('Asistan');
    expect(b.props.accessibilityRole).toBe('button');
    await drag(2, 3);
    expect(await screen.findByTestId('assistant-sheet')).toBeTruthy();
    expect(screen.getByText('Yeni sohbet')).toBeTruthy();
    expect(set).not.toHaveBeenCalledWith(BUBBLE_KEYS.pos, expect.anything());
  });

  it('sürükleme alt sayfayı açmaz, kenara yapışır ve konumu kaydeder', async () => {
    await mount();
    await screen.findByLabelText('Asistan');
    await drag(-250, -200);
    expect(screen.queryByTestId('assistant-sheet')).toBeNull();
    await waitFor(() => expect(set).toHaveBeenCalledWith(BUBBLE_KEYS.pos, expect.any(String)));
    const saved = JSON.parse(set.mock.calls.find((c) => c[0] === BUBBLE_KEYS.pos)![1]);
    expect(saved.side).toBe('left');
  });

  it('ilan detayında ilanı otomatik bağlar, çip kaldırılabilir, job_id gider', async () => {
    mockPath = '/ilan/j7';
    mockParams = { id: 'j7' };
    a.send.mockResolvedValue({ thread_id: 't1', message: { id: 1, role: 'assistant', text: 'Olur.', created_at: '' } });
    await mount();
    await screen.findByLabelText('Asistan');
    await drag(0, 0);
    expect(await screen.findByText('Mobil Geliştirici · Örnek A.Ş.')).toBeTruthy();
    await fireEvent.press(screen.getByText('Bu ilana başvurayım mı?'));
    await waitFor(() => expect(a.send).toHaveBeenCalledWith({ text: 'Bu ilana başvurayım mı?', thread_id: null, job_id: 'j7' }));
    await fireEvent.press(screen.getByText('Mobil Geliştirici · Örnek A.Ş.'));
    expect(chat.get().jobId).toBeNull();
  });

  it('tam ekran aynı sohbetle /asistan sayfasına geçer', async () => {
    await mount();
    await screen.findByLabelText('Asistan');
    await drag(0, 0);
    await fireEvent.press(await screen.findByLabelText('Tam ekran'));
    expect(mockPush).toHaveBeenCalledWith('/asistan');
    expect(screen.queryByTestId('assistant-sheet')).toBeNull();
  });

  it('aşağı çekince ve arka plana dokununca kapanır', async () => {
    await mount();
    await screen.findByLabelText('Asistan');
    await drag(0, 0);
    await act(async () => mockPans.sheet.onDeactivate({ translationY: 120 }));
    expect(screen.queryByTestId('assistant-sheet')).toBeNull();
    await drag(0, 0);
    await fireEvent.press(screen.getByTestId('assistant-sheet-backdrop', { includeHiddenElements: true }));
    expect(screen.queryByTestId('assistant-sheet')).toBeNull();
  });

  it('/asistan ve giriş sayfasında görünmez', async () => {
    mockPath = '/asistan';
    await mount();
    expect(screen.queryByLabelText('Asistan')).toBeNull();
  });

  it('girişsiz görünmez', async () => {
    mockToken = null;
    await render(ui(<AssistantBubble />));
    expect(screen.queryByLabelText('Asistan')).toBeNull();
  });

  it('ayar kapalıyken balon yok, ayar anahtarı kaydedilir', async () => {
    get.mockImplementation(async (k: string) => (k === BUBBLE_KEYS.enabled ? '0' : null));
    await render(ui(<><BubbleToggle /><AssistantBubble /></>));
    await waitFor(() => expect(screen.getByLabelText('Asistan balonu').props.value).toBe(false));
    expect(screen.queryByLabelText('Asistan')).toBeNull();
    await fireEvent(screen.getByLabelText('Asistan balonu'), 'valueChange', true);
    expect(set).toHaveBeenCalledWith(BUBBLE_KEYS.enabled, '1');
  });
});
