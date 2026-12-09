package dev.tunabasar.tphnotify

import android.app.NotificationManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/**
 * Bildirim yakalama köprüsü.
 * İzin ekranı: https://developer.android.com/reference/android/provider/Settings#ACTION_NOTIFICATION_LISTENER_SETTINGS
 * Ayrıntı ekranı (API 30+): https://developer.android.com/reference/android/provider/Settings#ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS
 * İzin denetimi (API 27+): https://developer.android.com/reference/android/app/NotificationManager#isNotificationListenerAccessGranted(android.content.ComponentName)
 * Kısıtlı ayar (Android 13+, mağaza dışından kurulan uygulama): https://support.google.com/android/answer/12623953
 *   Uygulama bilgisi > sağ üst menü > "Kısıtlı ayarlara izin ver", sonra bildirim erişimi açılır.
 */
class TphNotifyModule : Module() {
  private val ctx: Context
    get() = appContext.reactContext ?: throw IllegalStateException("Bağlam yok")

  private fun component() = ComponentName(ctx, TphNotificationListener::class.java)

  override fun definition() = ModuleDefinition {
    Name("TphNotify")

    Function("isAccessGranted") {
      val c = component()
      if (Build.VERSION.SDK_INT >= 27) {
        ctx.getSystemService(NotificationManager::class.java)?.isNotificationListenerAccessGranted(c) ?: false
      } else {
        val flat = Settings.Secure.getString(ctx.contentResolver, "enabled_notification_listeners").orEmpty()
        flat.split(':').any { ComponentName.unflattenFromString(it) == c }
      }
    }

    Function("openAccessSettings") {
      val detail = Build.VERSION.SDK_INT >= 30 && start(
        Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS)
          .putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, component().flattenToString()),
      )
      detail || start(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
    }

    Function("openAppDetails") {
      start(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", ctx.packageName, null)))
    }

    Function("setAllowedPackages") { pkgs: List<String> -> NotifyStore.setAllowed(ctx, pkgs) }

    Function("getAllowedPackages") { NotifyStore.allowed(ctx).toList() }

    Function("drain") { limit: Int -> NotifyStore.peekOldest(ctx, limit.coerceIn(1, 200)).map(::toMap) }

    Function("recent") { limit: Int -> NotifyStore.recent(ctx, limit.coerceIn(1, 50)).map(::toMap) }

    Function("ack") { ids: List<String> -> NotifyStore.ack(ctx, ids) }

    Function("count") { NotifyStore.count(ctx) }
  }

  private fun toMap(it: CapturedItem): Map<String, Any> = mapOf(
    "id" to it.id, "package" to it.pkg, "title" to it.title, "text" to it.text, "posted_at" to it.postedAt.toDouble(),
  )

  private fun start(i: Intent): Boolean = try {
    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    ctx.startActivity(i)
    true
  } catch (_: Exception) {
    false
  }
}
