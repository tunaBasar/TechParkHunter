import { Ionicons } from '@expo/vector-icons';
import * as Haptics from 'expo-haptics';
import { memo, type ComponentProps, type ReactNode } from 'react';
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch as RNSwitch,
  Text,
  TextInput,
  View,
  type StyleProp,
  type TextInputProps,
  type TextStyle,
  type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { family, font, radius, scoreBand, space, useTheme, type Colors, type Weight } from '@/theme';
import { READABLE } from '@/lib/layout';

export type IconName = ComponentProps<typeof Ionicons>['name'];

export const tap = () => {
  if (Platform.OS !== 'web') Haptics.selectionAsync().catch(() => {});
};
export const success = () => {
  if (Platform.OS !== 'web') Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
};

// --- metin --------------------------------------------------------------------
type TxtProps = {
  children?: ReactNode;
  variant?: 'h1' | 'h2' | 'title' | 'body' | 'small' | 'tiny';
  muted?: boolean;
  color?: keyof Colors;
  weight?: Weight;
  tabular?: boolean;
  style?: StyleProp<TextStyle>;
  numberOfLines?: number;
  selectable?: boolean;
  accessibilityRole?: 'header' | 'text' | 'alert';
};
const LINE: Record<keyof typeof font, number> = { tiny: 16, small: 20, body: 24, title: 23, h2: 28, h1: 36 };
const TRACK: Partial<Record<keyof typeof font, number>> = { h1: -0.8, h2: -0.4 };
export function Txt({ children, variant = 'body', muted, color, weight, tabular, style, ...rest }: TxtProps) {
  const { c } = useTheme();
  const size = font[variant];
  const isHead = variant === 'h1' || variant === 'h2' || variant === 'title';
  const w: Weight = weight ?? (isHead ? '600' : '400');
  return (
    <Text
      {...rest}
      accessibilityRole={rest.accessibilityRole ?? (variant === 'h1' || variant === 'h2' ? 'header' : undefined)}
      style={[
        {
          fontSize: size,
          lineHeight: LINE[variant],
          letterSpacing: TRACK[variant] ?? 0,
          color: color ? c[color] : muted ? c.muted : c.text,
          fontFamily: family[w],
          fontVariant: tabular ? ['tabular-nums'] : undefined,
        },
        style,
      ]}
    >
      {children}
    </Text>
  );
}

// --- düğme --------------------------------------------------------------------
type BtnProps = {
  title: string;
  onPress?: () => void;
  kind?: 'primary' | 'secondary' | 'danger' | 'ghost';
  icon?: IconName;
  busy?: boolean;
  disabled?: boolean;
  small?: boolean;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
  testID?: string;
};
export function Button({ title, onPress, kind = 'secondary', icon, busy, disabled, small, style, accessibilityLabel, testID }: BtnProps) {
  const { c } = useTheme();
  const bg = { primary: c.primary, secondary: 'transparent', danger: 'transparent', ghost: 'transparent' }[kind];
  const fg = { primary: c.onPrimary, secondary: c.text, danger: c.danger, ghost: c.primary }[kind];
  const bd = { primary: c.primary, secondary: c.border, danger: c.border, ghost: 'transparent' }[kind];
  const off = disabled || busy;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled: !!off, busy: !!busy }}
      disabled={off}
      onPress={() => {
        tap();
        onPress?.();
      }}
      style={({ pressed }) => [
        styles.btn,
        small && styles.btnSmall,
        kind === 'ghost' && styles.btnGhost,
        { backgroundColor: pressed && kind !== 'primary' ? c.surface2 : bg, borderColor: bd, opacity: off ? 0.5 : pressed && kind === 'primary' ? 0.85 : 1 },
        style,
      ]}
    >
      {busy ? <ActivityIndicator size="small" color={fg} /> : icon ? <Ionicons name={icon} size={small ? 16 : 18} color={fg} /> : null}
      <Text style={[styles.btnText, small && { fontSize: font.small }, { color: fg }]} numberOfLines={1}>
        {title}
      </Text>
    </Pressable>
  );
}

export function IconButton({ icon, label, onPress, color, disabled, busy }: { icon: IconName; label: string; onPress: () => void; color?: keyof Colors; disabled?: boolean; busy?: boolean }) {
  const { c } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={disabled || busy}
      hitSlop={6}
      onPress={() => {
        tap();
        onPress();
      }}
      style={({ pressed }) => [styles.iconBtn, { opacity: disabled ? 0.4 : pressed ? 0.6 : 1 }]}
    >
      {busy ? <ActivityIndicator color={c.primary} /> : <Ionicons name={icon} size={22} color={c[color ?? 'text']} />}
    </Pressable>
  );
}

// --- yerleşim -----------------------------------------------------------------
export function Card({ children, style, onPress, accessibilityLabel }: { children: ReactNode; style?: StyleProp<ViewStyle>; onPress?: () => void; accessibilityLabel?: string }) {
  const { c } = useTheme();
  const base = [styles.card, { borderColor: c.border }, style];
  // Kart yalnız gerçekten ayrı bir nesneyi taşır; ekran bölümleri için Section kullanılır.
  if (!onPress) return <View style={base}>{children}</View>;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={accessibilityLabel} onPress={onPress} style={({ pressed }) => [base, pressed && { backgroundColor: c.surface2 }]}>
      {children}
    </Pressable>
  );
}

export const Row = ({ children, style, gap = space.sm }: { children: ReactNode; style?: StyleProp<ViewStyle>; gap?: number }) => (
  <View style={[{ flexDirection: 'row', alignItems: 'center', gap }, style]}>{children}</View>
);
export const Stack = ({ children, style, gap = space.md }: { children: ReactNode; style?: StyleProp<ViewStyle>; gap?: number }) => (
  <View style={[{ gap }, style]}>{children}</View>
);

/** Kaydırılabilir ekran gövdesi (kısa içerikli ekranlar için; uzun listeler FlatList kullanır). */
export function Screen({ children, refresh, footer, keyboard = true }: { children: ReactNode; refresh?: ReactNode; footer?: ReactNode; keyboard?: boolean }) {
  const { c } = useTheme();
  const body = (
    <ScrollView
      style={{ flex: 1, backgroundColor: c.bg }}
      contentContainerStyle={styles.screen}
      keyboardShouldPersistTaps="handled"
      refreshControl={refresh as never}
    >
      {children}
    </ScrollView>
  );
  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      {keyboard ? (
        <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
          {body}
        </KeyboardAvoidingView>
      ) : (
        body
      )}
      {footer ? <BottomBar>{footer}</BottomBar> : null}
    </View>
  );
}

export function BottomBar({ children }: { children: ReactNode }) {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View style={[styles.bottomBar, { backgroundColor: c.bg, borderColor: c.border, paddingBottom: Math.max(insets.bottom, space.md) }]}>
      {children}
    </View>
  );
}

export const SectionTitle = ({ children, right }: { children: ReactNode; right?: ReactNode }) => (
  <Row style={{ marginTop: space.lg }}>
    <Txt variant="small" weight="600" muted style={{ flex: 1 }} accessibilityRole="header">
      {children}
    </Txt>
    {right}
  </Row>
);

/** Ekran bölümü: küçük başlık, ince çizgi, içerik. Kutuya sarmadan hiyerarşi kurar. */
export function Section({ title, right, children, style }: { title?: string; right?: ReactNode; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const { c } = useTheme();
  return (
    <View style={[{ gap: space.sm, paddingTop: space.xl, marginTop: space.sm, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: c.border }, style]}>
      {title || right ? (
        <Row>
          {title ? (
            <Txt variant="small" weight="600" muted style={{ flex: 1 }} accessibilityRole="header">
              {title}
            </Txt>
          ) : (
            <View style={{ flex: 1 }} />
          )}
          {right}
        </Row>
      ) : null}
      {children}
    </View>
  );
}

/** Puan: sabit genişlikte rakam ve altında bant adı. Renk yalnız bandı söyler. */
const BAND_LABEL = { apply: 'uygun', maybe: 'belki', skip: 'zayıf' } as const;
/** `bare`: bant adı yazılmaz (yanında karar zaten yazıyorsa). */
export const Score = memo(function Score({ score, size = 'md', label = 'Uygunluk puanı', bare }: { score: number | null | undefined; size?: 'md' | 'lg'; label?: string; bare?: boolean }) {
  const { c } = useTheme();
  if (score == null)
    return (
      <View style={[styles.scoreBox, size === 'lg' && styles.scoreBoxLg]} accessible accessibilityLabel="Değerlendirilmedi">
        <Text style={{ fontFamily: family['500'], fontSize: size === 'lg' ? 28 : 20, color: c.faint }}>–</Text>
        <Text style={{ fontFamily: family['400'], fontSize: 11, color: c.faint }}>yok</Text>
      </View>
    );
  const band = scoreBand(score);
  return (
    <View style={[styles.scoreBox, size === 'lg' && styles.scoreBoxLg]} accessible accessibilityLabel={`${label} ${score}, ${BAND_LABEL[band]}`}>
      <Text style={{ fontFamily: family['600'], fontSize: size === 'lg' ? 34 : 22, lineHeight: size === 'lg' ? 38 : 26, color: c[band], fontVariant: ['tabular-nums'] }}>{score}</Text>
      {bare ? null : <Text style={{ fontFamily: family['500'], fontSize: 11, lineHeight: 14, color: c[band] }}>{BAND_LABEL[band]}</Text>}
    </View>
  );
});

/** Başvuru aşaması renk noktası ve adı. */
export type StageKey = 'applied' | 'replied' | 'interview' | 'offer' | 'rejected' | 'withdrawn';
export const STAGES: { key: StageKey; label: string; color: keyof Colors }[] = [
  { key: 'applied', label: 'Başvuruldu', color: 'stageApplied' },
  { key: 'replied', label: 'Yanıt geldi', color: 'stageReplied' },
  { key: 'interview', label: 'Mülakat', color: 'stageInterview' },
  { key: 'offer', label: 'Teklif', color: 'stageOffer' },
  { key: 'rejected', label: 'Ret', color: 'stageRejected' },
  { key: 'withdrawn', label: 'Geri çekildi', color: 'stageWithdrawn' },
];
export function StageMark({ stage, compact }: { stage: StageKey; compact?: boolean }) {
  const { c } = useTheme();
  const s = STAGES.find((x) => x.key === stage) ?? STAGES[0];
  return (
    <Row gap={6}>
      <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: c[s.color] }} />
      {compact ? null : <Text style={{ fontFamily: family['500'], fontSize: font.small, color: c.text }}>{s.label}</Text>}
    </Row>
  );
}

// --- rozetler -------------------------------------------------------------------
export type Tone = 'apply' | 'maybe' | 'skip' | 'danger' | 'info' | 'primary';
export function Pill({ label, tone = 'skip' }: { label: string; tone?: Tone }) {
  const { c } = useTheme();
  const map: Record<Tone, [string, string]> = {
    apply: [c.applyBg, c.apply],
    maybe: [c.maybeBg, c.maybe],
    skip: [c.skipBg, c.skip],
    danger: [c.dangerBg, c.danger],
    info: [c.infoBg, c.info],
    primary: [c.primarySoft, c.onPrimarySoft],
  };
  const [bg, fg] = map[tone];
  return (
    <View style={[styles.pill, { backgroundColor: bg }]}>
      <Text style={{ color: fg, fontSize: font.tiny, fontFamily: family['500'] }} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

const DECISION: Record<string, [string, Tone]> = { apply: ['Uygun', 'apply'], maybe: ['Belki', 'maybe'], skip: ['Zayıf', 'skip'] };
export function DecisionPill({ decision }: { decision: string | null | undefined }) {
  if (!decision || !DECISION[decision]) return <Pill label="Değerlendirilmedi" tone="skip" />;
  const [l, t] = DECISION[decision];
  return <Pill label={l} tone={t} />;
}

export const ScoreBadge = ({ score, label }: { score: number; label?: string }) => <Score score={score} label={label} />;

export function Chip({ label, selected, onPress, icon }: { label: string; selected?: boolean; onPress: () => void; icon?: IconName }) {
  const { c } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected: !!selected }}
      onPress={() => {
        tap();
        onPress();
      }}
      style={[styles.chip, { backgroundColor: selected ? c.primary : c.surface, borderColor: selected ? c.primary : c.border }]}
    >
      {icon ? <Ionicons name={icon} size={15} color={selected ? c.onPrimary : c.muted} /> : null}
      <Text style={{ color: selected ? c.onPrimary : c.text, fontFamily: family['500'], fontSize: font.small }}>{label}</Text>
    </Pressable>
  );
}

// --- bildirim kutuları -------------------------------------------------------
export function Notice({ children, kind = 'info', icon, action }: { children: ReactNode; kind?: 'info' | 'warn' | 'err' | 'ok'; icon?: IconName; action?: ReactNode }) {
  const { c } = useTheme();
  const [bg, fg, ic] = {
    info: [c.primarySoft, c.onPrimarySoft, 'information-circle'],
    warn: [c.maybeBg, c.maybe, 'warning'],
    err: [c.dangerBg, c.danger, 'alert-circle'],
    ok: [c.applyBg, c.apply, 'checkmark-circle'],
  }[kind] as [string, string, IconName];
  return (
    <View accessibilityRole={kind === 'err' ? 'alert' : undefined} style={[styles.notice, { backgroundColor: bg }]}>
      <Ionicons name={icon ?? ic} size={18} color={fg} style={{ marginTop: 1 }} />
      <View style={{ flex: 1, gap: space.sm }}>
        {typeof children === 'string' ? <Text style={{ color: c.text, fontSize: font.small, lineHeight: 20, fontFamily: family['400'] }}>{children}</Text> : children}
        {action}
      </View>
    </View>
  );
}

export function Empty({ icon, title, children, action }: { icon: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={styles.empty}>
      <Ionicons name={icon} size={22} color={c.faint} />
      <Txt variant="title">{title}</Txt>
      {children ? (
        <Txt muted variant="small">
          {children}
        </Txt>
      ) : null}
      {action}
    </View>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  const { c } = useTheme();
  return (
    <View accessibilityLabel="Yükleniyor" accessibilityRole="progressbar" style={{ gap: space.md }}>
      {Array.from({ length: rows }).map((_, i) => (
        <View key={i} style={[styles.skeleton, { backgroundColor: c.surface2 }]} />
      ))}
    </View>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : 'Bir şeyler ters gitti.';
  return <Notice kind="err" action={onRetry ? <Button small title="Tekrar dene" icon="refresh" onPress={onRetry} /> : null}>{msg}</Notice>;
}

// --- form ----------------------------------------------------------------------
export function Field({ label, hint, error, ...input }: TextInputProps & { label: string; hint?: string; error?: string }) {
  const { c } = useTheme();
  return (
    <View style={{ gap: space.xs }}>
      <Text style={{ color: c.muted, fontFamily: family['500'], fontSize: font.small }}>{label}</Text>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={c.muted}
        {...input}
        style={[
          styles.input,
          input.multiline && styles.textarea,
          { color: c.text, backgroundColor: c.surface, borderColor: error ? c.danger : c.border, fontFamily: family['400'] },
          input.style,
        ]}
      />
      {error ? <Text style={{ color: c.danger, fontSize: font.small, fontFamily: family['400'] }} accessibilityRole="alert">{error}</Text> : null}
      {hint ? <Text style={{ color: c.muted, fontSize: font.tiny, lineHeight: 17, fontFamily: family['400'] }}>{hint}</Text> : null}
    </View>
  );
}

export function Toggle({ value, onChange, label, disabled }: { value: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  const { c } = useTheme();
  return (
    <RNSwitch
      accessibilityLabel={label}
      accessibilityRole="switch"
      value={value}
      disabled={disabled}
      onValueChange={(v) => {
        tap();
        onChange(v);
      }}
      trackColor={{ true: c.primary, false: c.border }}
      thumbColor={Platform.OS === 'android' ? (value ? c.primarySoft : c.surface) : undefined}
    />
  );
}

export function Checkbox({ checked, onChange, label }: { checked: boolean; onChange: () => void; label: string }) {
  const { c } = useTheme();
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      accessibilityLabel={label}
      hitSlop={10}
      onPress={() => {
        tap();
        onChange();
      }}
      style={[styles.checkbox, { borderColor: checked ? c.primary : c.border, backgroundColor: checked ? c.primary : c.surface }]}
    >
      {checked ? <Ionicons name="checkmark" size={18} color={c.onPrimary} /> : null}
    </Pressable>
  );
}

/** Liste satırı: ikon + başlık + alt satır + sağ öğe; dokunulabilir. */
export function ListRow({ icon, title, subtitle, right, onPress, chevron }: { icon?: IconName; title: string; subtitle?: string; right?: ReactNode; onPress?: () => void; chevron?: boolean }) {
  const { c } = useTheme();
  const inner = (
    <>
      {icon ? <Ionicons name={icon} size={20} color={c.muted} /> : null}
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: c.text, fontSize: font.body, fontFamily: family['500'] }} numberOfLines={2}>
          {title}
        </Text>
        {subtitle ? (
          <Text style={{ color: c.muted, fontSize: font.small, fontFamily: family['400'] }} numberOfLines={2}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right}
      {chevron ? <Ionicons name="chevron-forward" size={18} color={c.faint} /> : null}
    </>
  );
  if (!onPress) return <View style={[styles.listRow, { borderColor: c.border }]}>{inner}</View>;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={title}
      onPress={() => {
        tap();
        onPress();
      }}
      style={({ pressed }) => [styles.listRow, { borderColor: c.border }, pressed && { backgroundColor: c.surface2 }]}
    >
      {inner}
    </Pressable>
  );
}

// --- alt sayfa (bottom sheet) ------------------------------------------------------
export function Sheet({ visible, title, onClose, children }: { visible: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose} statusBarTranslucent>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : 'height'} style={{ flex: 1 }}>
        <Pressable accessibilityLabel="Kapat" style={[StyleSheet.absoluteFill, { backgroundColor: c.overlay }]} onPress={onClose} />
        <View style={{ flex: 1 }} pointerEvents="box-none" />
        <View
          accessibilityViewIsModal
          style={[styles.sheet, { backgroundColor: c.surface, paddingBottom: Math.max(insets.bottom, space.lg) }]}
        >
          <View style={[styles.grabber, { backgroundColor: c.border }]} />
          <Row style={{ marginBottom: space.md }}>
            <Txt variant="title" style={{ flex: 1 }}>
              {title}
            </Txt>
            <IconButton icon="close" label="Kapat" onPress={onClose} />
          </Row>
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: space.md, paddingBottom: space.sm }}>
            {children}
          </ScrollView>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

export function ConfirmSheet({ visible, title, text, confirmLabel, onConfirm, onClose, busy, danger }: { visible: boolean; title: string; text: string; confirmLabel: string; onConfirm: () => void; onClose: () => void; busy?: boolean; danger?: boolean }) {
  return (
    <Sheet visible={visible} title={title} onClose={onClose}>
      <Txt>{text}</Txt>
      <Button title={confirmLabel} kind={danger ? 'danger' : 'primary'} busy={busy} onPress={onConfirm} />
      <Button title="Vazgeç" kind="ghost" onPress={onClose} />
    </Sheet>
  );
}

const styles = StyleSheet.create({
  btn: {
    minHeight: 50,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    borderWidth: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
  },
  btnSmall: { minHeight: 40, paddingHorizontal: space.md },
  btnGhost: { paddingHorizontal: space.sm },
  btnText: { fontSize: font.body, fontFamily: family['600'], flexShrink: 1 },
  iconBtn: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 22 },
  card: { borderTopWidth: StyleSheet.hairlineWidth, paddingVertical: space.xl, gap: space.md },
  screen: { paddingHorizontal: space.xl, paddingTop: space.lg, gap: space.lg, paddingBottom: 140, width: '100%', maxWidth: READABLE, alignSelf: 'center' },
  bottomBar: { width: '100%', maxWidth: READABLE, alignSelf: 'center', flexDirection: 'row', gap: space.sm, paddingHorizontal: space.lg, paddingTop: space.md, borderTopWidth: StyleSheet.hairlineWidth },
  pill: { paddingHorizontal: 7, paddingVertical: 2, borderRadius: 4, alignSelf: 'flex-start' },
  scoreBox: { width: 48, alignItems: 'center' },
  scoreBoxLg: { width: 64 },
  chip: { minHeight: 36, paddingHorizontal: 14, borderRadius: radius.pill, borderWidth: 1, flexDirection: 'row', alignItems: 'center', gap: 6 },
  notice: { flexDirection: 'row', gap: space.md, padding: space.lg, borderRadius: radius.md },
  empty: { alignItems: 'flex-start', gap: space.sm, paddingVertical: space.xxl, paddingHorizontal: space.xs },
  skeleton: { height: 72, borderRadius: radius.sm },
  input: { minHeight: 46, borderWidth: 1, borderRadius: radius.sm, paddingHorizontal: space.md, fontSize: font.body },
  textarea: { minHeight: 120, paddingTop: space.md, textAlignVertical: 'top' },
  checkbox: { width: 24, height: 24, borderRadius: 5, borderWidth: 2, alignItems: 'center', justifyContent: 'center' },
  listRow: { flexDirection: 'row', alignItems: 'center', gap: space.lg, minHeight: 60, paddingVertical: space.md, borderBottomWidth: StyleSheet.hairlineWidth },
  sheet: { width: '100%', maxWidth: 640, alignSelf: 'center', borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, paddingHorizontal: space.lg, paddingTop: space.sm, maxHeight: '90%' },
  grabber: { alignSelf: 'center', width: 40, height: 5, borderRadius: 3, marginBottom: space.sm },
});
