/**
 * tph-notify config eklentisi: AndroidManifest'e bildirim dinleyici servisini ekler.
 * Kaynak: https://developer.android.com/reference/android/service/notification/NotificationListenerService
 * Servis BIND_NOTIFICATION_LISTENER_SERVICE izniyle ve SERVICE_INTERFACE eylemli intent-filter ile bildirilmeli.
 */
const { withAndroidManifest } = require('expo/config-plugins');

const SERVICE = 'dev.tunabasar.tphnotify.TphNotificationListener';
const PERM = 'android.permission.BIND_NOTIFICATION_LISTENER_SERVICE';
const ACTION = 'android.service.notification.NotificationListenerService';

function addService(manifest) {
  const app = manifest.manifest.application && manifest.manifest.application[0];
  if (!app) return manifest;
  app.service = (app.service || []).filter((s) => s.$['android:name'] !== SERVICE);
  app.service.push({
    $: {
      'android:name': SERVICE,
      'android:label': 'TechPark Hunter',
      'android:exported': 'true',
      'android:permission': PERM,
    },
    'intent-filter': [{ action: [{ $: { 'android:name': ACTION } }] }],
  });
  return manifest;
}

module.exports = function withTphNotify(config) {
  return withAndroidManifest(config, (c) => {
    c.modResults = addService(c.modResults);
    return c;
  });
};
module.exports.addService = addService;
module.exports.SERVICE = SERVICE;
