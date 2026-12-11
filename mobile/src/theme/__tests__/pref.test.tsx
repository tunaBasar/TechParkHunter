import { act, render, screen, waitFor } from '@testing-library/react-native';
import { Text } from 'react-native';
import * as RN from 'react-native';
import { ThemeProvider, useTheme } from '..';
import { getItem, setItem } from '@/lib/storage';

jest.mock('@/lib/storage', () => ({ getItem: jest.fn(), setItem: jest.fn() }));

let api: ReturnType<typeof useTheme>;
function Probe() { api = useTheme(); return <Text>{api.dark ? 'koyu' : 'acik'}</Text>; }

beforeEach(() => { jest.clearAllMocks(); (getItem as jest.Mock).mockResolvedValue(null); (setItem as jest.Mock).mockResolvedValue(undefined); });

test('varsayılan koyu, sistem açık olsa bile', async () => {
  jest.spyOn(RN, 'useColorScheme').mockReturnValue('light');
  await render(<ThemeProvider><Probe /></ThemeProvider>);
  expect(screen.getByText('koyu')).toBeTruthy();
});

test('tercih kaydedilir ve okunur', async () => {
  (getItem as jest.Mock).mockResolvedValue('light');
  await render(<ThemeProvider><Probe /></ThemeProvider>);
  await waitFor(() => expect(screen.getByText('acik')).toBeTruthy());
  await act(async () => api.setPref('dark'));
  expect(setItem).toHaveBeenCalledWith('tph_theme', 'dark');
  expect(screen.getByText('koyu')).toBeTruthy();
});

test('sistem modu sistem şemasını izler', async () => {
  jest.spyOn(RN, 'useColorScheme').mockReturnValue('light');
  (getItem as jest.Mock).mockResolvedValue('system');
  await render(<ThemeProvider><Probe /></ThemeProvider>);
  await waitFor(() => expect(screen.getByText('acik')).toBeTruthy());
});
