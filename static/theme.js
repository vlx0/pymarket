(function () {
  var KEY = "pymarket-theme";
  var root = document.documentElement;
  var buttons = document.querySelectorAll("[data-theme-choice]");

  function current() {
    return root.getAttribute("data-theme") || "system";
  }

  function apply(theme) {
    if (theme !== "light" && theme !== "dark" && theme !== "system") {
      theme = "system";
    }
    root.setAttribute("data-theme", theme);
    try {
      localStorage.setItem(KEY, theme);
    } catch (e) {}
    buttons.forEach(function (btn) {
      btn.classList.toggle("is-active", btn.getAttribute("data-theme-choice") === theme);
    });
  }

  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      apply(btn.getAttribute("data-theme-choice"));
    });
  });

  apply(current());
})();
