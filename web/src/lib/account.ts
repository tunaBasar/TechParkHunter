import type { Invite, User } from '@/api/schemas';

export const MIN_PW = 8;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export type RegisterForm = { invite_code: string; name: string; email: string; password: string; password2: string };
export type SetupForm = { setup_code?: string; name: string; email: string; password: string; password2: string };

/** İlk hata mesajı ya da null. */
export function validateCredentials(f: { name?: string; email: string; password: string; password2?: string }): string | null {
  if (f.name !== undefined && !f.name.trim()) return 'Adını gir.';
  if (!EMAIL_RE.test(f.email.trim())) return 'Geçerli bir e-posta gir.';
  if (f.password.length < MIN_PW) return `Şifre en az ${MIN_PW} karakter olmalı.`;
  if (f.password2 !== undefined && f.password !== f.password2) return 'İki şifre aynı değil.';
  return null;
}

export function validateRegister(f: RegisterForm): string | null {
  if (!f.invite_code.trim()) return 'Davet kodunu gir.';
  return validateCredentials(f);
}

export function validateSetup(f: SetupForm, codeRequired: boolean): string | null {
  if (codeRequired && !f.setup_code?.trim()) return 'Kurulum kodunu gir.';
  return validateCredentials(f);
}

export const isAdmin = (u: User | null | undefined): boolean => !!u?.is_admin;

/** Ben sekmesinde ve yan menüde Arkadaşlar yalnızca yöneticiye görünür. */
export const showFriends = isAdmin;

export type InviteState = 'unused' | 'used' | 'expired';
export function inviteState(i: Invite, now = Date.now()): InviteState {
  if (i.used_by !== null) return 'used';
  const t = Date.parse(i.expires_at);
  return Number.isFinite(t) && t < now ? 'expired' : 'unused';
}
export const INVITE_LABEL: Record<InviteState, string> = { unused: 'Kullanılmadı', used: 'Kullanıldı', expired: 'Süresi doldu' };

export function apkUrl(server: string): string {
  return `${server.replace(/\/+$/, '')}/indir/techparkhunter.apk`;
}

export function inviteMessage(server: string, code: string): string {
  return `TechPark Hunter’a davetlisin.\nUygulamayı indir: ${apkUrl(server)}\nDavet kodun: ${code}\nKod 7 gün geçerli.`;
}

export const canRemoveUser = (me: User | null | undefined, target: { id: string | number }): boolean => !!me && String(me.id) !== String(target.id);

/** Hesap silme: iki adım. Önce uyarı onayı, sonra şifre. Şifre olmadan istek gitmez. */
export type DeleteStep = 'idle' | 'confirm' | 'password';
export function nextDeleteStep(step: DeleteStep, action: 'start' | 'continue' | 'cancel'): DeleteStep {
  if (action === 'cancel') return 'idle';
  if (action === 'start') return 'confirm';
  return step === 'confirm' ? 'password' : step;
}
export const canSubmitDelete = (step: DeleteStep, password: string): boolean => step === 'password' && password.length > 0;
