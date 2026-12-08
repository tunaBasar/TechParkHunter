import { useWindowDimensions } from 'react-native';

/** Geniş ekran (masaüstü web, tablet): yan menü ve yan yana paneller. */
export const WIDE_MIN = 900;
export const useWide = () => useWindowDimensions().width >= WIDE_MIN;
/** Okunur form/metin genişliği. */
export const READABLE = 760;
