import { render, screen } from '@testing-library/react-native';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { ThemeProvider } from '@/theme';
import { SkillChips } from '@/screens/JobDetail';

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }), useNavigation: () => ({ setOptions: jest.fn() }) }));
jest.mock('@/api', () => ({ api: {} }));

const wrap = async (m: string[], x: string[]) =>
  await render(
    <SafeAreaProvider initialMetrics={{ frame: { x: 0, y: 0, width: 360, height: 640 }, insets: { top: 0, left: 0, right: 0, bottom: 0 } }}>
      <ThemeProvider>
        <SkillChips matched={m} missing={x} />
      </ThemeProvider>
    </SafeAreaProvider>,
  );

describe('SkillChips', () => {
  it('eşleşen ve eksikleri ayırır', async () => {
    await wrap(['React', 'SQL'], ['Docker']);
    expect(screen.getByText('Beceriler')).toBeTruthy();
    expect(screen.getAllByTestId('skill-matched')).toHaveLength(2);
    expect(screen.getAllByTestId('skill-missing')).toHaveLength(1);
  });
  it('veri yoksa gizlenir', async () => {
    await wrap([], []);
    expect(screen.queryByText('Beceriler')).toBeNull();
  });
});
