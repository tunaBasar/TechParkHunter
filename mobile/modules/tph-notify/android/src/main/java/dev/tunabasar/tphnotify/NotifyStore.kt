package dev.tunabasar.tphnotify

import android.content.Context
import org.json.JSONArray
import java.util.UUID

/** Uygulama içi küçük kalıcı kuyruk (SharedPreferences, MODE_PRIVATE). En çok 200 kayıt, 30 gün. */
object NotifyStore {
  private const val PREFS = "tph_notify"
  private const val K_ITEMS = "items"
  private const val K_ALLOWED = "allowed"
  private val lock = Any()

  private fun prefs(ctx: Context) = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

  fun allowed(ctx: Context): Set<String> = prefs(ctx).getStringSet(K_ALLOWED, emptySet())?.toSet() ?: emptySet()

  fun setAllowed(ctx: Context, pkgs: List<String>) {
    val clean = pkgs.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
    synchronized(lock) {
      prefs(ctx).edit().putStringSet(K_ALLOWED, clean).apply()
      // Kapatılan uygulamanın bekleyen kayıtları da silinir.
      write(ctx, read(ctx).filter { it.pkg in clean })
    }
  }

  fun add(ctx: Context, pkg: String, title: CharSequence?, body: String, postedAt: Long) {
    val item = NotifyFilter.build(UUID.randomUUID().toString(), pkg, title, body, postedAt) ?: return
    synchronized(lock) {
      val items = read(ctx)
      if (NotifyFilter.isDuplicate(items, item)) return
      write(ctx, NotifyFilter.prune(items + item, System.currentTimeMillis()))
    }
  }

  /** En eski `limit` kayıt. Silinmez; yükleme başarılıysa `ack` ile silinir. */
  fun peekOldest(ctx: Context, limit: Int): List<CapturedItem> = synchronized(lock) { pruned(ctx).take(limit) }

  fun recent(ctx: Context, limit: Int): List<CapturedItem> = synchronized(lock) { pruned(ctx).takeLast(limit).reversed() }

  fun ack(ctx: Context, ids: List<String>): Int = synchronized(lock) {
    val set = ids.toSet()
    val items = read(ctx)
    val left = items.filter { it.id !in set }
    write(ctx, left)
    items.size - left.size
  }

  fun count(ctx: Context): Int = synchronized(lock) { pruned(ctx).size }

  private fun pruned(ctx: Context): List<CapturedItem> {
    val items = read(ctx)
    val p = NotifyFilter.prune(items, System.currentTimeMillis())
    if (p.size != items.size) write(ctx, p)
    return p
  }

  private fun read(ctx: Context): List<CapturedItem> {
    val raw = prefs(ctx).getString(K_ITEMS, null) ?: return emptyList()
    return try {
      val arr = JSONArray(raw)
      (0 until arr.length()).mapNotNull { i ->
        val o = arr.optJSONObject(i) ?: return@mapNotNull null
        CapturedItem(o.optString("id"), o.optString("package"), o.optString("title"), o.optString("text"), o.optLong("posted_at"))
      }
    } catch (_: Exception) {
      emptyList()
    }
  }

  private fun write(ctx: Context, items: List<CapturedItem>) {
    val arr = JSONArray()
    items.forEach {
      arr.put(
        org.json.JSONObject().put("id", it.id).put("package", it.pkg).put("title", it.title)
          .put("text", it.text).put("posted_at", it.postedAt),
      )
    }
    prefs(ctx).edit().putString(K_ITEMS, arr.toString()).apply()
  }
}
