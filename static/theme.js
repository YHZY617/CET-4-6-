/* 主题切换约定（请按此实现，不要改名）：
 *   根节点：html data-theme="notebook" | "light" | "dark"
 *   缺省：notebook（练习本）
 *   持久化键：localStorage["cet-theme"]
 * 建议在 <head>、样式表之前内联一小段同样的读取逻辑，避免已选浅色/夜间时先闪出练习本。
 * 本文件可直接用于页面底部；视觉稿与生产共用这份契约。
 */
(function () {
  var KEY = "cet-theme";
  var ALLOWED = ["notebook", "light", "dark"];

  function normalize(name) {
    return ALLOWED.indexOf(name) >= 0 ? name : "notebook";
  }

  function apply(name, persist) {
    var theme = normalize(name);
    document.documentElement.setAttribute("data-theme", theme);
    if (persist !== false) {
      try { localStorage.setItem(KEY, theme); } catch (e) {}
    }
    document.querySelectorAll("[data-theme-set]").forEach(function (btn) {
      var on = btn.getAttribute("data-theme-set") === theme;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  var params = new URLSearchParams(location.search);
  var fromQuery = params.get("theme");
  var fromStore = null;
  try { fromStore = localStorage.getItem(KEY); } catch (e) {}
  apply(fromQuery || fromStore || "notebook", !fromQuery);

  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-theme-set]");
    if (!btn) return;
    event.preventDefault();
    apply(btn.getAttribute("data-theme-set"), true);
  });

  window.CETTheme = { apply: apply, key: KEY, allowed: ALLOWED };
})();
