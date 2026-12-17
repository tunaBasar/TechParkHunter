import { Screen } from '@/ui';
import ClaudeConnect from '@/features/desktop/ClaudeConnect';

export default function ClaudeScreen() {
  return (
    <Screen keyboard={false}>
      <ClaudeConnect />
    </Screen>
  );
}
