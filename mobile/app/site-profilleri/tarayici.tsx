// Site profili tarayıcısı: /site-profilleri/tarayici?site=linkedin|indeed|kariyernet
import { Redirect, useLocalSearchParams, type Href } from 'expo-router';
import ProfileBrowser from '@/features/profiles/ProfileBrowser';
import { isProfileSite } from '@/features/profiles/logic';

export default function ProfileBrowserRoute() {
  const { site } = useLocalSearchParams<{ site?: string }>();
  if (!isProfileSite(site)) return <Redirect href={"/site-profilleri" as Href} />;
  return <ProfileBrowser site={site} />;
}
