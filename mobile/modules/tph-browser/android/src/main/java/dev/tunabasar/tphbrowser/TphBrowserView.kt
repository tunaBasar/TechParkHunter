package dev.tunabasar.tphbrowser

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Message
import android.view.ViewGroup
import android.view.inputmethod.InputMethodManager
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.RenderProcessGoneDetail
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.ScriptHandler
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import expo.modules.kotlin.AppContext
import expo.modules.kotlin.viewevent.EventDispatcher
import expo.modules.kotlin.views.ExpoView
import org.json.JSONObject
import java.util.IdentityHashMap

/**
 * Sayfanın kendi dosya seçicisi: WebChromeClient.onShowFileChooser -> belge seçici -> sonuç
 * modülün OnActivityResult'undan buraya gelir.
 */
internal object FileChooserBridge {
  const val REQUEST_CODE = 0x7B71
  private var pending: ValueCallback<Array<Uri>>? = null

  fun start(activity: Activity?, cb: ValueCallback<Array<Uri>>, params: WebChromeClient.FileChooserParams): Boolean {
    pending?.onReceiveValue(null)
    pending = null
    if (activity == null) {
      cb.onReceiveValue(null)
      return true
    }
    val intent = try {
      params.createIntent()
    } catch (e: Exception) {
      Intent(Intent.ACTION_GET_CONTENT).apply { type = "*/*"; addCategory(Intent.CATEGORY_OPENABLE) }
    }
    if (params.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE) intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
    return try {
      pending = cb
      activity.startActivityForResult(Intent.createChooser(intent, null), REQUEST_CODE)
      true
    } catch (e: Exception) {
      pending = null
      cb.onReceiveValue(null)
      true
    }
  }

  fun onResult(requestCode: Int, resultCode: Int, data: Intent?) {
    if (requestCode != REQUEST_CODE) return
    val cb = pending ?: return
    pending = null
    var uris = WebChromeClient.FileChooserParams.parseResult(resultCode, data)
    val clip = data?.clipData
    if (resultCode == Activity.RESULT_OK && clip != null && clip.itemCount > 1) {
      uris = Array(clip.itemCount) { clip.getItemAt(it).uri }
    }
    cb.onReceiveValue(uris)
  }
}

/** nav.ts decideNav ile aynı kural. */
internal object NavRules {
  private val web = Regex("^https?://", RegexOption.IGNORE_CASE)
  private val store = Regex("^https?://(play\\.google\\.com/store|apps\\.apple\\.com|itunes\\.apple\\.com)/", RegexOption.IGNORE_CASE)
  private val aboutOk = Regex("^about:(blank|srcdoc)$", RegexOption.IGNORE_CASE)
  private val dataBlob = Regex("^(data|blob):", RegexOption.IGNORE_CASE)

  /** null: izinli; aksi halde "scheme" ya da "app". */
  fun blockReason(url: String): String? {
    val u = url.trim()
    if (web.containsMatchIn(u)) return if (store.containsMatchIn(u)) "app" else null
    if (aboutOk.matches(u) || dataBlob.containsMatchIn(u)) return null
    return "scheme"
  }
}

@SuppressLint("ViewConstructor", "SetJavaScriptEnabled")
class TphBrowserView(context: Context, appContext: AppContext) : ExpoView(context, appContext) {
  companion object {
    const val BRIDGE = "tphBridge"
    private const val TOP_SHIM = "TphNativeTop"

    fun fullEngineSupported(): Boolean =
      WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT) &&
        WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)
  }

  private val onBridgeMessage by EventDispatcher()
  private val onNavState by EventDispatcher()
  private val onLoadError by EventDispatcher()
  private val onBlocked by EventDispatcher()
  private val onEngineMode by EventDispatcher()

  val webView: WebView = WebView(context)
  private val full = fullEngineSupported()
  private val engineMode = if (full) "full" else "top_only"

  // Çerçeve kaydı: her çerçevenin JavaScriptReplyProxy'si (androidx çerçeve başına tek nesne verir).
  private val proxyToId = IdentityHashMap<JavaScriptReplyProxy, String>()
  private val idToProxy = HashMap<String, JavaScriptReplyProxy>()
  private var frameSeq = 0

  private var scriptHandler: ScriptHandler? = null
  private var currentScript = ""
  private var loadedUrl: String? = null
  private val defaultUa: String
  private var desktop = false
  private var listenerAdded = false
  private var destroyed = false

  var pendingUrl: String? = null
  var pendingScript: String = ""
  var pendingDesktop: Boolean = false

  private var progress = 0
  private var loading = false

  init {
    val s = webView.settings
    s.javaScriptEnabled = true
    s.domStorageEnabled = true
    s.databaseEnabled = true
    s.javaScriptCanOpenWindowsAutomatically = true
    // Yeni pencereler (target=_blank, window.open) aynı görünümde açılır.
    s.setSupportMultipleWindows(false)
    s.mediaPlaybackRequiresUserGesture = true
    s.allowFileAccess = false
    s.allowContentAccess = true
    s.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
    s.loadWithOverviewMode = true
    s.useWideViewPort = true
    s.builtInZoomControls = true
    s.displayZoomControls = false
    defaultUa = s.userAgentString ?: ""

    // Çerezler: uygulamanın tek CookieManager'ı (Platformlar'daki girişler burada da geçerli).
    val cm = CookieManager.getInstance()
    cm.setAcceptCookie(true)
    cm.setAcceptThirdPartyCookies(webView, true)

    webView.webViewClient = Client()
    webView.webChromeClient = Chrome()

    if (full) {
      WebViewCompat.addWebMessageListener(webView, BRIDGE, setOf("*")) { _, message, sourceOrigin, isMainFrame, replyProxy ->
        onFrameMessage(message, sourceOrigin, isMainFrame, replyProxy)
      }
      listenerAdded = true
    } else {
      webView.addJavascriptInterface(TopShim(), TOP_SHIM)
    }

    addView(webView, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
    post { onEngineMode(mapOf("mode" to engineMode)) }
  }

  // region props

  fun setDebugging(on: Boolean) {
    WebView.setWebContentsDebuggingEnabled(on)
  }

  fun applyProps() {
    if (destroyed) return
    if (pendingScript != currentScript) installScript(pendingScript)
    if (pendingDesktop != desktop) {
      desktop = pendingDesktop
      webView.settings.userAgentString = if (desktop) desktopUa(defaultUa) else defaultUa
      if (loadedUrl != null) webView.reload()
    }
    val u = pendingUrl
    if (!u.isNullOrBlank() && u != loadedUrl) load(u)
  }

  private fun desktopUa(ua: String): String =
    ua.replace(Regex("\\(Linux; Android[^)]*\\)"), "(X11; Linux x86_64)").replace(" Mobile", "").replace("; wv", "")

  private fun installScript(script: String) {
    currentScript = script
    if (!full) return
    scriptHandler?.remove()
    scriptHandler = null
    if (script.isNotEmpty()) scriptHandler = WebViewCompat.addDocumentStartJavaScript(webView, script, setOf("*"))
  }

  // endregion

  // region commands

  fun load(url: String) {
    val reason = NavRules.blockReason(url)
    if (reason != null) {
      onBlocked(mapOf("url" to url, "reason" to reason, "isMainFrame" to true))
      return
    }
    loadedUrl = url
    webView.loadUrl(url)
  }

  fun goBack(): Boolean = if (webView.canGoBack()) { webView.goBack(); true } else false
  fun goForward(): Boolean = if (webView.canGoForward()) { webView.goForward(); true } else false
  fun reloadPage() = webView.reload()
  fun stop() = webView.stopLoading()

  /** Doldurmadan sonra açık kalan klavyeyi kapatır, sayfadaki odağı bırakır. */
  fun hideKeyboard() {
    webView.evaluateJavascript("(function(){var a=document.activeElement;if(a&&a.blur)a.blur();})();", null)
    webView.clearFocus()
    val imm = context.getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager
    imm?.hideSoftInputFromWindow(webView.windowToken, 0)
  }

  /** Klavye açılınca odaklı alanı görünür alanın ortasına kaydırır. Farklı kökenli iframe sessizce geçilir. */
  fun scrollFocusedIntoView() {
    if (destroyed) return
    webView.evaluateJavascript(
      "(function(){try{var d=document,a=d.activeElement,last=a;" +
        "for(var i=0;a&&i<20;i++){var n=null;" +
        "if(a.shadowRoot&&a.shadowRoot.activeElement){n=a.shadowRoot.activeElement;}" +
        "else if(a.tagName==='IFRAME'||a.tagName==='FRAME'){try{var fd=a.contentDocument;if(fd&&fd.activeElement&&fd.activeElement!==fd.body){n=fd.activeElement;}}catch(e){}}" +
        "if(!n)break;last=n;a=n;}" +
        "if(last&&last!==d.body&&last.scrollIntoView)last.scrollIntoView({block:'center'});}catch(e){}})();",
      null
    )
  }

  fun evalTop(js: String) {
    webView.evaluateJavascript(js, null)
  }

  /** Bir çerçeveye mesaj. Çerçeve kaybolduysa false. */
  fun postToFrame(frameId: String, json: String): Boolean {
    if (destroyed) return false
    if (!full) {
      if (frameId != "top") return false
      deliverTop(json)
      return true
    }
    val proxy = synchronized(idToProxy) { idToProxy[frameId] } ?: return false
    return try {
      proxy.postMessage(json)
      true
    } catch (e: Exception) {
      false
    }
  }

  fun broadcast(json: String): Int {
    if (!full) { deliverTop(json); return 1 }
    val all = synchronized(idToProxy) { idToProxy.values.toList() }
    var n = 0
    for (p in all) {
      try { p.postMessage(json); n++ } catch (_: Exception) {}
    }
    return n
  }

  private fun deliverTop(json: String) {
    val js = "(function(){var b=window.$BRIDGE;if(b&&typeof b.onmessage==='function'){b.onmessage({data:${JSONObject.quote(json)}});}})();"
    webView.evaluateJavascript(js, null)
  }

  fun destroy() {
    destroyed = true
    try {
      scriptHandler?.remove()
      if (listenerAdded) WebViewCompat.removeWebMessageListener(webView, BRIDGE)
    } catch (_: Exception) {}
    synchronized(idToProxy) { idToProxy.clear(); proxyToId.clear() }
    webView.stopLoading()
    webView.destroy()
  }

  // endregion

  private fun onFrameMessage(message: WebMessageCompat, sourceOrigin: Uri, isMainFrame: Boolean, proxy: JavaScriptReplyProxy) {
    val data = message.data ?: return
    val id = synchronized(idToProxy) {
      proxyToId[proxy] ?: run {
        val fid = if (isMainFrame) "f${++frameSeq}-top" else "f${++frameSeq}"
        proxyToId[proxy] = fid
        idToProxy[fid] = proxy
        fid
      }
    }
    onBridgeMessage(
      mapOf("frameId" to id, "isMainFrame" to isMainFrame, "sourceOrigin" to sourceOrigin.toString(), "data" to data)
    )
  }

  private fun resetFrames() {
    synchronized(idToProxy) { idToProxy.clear(); proxyToId.clear() }
  }

  private fun emitNav(url: String? = webView.url) {
    onNavState(
      mapOf(
        "url" to (url ?: ""),
        "title" to (webView.title ?: ""),
        "canGoBack" to webView.canGoBack(),
        "canGoForward" to webView.canGoForward(),
        "loading" to loading,
        "progress" to progress,
        "desktop" to desktop,
        "engineMode" to engineMode
      )
    )
  }

  /** top_only düşüşü: yalnız üst çerçeve, addJavascriptInterface üzerinden. */
  private inner class TopShim {
    @JavascriptInterface
    fun postMessage(data: String) {
      post {
        onBridgeMessage(mapOf("frameId" to "top", "isMainFrame" to true, "sourceOrigin" to originOf(webView.url), "data" to data))
      }
    }
  }

  private fun originOf(url: String?): String = try {
    val u = Uri.parse(url ?: "")
    if (u.port > 0) "${u.scheme}://${u.host}:${u.port}" else "${u.scheme}://${u.host}"
  } catch (_: Exception) { "" }

  private fun injectTop() {
    if (full || currentScript.isEmpty()) return
    val shim = "(function(){if(window.$BRIDGE)return;var n=window.$TOP_SHIM;window.$BRIDGE={onmessage:null,postMessage:function(s){n.postMessage(String(s));}};})();"
    webView.evaluateJavascript(shim, null)
    webView.evaluateJavascript(currentScript, null)
  }

  private inner class Client : WebViewClient() {
    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
      val url = request.url.toString()
      val reason = NavRules.blockReason(url) ?: return false
      onBlocked(mapOf("url" to url, "reason" to reason, "isMainFrame" to request.isForMainFrame))
      return true
    }

    override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
      loading = true
      resetFrames()
      emitNav(url)
    }

    override fun onPageFinished(view: WebView, url: String?) {
      loading = false
      injectTop()
      emitNav(url)
    }

    override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) {
      emitNav(url)
    }

    override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
      if (!request.isForMainFrame) return
      onLoadError(
        mapOf("url" to request.url.toString(), "code" to error.errorCode, "description" to error.description.toString(), "status" to 0)
      )
    }

    override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
      if (!request.isForMainFrame) return
      onLoadError(
        mapOf("url" to request.url.toString(), "code" to 0, "description" to (response.reasonPhrase ?: ""), "status" to response.statusCode)
      )
    }

    override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
      onLoadError(mapOf("url" to (loadedUrl ?: ""), "code" to -1, "description" to "RENDER_PROCESS_GONE", "status" to 0))
      // Görünüm artık kullanılamaz; yeniden kurulum ekrana kalır.
      destroyed = true
      return true
    }
  }

  private inner class Chrome : WebChromeClient() {
    override fun onProgressChanged(view: WebView, newProgress: Int) {
      progress = newProgress
      emitNav()
    }

    override fun onReceivedTitle(view: WebView, title: String?) {
      emitNav()
    }

    override fun onShowFileChooser(view: WebView, cb: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean =
      FileChooserBridge.start(appContext.currentActivity, cb, params)

    // setSupportMultipleWindows(false) ile normalde çağrılmaz; yine de aynı görünümde aç.
    override fun onCreateWindow(view: WebView, isDialog: Boolean, isUserGesture: Boolean, resultMsg: Message?): Boolean {
      val href = view.hitTestResult.extra
      if (href != null) load(href)
      return false
    }
  }
}
