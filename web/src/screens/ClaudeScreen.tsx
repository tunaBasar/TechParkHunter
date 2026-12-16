import { Screen } from '@/ui';
import ClaudeConnect from '@/features/desktop/ClaudeConnect';
import ExtensionRow from '@/features/desktop/ExtensionRow';

export default function ClaudeScreen() {
  return (
    <Screen keyboard={false}>
      <ClaudeConnect />
      <ExtensionRow />
    </Screen>
  );
}
