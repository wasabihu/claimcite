(() => {
  "use strict";

  const GA_MEASUREMENT_ID = "G-XSC4JX5QQJ";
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

  function initAnalytics() {
    const host = window.location.hostname;
    if (
      !host ||
      host === "localhost" ||
      host === "127.0.0.1" ||
      host === "::1" ||
      host.endsWith(".local") ||
      window.location.protocol === "file:"
    ) {
      return;
    }
    if (navigator.globalPrivacyControl === true || navigator.doNotTrack === "1") {
      return;
    }
    if (document.querySelector('script[data-claimcite-ga="1"]')) return;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function gtag() {
      window.dataLayer.push(arguments);
    };
    window.gtag("js", new Date());
    window.gtag("config", GA_MEASUREMENT_ID, { anonymize_ip: true });
    const s = document.createElement("script");
    s.async = true;
    s.dataset.claimciteGa = "1";
    s.src = `https://www.googletagmanager.com/gtag/js?id=${GA_MEASUREMENT_ID}`;
    document.head.appendChild(s);

    const metaClarity =
      document.querySelector('meta[name="clarity-project-id"]')?.getAttribute("content") || "";
    const clarityId = String(window.CLAIMCITE_CLARITY_ID || metaClarity).trim();
    if (
      /^[a-zA-Z0-9]{6,20}$/.test(clarityId) &&
      !document.querySelector('script[data-claimcite-clarity="1"]')
    ) {
      window.clarity =
        window.clarity ||
        function clarity() {
          (window.clarity.q = window.clarity.q || []).push(arguments);
        };
      const cs = document.createElement("script");
      cs.async = true;
      cs.dataset.claimciteClarity = "1";
      cs.src = `https://www.clarity.ms/tag/${clarityId}`;
      document.head.appendChild(cs);
    }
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

  // Optional live Creem checkout URL binding for Pricing tier buttons (safe HTTPS only).
  const checkoutMap = window.CLAIMCITE_CHECKOUT;
  if (checkoutMap && typeof checkoutMap === "object") {
    document.querySelectorAll("a[data-creem-tier]").forEach((link) => {
      const tier = link.getAttribute("data-creem-tier");
      const url = tier ? String(checkoutMap[tier] || "").trim() : "";
      if (/^https:\/\/(?:www\.)?creem\.io\/product\/[A-Za-z0-9_?=&%-]+$/.test(url)) {
        link.setAttribute("href", url);
        link.setAttribute("target", "_blank");
        link.setAttribute("rel", "noopener noreferrer");
      }
    });
  }

  initAnalytics();
})();
