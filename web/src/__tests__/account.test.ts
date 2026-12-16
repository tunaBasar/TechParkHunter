import * as S from '@/api/schemas';
import { apkUrl, canRemoveUser, canSubmitDelete, inviteMessage, inviteState, nextDeleteStep, showFriends, validateRegister, validateSetup } from '@/lib/account';
import { parseStoredUser } from '@/lib/auth';
import { ACCOUNT, FRIENDS } from '@/screens/Me';

const user = { id: 1, email: 'tuna@ornek.test', name: 'Tuna', is_admin: true, created_at: '2026-12-08T10:00:00' };

test('şemalar sözleşmeye uyar', () => {
  expect(S.User.parse(user).email).toBe('tuna@ornek.test');
  expect(S.Token.parse({ token: 't', expires_at: '2027-01-01T00:00:00', user }).user.is_admin).toBe(true);
  const inv = { code: 'ABCD-1234', note: null, created_at: 'a', expires_at: 'b', used_by: null };
  expect(S.Invite.parse(inv).used_by).toBeNull();
  expect(S.AdminUser.parse({ ...user, last_seen: null }).last_seen).toBeNull();
  expect(() => S.Token.parse({ token: 't', expires_at: 'x' })).toThrow();
  expect(() => S.User.parse({ ...user, is_admin: undefined })).toThrow();
  expect(() => S.AdminUser.parse(user)).toThrow();
});

test('kayıt formu doğrulaması', () => {
  const ok = { invite_code: 'KOD', name: 'Ada', email: 'ada@ornek.test', password: 'sekizkrkt', password2: 'sekizkrkt' };
  expect(validateRegister(ok)).toBeNull();
  expect(validateRegister({ ...ok, invite_code: ' ' })).toMatch(/Davet/);
  expect(validateRegister({ ...ok, name: '' })).toMatch(/Ad/);
  expect(validateRegister({ ...ok, email: 'ada' })).toMatch(/e-posta/);
  expect(validateRegister({ ...ok, password: '1234567', password2: '1234567' })).toMatch(/en az 8/);
  expect(validateRegister({ ...ok, password2: 'baska-sifre' })).toMatch(/aynı değil/);
  expect(validateSetup({ name: 'T', email: 't@o.test', password: 'sekizkrkt', password2: 'sekizkrkt' }, true)).toMatch(/Kurulum kodu/);
});

test('Arkadaşlar yalnız yöneticiye görünür', () => {
  const member = { ...user, id: 2, is_admin: false };
  expect(showFriends(member)).toBe(false);
  expect(showFriends(null)).toBe(false);
  expect(showFriends(user)).toBe(true);
  expect(ACCOUNT.map((r) => r[0])).not.toContain(FRIENDS[0]);
});

test('hesap silme iki adımlı', () => {
  let step = nextDeleteStep('idle', 'start');
  expect(step).toBe('confirm');
  expect(canSubmitDelete(step, 'sifre')).toBe(false);
  step = nextDeleteStep(step, 'continue');
  expect(step).toBe('password');
  expect(canSubmitDelete(step, '')).toBe(false);
  expect(canSubmitDelete(step, 'sifre')).toBe(true);
  expect(nextDeleteStep('password', 'cancel')).toBe('idle');
  expect(nextDeleteStep('idle', 'continue')).toBe('idle');
});

test('davet durumu, mesaj ve kullanıcı silme kuralı', () => {
  const base = { code: 'K', note: null, created_at: 'a', expires_at: '2026-12-15T00:00:00Z', used_by: null };
  const now = Date.parse('2026-12-10T00:00:00Z');
  expect(inviteState(base, now)).toBe('unused');
  expect(inviteState({ ...base, used_by: 3 }, now)).toBe('used');
  expect(inviteState(base, Date.parse('2026-12-20T00:00:00Z'))).toBe('expired');
  expect(apkUrl('https://s.test/')).toBe('https://s.test/indir/techparkhunter.apk');
  const m = inviteMessage('https://s.test', 'ABCD');
  expect(m).toContain('https://s.test/indir/techparkhunter.apk');
  expect(m).toContain('ABCD');
  expect(m).toContain('7 gün');
  expect(canRemoveUser(user, { id: 1 })).toBe(false);
  expect(canRemoveUser(user, { id: 2 })).toBe(true);
});

test('saklanan kullanıcı bozuksa null', () => {
  expect(parseStoredUser(JSON.stringify(user))?.name).toBe('Tuna');
  expect(parseStoredUser('{bozuk')).toBeNull();
  expect(parseStoredUser(null)).toBeNull();
});
