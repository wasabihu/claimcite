(() => {
  "use strict";

  const themeBtn = document.getElementById("themeToggle");
  const themeLabel = document.getElementById("themeLabel");

  function effectiveTheme() {
    const explicit = document.documentElement.getAttribute("data-theme");
    if (explicit === "dark" || explicit === "light") return explicit;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function syncThemeLabel() {
    const label = effectiveTheme() === "dark" ? "Light" : "Dark";
    if (themeLabel) themeLabel.textContent = label;
    else if (themeBtn) themeBtn.textContent = label;
  }

  try {
    const saved = sessionStorage.getItem("claimcite-theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (err) {
    // Ignore restricted storage contexts and keep system theme preference.
    void err;
  }

  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = effectiveTheme() === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try {
        sessionStorage.setItem("claimcite-theme", next);
      } catch (err) {
        // Ignore restricted storage contexts; attribute on documentElement still applies.
        void err;
      }
      syncThemeLabel();
    });
    syncThemeLabel();
  }

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = btn.getAttribute("data-copy");
      if (!text) return;
      const prev = btn.textContent;
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "Copied";
      } catch (err) {
        void err;
        btn.textContent = "Copy failed";
      }
      setTimeout(() => {
        btn.textContent = prev;
      }, 1400);
    });
  });
})();
