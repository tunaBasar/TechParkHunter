/**
 * Eklenti paketi girişi: önce Port taşıyıcısı, sonra motor. Çerçevede tek kez kurulur
 * (yeniden enjeksiyonda `window.__tphEngine` korur). Derleme: extension/scripts/build-engine.mjs.
 */
import "./port-install";
import "../index";
