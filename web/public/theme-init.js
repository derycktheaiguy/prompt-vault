// Applies the saved theme before first paint so the page never flashes the wrong
// colors. Loaded as a classic blocking script from the same origin, which the
// strict Content-Security-Policy (script-src 'self') allows. Inline scripts are
// blocked by that policy, so this must stay in its own file.
(function () {
  try {
    var saved = localStorage.getItem("pv_theme") || "dark";
    var isDark =
      saved === "dark" ||
      (saved === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", isDark);
  } catch (e) {
    document.documentElement.classList.add("dark");
  }
})();
