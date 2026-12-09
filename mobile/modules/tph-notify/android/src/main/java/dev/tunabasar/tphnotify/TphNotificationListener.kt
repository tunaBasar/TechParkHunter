package dev.tunabasar.tphnotify

import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

/**
 * Yalnız izin listesindeki iş uygulamalarının bildirimlerini kuyruğa yazar.
 * Kaynak: https://developer.android.com/reference/android/service/notification/NotificationListenerService
 * Extras: https://developer.android.com/reference/android/app/Notification#EXTRA_TITLE
 *   (EXTRA_TITLE, EXTRA_TEXT, EXTRA_BIG_TEXT, EXTRA_TEXT_LINES)
 * Manifest kaydı config eklentisiyle: modules/tph-notify/app.plugin.js
 */
class TphNotificationListener : NotificationListenerService() {
  override fun onNotificationPosted(sbn: StatusBarNotification?) {
    val s = sbn ?: return
    // Önce paket: izinli değilse bildirimin içeriğine hiç dokunulmaz, hiçbir şey saklanmaz.
    if (!NotifyFilter.isAllowed(s.packageName, NotifyStore.allowed(this))) return
    try {
      val n = s.notification ?: return
      if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return
      val ex = n.extras ?: return
      val body = NotifyFilter.bodyText(
        ex.getCharSequence(Notification.EXTRA_TEXT),
        ex.getCharSequence(Notification.EXTRA_BIG_TEXT),
        ex.getCharSequenceArray(Notification.EXTRA_TEXT_LINES),
      )
      NotifyStore.add(this, s.packageName, ex.getCharSequence(Notification.EXTRA_TITLE), body, s.postTime)
    } catch (_: Exception) {
      // Bozuk bir bildirim servisi düşürmemeli.
    }
  }
}
