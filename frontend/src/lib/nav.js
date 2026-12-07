import { Briefcase, Building2, Cpu, FileText, LayoutList, Menu, Plug, Radar, Send, Settings, UserRound } from 'lucide-react';

export const MAIN = [
  { to: '/', label: 'Akış', Icon: LayoutList, end: true },
  { to: '/basvurularim', label: 'Başvurular', Icon: Briefcase },
  { to: '/onay', label: 'Onay', Icon: Send },
  { to: '/ben', label: 'Ben', Icon: UserRound },
  { to: '/menu', label: 'Menü', Icon: Menu },
];
export const MORE = [
  { to: '/profil', label: 'Arama Profili', Icon: FileText },
  { to: '/saglayicilar', label: 'Sağlayıcılar', Icon: Cpu },
  { to: '/kaynaklar', label: 'Kaynaklar ve alarmlar', Icon: Radar },
  { to: '/firmalar', label: 'Teknokent firmaları', Icon: Building2 },
  { to: '/claude', label: 'Claude bağlayıcısı', Icon: Plug },
  { to: '/ayarlar', label: 'Ayarlar', Icon: Settings },
];
