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
import { font, radius, space, useTheme, type Colors } from '@/theme';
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
  weight?: '400' | '600' | '700';
  style?: StyleProp<TextStyle>;
  numberOfLines?: number;
  selectable?: boolean;
  accessibilityRole?: 'header' | 'text' | 'alert';
};
export function Txt({ children, variant = 'body', muted, color, weight, style, ...rest }: TxtProps) {
  const { c } = useTheme();
  const size = font[variant];
  const isHead = variant === 'h1' || variant === 'h2' || variant === 'title';
  return (
    <Text
      {...rest}
      accessibilityRole={rest.accessibilityRole ?? (variant === 'h1' || variant === 'h2' ? 'header' : undefined)}
      style={[
        {
          fontSize: size,
          lineHeight: Math.round(size * 1.45),
          color: color ? c[color] : muted ? c.muted : c.text,
          fontWeight: weight ?? (isHead ? '700' : '400'),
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
  const bg = { primary: c.primary, secondary: c.surface, danger: c.dangerBg, ghost: 'transparent' }[kind];
  const fg = { primary: c.onPrimary, secondary: c.text, danger: c.danger, ghost: c.primary }[kind];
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
        { backgroundColor: bg, borderColor: kind === 'secondary' ? c.border : bg, opacity: off ? 0.55 : pressed ? 0.8 : 1 },
        style,
      ]}
    >
      {busy ? <ActivityIndicator size="small" color={fg} /> : icon ? <Ionicons name={icon} size={small ? 18 : 20} color={fg} /> : null}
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
  const base = [styles.card, { backgroundColor: c.surface, borderColor: c.border }, style];
  if (!onPress) return <View style={base}>{children}</View>;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={accessibilityLabel} onPress={onPress} style={({ pressed }) => [base, pressed && { opacity: 0.85 }]}>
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
    <View style={[styles.bottomBar, { backgroundColor: c.surface, borderColor: c.border, paddingBottom: Math.max(insets.bottom, space.md) }]}>
      {children}
    </View>
  );
}

export const SectionTitle = ({ children, right }: { children: ReactNode; right?: ReactNode }) => (
  <Row style={{ marginTop: space.lg }}>
    <Txt variant="title" style={{ flex: 1 }} accessibilityRole="header">
      {children}
    </Txt>
    {right}
  </Row>
);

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
      <Text style={{ color: fg, fontSize: font.tiny, fontWeight: '700' }} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

const DECISION: Record<string, [string, Tone]> = { apply: ['Başvur', 'apply'], maybe: ['Belki', 'maybe'], skip: ['Geç', 'skip'] };
export function DecisionPill({ decision }: { decision: string | null | undefined }) {
  if (!decision || !DECISION[decision]) return <Pill label="Değerlendirilmedi" tone="skip" />;
  const [l, t] = DECISION[decision];
  return <Pill label={l} tone={t} />;
}

export const ScoreBadge = memo(function ScoreBadge({ score, label = 'Puan' }: { score: number; label?: string }) {
  const { c } = useTheme();
  const tone = score >= 70 ? [c.applyBg, c.apply] : score >= 40 ? [c.maybeBg, c.maybe] : [c.skipBg, c.skip];
  return (
    <View accessible accessibilityLabel={`${label} ${score}`} style={[styles.score, { backgroundColor: tone[0] }]}>
      <Text style={{ color: tone[1], fontSize: font.title, fontWeight: '800' }}>{score}</Text>
    </View>
  );
});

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
      {icon ? <Ionicons name={icon} size={16} color={selected ? c.onPrimary : c.text} /> : null}
      <Text style={{ color: selected ? c.onPrimary : c.text, fontWeight: '600', fontSize: font.small }}>{label}</Text>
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
      <Ionicons name={icon ?? ic} size={20} color={fg} style={{ marginTop: 1 }} />
      <View style={{ flex: 1, gap: space.sm }}>
        {typeof children === 'string' ? <Text style={{ color: fg, fontSize: font.small, lineHeight: 20 }}>{children}</Text> : children}
        {action}
      </View>
    </View>
  );
}

export function Empty({ icon, title, children, action }: { icon: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={styles.empty}>
      <View style={[styles.emptyIcon, { backgroundColor: c.primarySoft }]}>
        <Ionicons name={icon} size={30} color={c.onPrimarySoft} />
      </View>
      <Txt variant="title" style={{ textAlign: 'center' }}>
        {title}
      </Txt>
      {children ? (
        <Txt muted variant="small" style={{ textAlign: 'center' }}>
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
      <Text style={{ color: c.text, fontWeight: '600', fontSize: font.small }}>{label}</Text>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={c.muted}
        {...input}
        style={[
          styles.input,
          input.multiline && styles.textarea,
          { color: c.text, backgroundColor: c.surface, borderColor: error ? c.danger : c.border },
          input.style,
        ]}
      />
      {error ? <Text style={{ color: c.danger, fontSize: font.small }} accessibilityRole="alert">{error}</Text> : null}
      {hint ? <Text style={{ color: c.muted, fontSize: font.tiny, lineHeight: 17 }}>{hint}</Text> : null}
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
      {icon ? <Ionicons name={icon} size={22} color={c.primary} /> : null}
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={{ color: c.text, fontSize: font.body, fontWeight: '600' }} numberOfLines={2}>
          {title}
        </Text>
        {subtitle ? (
          <Text style={{ color: c.muted, fontSize: font.small }} numberOfLines={2}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right}
      {chevron ? <Ionicons name="chevron-forward" size={20} color={c.muted} /> : null}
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
            <Txt variant="h2" style={{ flex: 1 }}>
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
    minHeight: 48,
    paddingHorizontal: space.lg,
    borderRadius: radius.md,
    borderWidth: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: space.sm,
  },
  btnSmall: { minHeight: 40, paddingHorizontal: space.md },
  btnText: { fontSize: font.body, fontWeight: '700', flexShrink: 1 },
  iconBtn: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center', borderRadius: 22 },
  card: { borderRadius: radius.md, borderWidth: StyleSheet.hairlineWidth, padding: space.lg, gap: space.sm },
  screen: { padding: space.lg, gap: space.md, paddingBottom: 120, width: '100%', maxWidth: READABLE, alignSelf: 'center' },
  bottomBar: { width: '100%', maxWidth: READABLE, alignSelf: 'center', flexDirection: 'row', gap: space.sm, paddingHorizontal: space.lg, paddingTop: space.md, borderTopWidth: StyleSheet.hairlineWidth },
  pill: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, alignSelf: 'flex-start' },
  score: { minWidth: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6 },
  chip: { minHeight: 40, paddingHorizontal: 14, borderRadius: radius.pill, borderWidth: 1, flexDirection: 'row', alignItems: 'center', gap: 6 },
  notice: { flexDirection: 'row', gap: space.sm, padding: space.md, borderRadius: radius.md },
  empty: { alignItems: 'center', gap: space.sm, paddingVertical: space.xxl, paddingHorizontal: space.lg },
  emptyIcon: { width: 64, height: 64, borderRadius: 32, alignItems: 'center', justifyContent: 'center', marginBottom: space.sm },
  skeleton: { height: 88, borderRadius: radius.md },
  input: { minHeight: 48, borderWidth: 1, borderRadius: radius.sm + 2, paddingHorizontal: space.md, fontSize: font.body },
  textarea: { minHeight: 120, paddingTop: space.md, textAlignVertical: 'top' },
  checkbox: { width: 26, height: 26, borderRadius: 7, borderWidth: 2, alignItems: 'center', justifyContent: 'center' },
  listRow: { flexDirection: 'row', alignItems: 'center', gap: space.md, minHeight: 56, paddingVertical: space.sm, borderBottomWidth: StyleSheet.hairlineWidth },
  sheet: { width: '100%', maxWidth: 640, alignSelf: 'center', borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, paddingHorizontal: space.lg, paddingTop: space.sm, maxHeight: '90%' },
  grabber: { alignSelf: 'center', width: 40, height: 5, borderRadius: 3, marginBottom: space.sm },
});
