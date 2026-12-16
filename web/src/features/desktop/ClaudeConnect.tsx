import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { errMsg } from '@/lib/format';
import { useAction } from '@/lib/hooks';
import { Button, Card, ErrorBox, Loading, Notice, Txt } from '@/ui';

export const CLAUDE_TITLE = "Claude Desktop'a bağla";
export const RESTART_LINE = "Claude Desktop'u yeniden başlat.";

/** Claude Desktop yapılandırmasına yerel MCP girdisini ekler (önce yedek alır). Uzak bağlayıcı adresi yoktur. */
export default function ClaudeConnect() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ['claude-desktop'], queryFn: api.claudeDesktop.status, retry: false });
  const connect = useAction(() => api.claudeDesktop.connect(), {
    onSuccess: (r) => qc.setQueryData(['claude-desktop'], r),
  });
  const s = connect.data ?? status.data;
  return (
    <Card>
      <Txt variant="title">{CLAUDE_TITLE}</Txt>
      <Txt variant="small" muted>Claude Desktop bu bilgisayardaki uygulamaya bağlanır, ilanları ve paketleri buradan okur.</Txt>
      {status.isLoading ? <Loading rows={1} /> : null}
      {status.isError && !s ? <ErrorBox error={status.error} onRetry={() => status.refetch()} /> : null}
      {connect.isError ? <Notice kind="err">{errMsg(connect.error)}</Notice> : null}
      {s ? (
        <>
          <Notice kind={s.connected ? 'ok' : 'info'}>{s.connected ? 'Bağlı.' : 'Bağlı değil.'}</Notice>
          {s.config_path ? <Txt variant="tiny" muted selectable>{s.config_path}</Txt> : null}
          {s.backup_path ? <Txt variant="tiny" muted selectable>{`Yedek: ${s.backup_path}`}</Txt> : null}
          {s.message ? <Txt variant="small">{s.message}</Txt> : null}
        </>
      ) : null}
      {connect.isSuccess ? <Txt variant="small" weight="700">{RESTART_LINE}</Txt> : null}
      <Button
        small
        kind={s?.connected ? 'secondary' : 'primary'}
        icon="extension-puzzle-outline"
        title="Bağla"
        busy={connect.isPending}
        style={{ alignSelf: 'flex-start' }}
        onPress={() => connect.mutate(undefined)}
      />
    </Card>
  );
}
