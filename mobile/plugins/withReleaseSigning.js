/**
 * Yayın imzası. TPH_KEYSTORE_PATH, TPH_KEYSTORE_PASSWORD, TPH_KEY_ALIAS, TPH_KEY_PASSWORD
 * ortam değişkenlerinin hepsi verilirse android/app/build.gradle'a `release` signingConfig
 * eklenir ve release derlemesi onu kullanır. Biri eksikse dosyaya dokunulmaz (debug imzası kalır).
 * Şifreler gradle dosyasına yazılmaz; derleme anında System.getenv ile okunur.
 */
const { withAppBuildGradle } = require('expo/config-plugins');

const VARS = ['TPH_KEYSTORE_PATH', 'TPH_KEYSTORE_PASSWORD', 'TPH_KEY_ALIAS', 'TPH_KEY_PASSWORD'];
const MARK = '// tph-release-signing';

function addSigning(gradle) {
  if (gradle.includes(MARK)) return gradle;
  const block = `
        release { ${MARK}
            storeFile file(System.getenv("TPH_KEYSTORE_PATH"))
            storePassword System.getenv("TPH_KEYSTORE_PASSWORD")
            keyAlias System.getenv("TPH_KEY_ALIAS")
            keyPassword System.getenv("TPH_KEY_PASSWORD")
        }`;
  let out = gradle.replace(/signingConfigs\s*\{/, (m) => `${m}${block}`);
  // buildTypes.release içindeki debug imzasını release ile değiştir.
  out = out.replace(
    /(buildTypes\s*\{[\s\S]*?release\s*\{[\s\S]*?)signingConfig\s+signingConfigs\.debug/,
    '$1signingConfig signingConfigs.release',
  );
  return out;
}

module.exports = function withReleaseSigning(config) {
  if (!VARS.every((k) => process.env[k])) return config;
  return withAppBuildGradle(config, (c) => {
    if (c.modResults.language === 'groovy') c.modResults.contents = addSigning(c.modResults.contents);
    return c;
  });
};
module.exports.addSigning = addSigning;
