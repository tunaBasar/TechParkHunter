package dev.tunabasar.tphbrowser

import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/**
 * Uygulama içi tarayıcı (TechPark Hunter, Faz B). Görünüm: TphBrowserView.
 * Her çerçeveye (iframe dahil) belge başında motor betiği ve `tphBridge` WebMessageListener'ı konur.
 */
class TphBrowserModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("TphBrowser")

    // Sayfanın kendi <input type=file> seçicisi (belge seçici) sonucu.
    OnActivityResult { _, payload ->
      FileChooserBridge.onResult(payload.requestCode, payload.resultCode, payload.data)
    }

    Function("isFullEngineSupported") {
      TphBrowserView.fullEngineSupported()
    }

    View(TphBrowserView::class) {
      Events("onBridgeMessage", "onNavState", "onLoadError", "onBlocked", "onEngineMode")

      Prop("url") { view: TphBrowserView, url: String? -> view.pendingUrl = url }
      Prop("engineScript") { view: TphBrowserView, script: String? -> view.pendingScript = script ?: "" }
      Prop("desktopMode") { view: TphBrowserView, on: Boolean? -> view.pendingDesktop = on ?: false }
      Prop("debuggingEnabled") { view: TphBrowserView, on: Boolean? -> view.setDebugging(on ?: false) }

      OnViewDidUpdateProps { view: TphBrowserView -> view.applyProps() }

      AsyncFunction("postToFrame") { view: TphBrowserView, frameId: String, json: String ->
        view.postToFrame(frameId, json)
      }.runOnQueue(Queues.MAIN)
      AsyncFunction("broadcast") { view: TphBrowserView, json: String -> view.broadcast(json) }.runOnQueue(Queues.MAIN)
      AsyncFunction("goBack") { view: TphBrowserView -> view.goBack() }.runOnQueue(Queues.MAIN)
      AsyncFunction("goForward") { view: TphBrowserView -> view.goForward() }.runOnQueue(Queues.MAIN)
      AsyncFunction("reload") { view: TphBrowserView -> view.reloadPage() }.runOnQueue(Queues.MAIN)
      AsyncFunction("stopLoading") { view: TphBrowserView -> view.stop() }.runOnQueue(Queues.MAIN)
      AsyncFunction("loadUrl") { view: TphBrowserView, url: String -> view.load(url) }.runOnQueue(Queues.MAIN)
      AsyncFunction("hideKeyboard") { view: TphBrowserView -> view.hideKeyboard() }.runOnQueue(Queues.MAIN)
      AsyncFunction("scrollFocusedIntoView") { view: TphBrowserView -> view.scrollFocusedIntoView() }.runOnQueue(Queues.MAIN)
      AsyncFunction("evalInTop") { view: TphBrowserView, js: String -> view.evalTop(js) }.runOnQueue(Queues.MAIN)

      OnViewDestroys { view: TphBrowserView -> view.destroy() }
    }
  }
}
