package dev.tunabasar.tphnotify

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NotifyFilterTest {
  private val allowed = setOf("com.linkedin.android", "com.indeed.android.jobsearch")

  @Test fun onlyAllowedPackages() {
    assertTrue(NotifyFilter.isAllowed("com.linkedin.android", allowed))
    assertFalse(NotifyFilter.isAllowed("com.whatsapp", allowed))
    assertFalse(NotifyFilter.isAllowed(null, allowed))
    assertFalse(NotifyFilter.isAllowed("", allowed))
    assertFalse(NotifyFilter.isAllowed("com.linkedin.android", emptySet()))
  }

  @Test fun bodyPrefersBigText() {
    assertEquals("uzun", NotifyFilter.bodyText("kısa", "uzun", null))
    assertEquals("kısa", NotifyFilter.bodyText("kısa", "  ", null))
    assertEquals("a\nb", NotifyFilter.bodyText(null, null, arrayOf("a", " ", "b")))
    assertEquals("", NotifyFilter.bodyText(null, null, null))
    assertEquals(NotifyFilter.MAX_TEXT, NotifyFilter.bodyText("x".repeat(5000), null, null).length)
  }

  @Test fun emptyIsSkipped() {
    assertNull(NotifyFilter.build("1", "p", "  ", "", 1L))
    assertEquals("Başlık", NotifyFilter.build("1", "p", " Başlık ", "", 1L)?.title)
  }

  @Test fun pruneKeepsNewest200Within30Days() {
    val now = NotifyFilter.MAX_AGE_MS * 2
    val old = CapturedItem("o", "p", "t", "x", now - NotifyFilter.MAX_AGE_MS - 1)
    val fresh = (1..250).map { CapturedItem("$it", "p", "t$it", "x", now - it) }
    val out = NotifyFilter.prune(fresh + old, now)
    assertEquals(200, out.size)
    assertFalse(out.any { it.id == "o" })
    assertEquals("1", out.last().id)
  }

  @Test fun duplicateDetected() {
    val a = CapturedItem("1", "p", "t", "x", 1)
    assertTrue(NotifyFilter.isDuplicate(listOf(a), a.copy(id = "2", postedAt = 5)))
    assertFalse(NotifyFilter.isDuplicate(listOf(a), a.copy(id = "2", text = "y")))
  }
}
