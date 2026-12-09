package dev.tunabasar.tphnotify

/**
 * Saf Kotlin karar ve biçim fonksiyonları (Android sınıfı yok, JVM birim testiyle denenir).
 * Gizlilik kuralı: izin listesinde olmayan paketin bildirimi hiç okunmaz, hiç saklanmaz.
 */
data class CapturedItem(
  val id: String,
  val pkg: String,
  val title: String,
  val text: String,
  val postedAt: Long,
)

object NotifyFilter {
  const val MAX_ITEMS = 200
  const val MAX_AGE_MS = 30L * 24 * 60 * 60 * 1000
  const val MAX_TITLE = 300
  const val MAX_TEXT = 2000

  fun isAllowed(pkg: String?, allowed: Set<String>): Boolean = !pkg.isNullOrBlank() && pkg in allowed

  /** EXTRA_BIG_TEXT varsa en dolusu odur; yoksa EXTRA_TEXT, sonra EXTRA_TEXT_LINES birleşimi. */
  fun bodyText(text: CharSequence?, bigText: CharSequence?, lines: Array<out CharSequence?>?): String {
    val big = bigText?.toString()?.trim().orEmpty()
    val plain = text?.toString()?.trim().orEmpty()
    val joined = lines?.mapNotNull { it?.toString()?.trim()?.takeIf { s -> s.isNotEmpty() } }?.joinToString("\n").orEmpty()
    return listOf(big, plain, joined).firstOrNull { it.isNotEmpty() }.orEmpty().take(MAX_TEXT)
  }

  /** Başlık ve metin boşsa saklanacak bir şey yoktur. */
  fun build(id: String, pkg: String, title: CharSequence?, body: String, postedAt: Long): CapturedItem? {
    val t = title?.toString()?.trim().orEmpty().take(MAX_TITLE)
    if (t.isEmpty() && body.isEmpty()) return null
    return CapturedItem(id, pkg, t, body, postedAt)
  }

  /** Aynı paket + başlık + metin zaten kuyruktaysa (güncellenen bildirim) tekrar eklenmez. */
  fun isDuplicate(items: List<CapturedItem>, c: CapturedItem): Boolean =
    items.any { it.pkg == c.pkg && it.title == c.title && it.text == c.text }

  /** 30 günden eskileri atar, en yeni 200'ü tutar; eskiden yeniye sıralı döner. */
  fun prune(items: List<CapturedItem>, now: Long, max: Int = MAX_ITEMS, maxAgeMs: Long = MAX_AGE_MS): List<CapturedItem> =
    items.filter { now - it.postedAt <= maxAgeMs }.sortedBy { it.postedAt }.takeLast(max)
}
