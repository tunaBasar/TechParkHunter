import { Keyboard, Platform } from 'react-native';
import { act, renderHook } from '@testing-library/react-native';
import { kbLayout, kbOverlap, MEASURE_TIMEOUT_MS, SCROLL_DELAY_MS, useKeyboardInset } from '../keyboardInset';

type Ev = { endCoordinates: { height: number; screenY: number } };
type Handler = (e?: Ev) => void;

describe('kbLayout', () => {
  it('klavye kapalıyken boşluk yok, panel görünür', () => {
    expect(kbLayout({ height: 0, overlap: null })).toEqual({ paddingBottom: 0, panelHidden: false });
  });
  it('ölçüm yoksa boşluk = klavye yüksekliği', () => {
    expect(kbLayout({ height: 312.4, overlap: null })).toEqual({ paddingBottom: 312, panelHidden: true });
  });
  it('çakışma ölçüldüyse boşluk = çakışma', () => {
    expect(kbLayout({ height: 300, overlap: 0 })).toEqual({ paddingBottom: 0, panelHidden: true });
  });
  it('kbOverlap', () => {
    expect(kbOverlap(1000, 700)).toBe(300);
    expect(kbOverlap(700, 700)).toBe(0);
  });
});

describe('useKeyboardInset', () => {
  const handlers: Record<string, Handler> = {};
  const origOS = Platform.OS;
  beforeEach(() => {
    jest.useFakeTimers();
    Object.defineProperty(Platform, 'OS', { value: 'android', configurable: true });
    jest.spyOn(Keyboard, 'addListener').mockImplementation(((ev: string, h: Handler) => {
      handlers[ev] = h;
      return { remove: jest.fn() };
    }) as never);
  });
  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
    Object.defineProperty(Platform, 'OS', { value: origOS, configurable: true });
  });

  const rootOf = (bottom: number | null) => ({
    current:
      bottom == null
        ? null
        : ({ measureInWindow: (cb: (x: number, y: number, w: number, h: number) => void) => cb(0, 0, 400, bottom) }),
  });
  const show = { endCoordinates: { height: 300, screenY: 700 } };

  it('pencere küçülmediyse boşluk = klavye yüksekliği, gecikmeli tek kaydırma, kapanınca eski hal', async () => {
    const scroll = jest.fn();
    const root = rootOf(1000);
    const { result } = await renderHook(() => kbLayout(useKeyboardInset(root, scroll)));
    expect(result.current).toEqual({ paddingBottom: 0, panelHidden: false });
    await act(async () => handlers.keyboardDidShow(show));
    expect(result.current).toEqual({ paddingBottom: 300, panelHidden: true });
    expect(scroll).not.toHaveBeenCalled();
    await act(async () => jest.advanceTimersByTime(SCROLL_DELAY_MS));
    expect(scroll).toHaveBeenCalledTimes(1);
    await act(async () => handlers.keyboardDidHide());
    expect(result.current).toEqual({ paddingBottom: 0, panelHidden: false });
    await act(async () => jest.advanceTimersByTime(1000));
    expect(scroll).toHaveBeenCalledTimes(1);
  });

  it('pencere zaten küçüldüyse boşluk 0, panel gizli', async () => {
    const root = rootOf(700);
    const { result } = await renderHook(() => kbLayout(useKeyboardInset(root)));
    await act(async () => handlers.keyboardDidShow(show));
    expect(result.current).toEqual({ paddingBottom: 0, panelHidden: true });
  });

  it('ölçüm yapılamazsa klavye yüksekliği', async () => {
    const root = rootOf(null);
    const { result } = await renderHook(() => kbLayout(useKeyboardInset(root)));
    await act(async () => handlers.keyboardDidShow(show));
    await act(async () => jest.advanceTimersByTime(MEASURE_TIMEOUT_MS));
    expect(result.current).toEqual({ paddingBottom: 300, panelHidden: true });
  });
});
