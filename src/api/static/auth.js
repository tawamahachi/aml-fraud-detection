/**
 * auth.js — Shared authentication helper for AML Sentinel dashboards.
 *
 * Responsibilities
 * ----------------
 *  1. Store / retrieve the JWT from sessionStorage (cleared on tab close).
 *  2. Patch the global fetch() so every API call automatically carries the
 *     Authorization: Bearer <token> header — no changes needed per-page.
 *  3. Intercept 401 / 403 responses and redirect to the login page.
 *  4. Expose a small AMLAuth API for login, logout, and profile access.
 *
 * Usage
 * -----
 *  Include this script BEFORE any other scripts that call fetch():
 *
 *      <script src="/static/auth.js"></script>
 *
 *  The script self-initialises on load.  If no valid token is found the
 *  browser is immediately redirected to /auth/login.
 */

(function () {
  "use strict";

  // ── Constants ──────────────────────────────────────────────────────────────
  const TOKEN_KEY = "aml_access_token";
  const USER_KEY = "aml_current_user";
  const LOGIN_PATH = "/auth/login";

  // Routes that are allowed WITHOUT a token (the login page itself).
  const PUBLIC_PATHS = [LOGIN_PATH, "/auth/login"];

  // ── Storage helpers ────────────────────────────────────────────────────────

  function saveSession(tokenResponse) {
    sessionStorage.setItem(TOKEN_KEY, tokenResponse.access_token);
    sessionStorage.setItem(
      USER_KEY,
      JSON.stringify({
        username: tokenResponse.username,
        user_id: tokenResponse.user_id,
        role: tokenResponse.role,
        must_change_password: tokenResponse.must_change_password,
        expires_at: Date.now() + tokenResponse.expires_in * 1000,
      })
    );
  }

  function clearSession() {
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(USER_KEY);
  }

  function getToken() {
    return sessionStorage.getItem(TOKEN_KEY);
  }

  function getCurrentUser() {
    const raw = sessionStorage.getItem(USER_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw);
    } catch {
      return null;
    }
  }

  function isTokenExpired() {
    const user = getCurrentUser();
    if (!user || !user.expires_at) return true;
    // Add a 30-second buffer so we redirect before the server rejects us.
    return Date.now() > user.expires_at - 30_000;
  }

  // ── Redirect helpers ───────────────────────────────────────────────────────

  function redirectToLogin(reason) {
    const current = window.location.pathname + window.location.search;
    // Avoid redirect loops: don't redirect if already on the login page.
    if (PUBLIC_PATHS.some((p) => window.location.pathname.startsWith(p))) return;

    const loginUrl =
      LOGIN_PATH +
      "?next=" +
      encodeURIComponent(current) +
      (reason ? "&reason=" + encodeURIComponent(reason) : "");

    window.location.replace(loginUrl);
  }

  // ── Fetch monkey-patch ────────────────────────────────────────────────────
  // We replace the global fetch with a version that:
  //   • Injects Authorization: Bearer <token> on every same-origin /api/ or /auth/ request.
  //   • Handles 401 (token expired / invalid) by clearing session and redirecting.
  //   • Handles 403 (insufficient role) with a user-friendly alert.

  const _originalFetch = window.fetch.bind(window);

  window.fetch = async function (input, init) {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;

    // Only inject auth on relative URLs or same-origin requests.
    const isSameOrigin =
      !url.startsWith("http") ||
      url.startsWith(window.location.origin);

    // Only inject on API / auth paths — not on CDN requests.
    const needsAuth =
      isSameOrigin &&
      (url.includes("/api/") || url.includes("/auth/"));

    if (needsAuth) {
      // Lazily redirect if token is missing or stale before we even try.
      if (!getToken() || isTokenExpired()) {
        clearSession();
        redirectToLogin("session_expired");
        // Return a fake 401 response so call-sites don't crash.
        return new Response(JSON.stringify({ detail: "Session expired." }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        });
      }

      init = init || {};
      init.headers = Object.assign({}, init.headers, {
        Authorization: "Bearer " + getToken(),
      });
    }

    let response;
    try {
      response = await _originalFetch(input, init);
    } catch (networkError) {
      // Network-level failure — let the caller handle it.
      throw networkError;
    }

    // ── Handle 401 ────────────────────────────────────────────────────────
    if (response.status === 401 && needsAuth) {
      clearSession();
      redirectToLogin("unauthorized");
      return response; // Let caller handle if redirect is delayed.
    }

    // ── Handle 403 ────────────────────────────────────────────────────────
    if (response.status === 403 && needsAuth) {
      let detail = "You do not have permission to perform this action.";
      try {
        const cloned = response.clone();
        const body = await cloned.json();
        if (body.detail) detail = body.detail;
      } catch {
        /* ignore */
      }
      _showToast("Access Denied", detail, "error");
      return response;
    }

    return response;
  };

  // ── Toast notification ────────────────────────────────────────────────────
  // Lightweight in-page toast; works even before the dashboard JS loads.

  function _showToast(title, message, type) {
    // Create container on first use.
    let container = document.getElementById("aml-auth-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "aml-auth-toast-container";
      Object.assign(container.style, {
        position: "fixed",
        top: "1rem",
        right: "1rem",
        zIndex: "99999",
        display: "flex",
        flexDirection: "column",
        gap: "0.5rem",
        pointerEvents: "none",
      });
      document.body.appendChild(container);
    }

    const colors = {
      error: { bg: "#2d1a1a", border: "#f43f5e", icon: "✖" },
      warning: { bg: "#2a2010", border: "#facc15", icon: "⚠" },
      info: { bg: "#0e1e2a", border: "#2dd4bf", icon: "ℹ" },
    };
    const { bg, border, icon } = colors[type] || colors.info;

    const toast = document.createElement("div");
    Object.assign(toast.style, {
      background: bg,
      border: `1px solid ${border}`,
      borderRadius: "6px",
      padding: "0.75rem 1rem",
      color: "#e2e8f0",
      fontFamily: "'IBM Plex Mono', monospace",
      fontSize: "0.8rem",
      maxWidth: "340px",
      pointerEvents: "auto",
      opacity: "0",
      transition: "opacity 0.25s ease",
    });
    toast.innerHTML = `<strong style="color:${border}">${icon} ${title}</strong><div style="margin-top:0.3rem;color:#94a3b8">${message}</div>`;

    container.appendChild(toast);

    // Fade in
    requestAnimationFrame(() => {
      toast.style.opacity = "1";
    });

    // Auto-remove after 5 s
    setTimeout(() => {
      toast.style.opacity = "0";
      toast.addEventListener("transitionend", () => toast.remove(), { once: true });
    }, 5000);
  }

  // ── Role-based UI helper ──────────────────────────────────────────────────
  // Call AMLAuth.applyRoleUI() after DOM load to show/hide elements
  // decorated with data-requires-role="SUPER_ADMIN|SENIOR_INVESTIGATOR|ANALYST"

  function applyRoleUI() {
    const user = getCurrentUser();
    if (!user) return;

    const ROLE_RANK = { ANALYST: 1, SENIOR_INVESTIGATOR: 2, SUPER_ADMIN: 3 };
    const myRank = ROLE_RANK[user.role] || 0;

    document.querySelectorAll("[data-requires-role]").forEach((el) => {
      const required = el.getAttribute("data-requires-role");
      const requiredRank = ROLE_RANK[required] || 99;
      if (myRank < requiredRank) {
        el.style.display = "none";
        el.setAttribute("aria-hidden", "true");
      }
    });

    // Populate any element with id="aml-username-display"
    const nameEl = document.getElementById("aml-username-display");
    if (nameEl) nameEl.textContent = user.username;

    // Populate any element with id="aml-role-display"
    const roleEl = document.getElementById("aml-role-display");
    if (roleEl) {
      const labels = {
        SUPER_ADMIN: "Super Admin",
        SENIOR_INVESTIGATOR: "Senior Investigator",
        ANALYST: "Analyst",
      };
      roleEl.textContent = labels[user.role] || user.role;
    }

    // Show must-change-password banner if needed
    if (user.must_change_password) {
      _showPasswordChangeBanner();
    }
  }

  function _showPasswordChangeBanner() {
    if (document.getElementById("aml-pwd-banner")) return;
    const banner = document.createElement("div");
    banner.id = "aml-pwd-banner";
    Object.assign(banner.style, {
      position: "fixed",
      top: "0",
      left: "0",
      right: "0",
      zIndex: "99998",
      background: "#7c2d12",
      color: "#fed7aa",
      fontFamily: "'IBM Plex Mono', monospace",
      fontSize: "0.82rem",
      padding: "0.6rem 1.2rem",
      textAlign: "center",
      borderBottom: "1px solid #fb923c",
    });
    banner.innerHTML =
      '⚠ You are using a temporary password. ' +
      '<a href="/auth/login#change-password" style="color:#fb923c;font-weight:600;text-decoration:underline">' +
      'Change it now</a> before continuing.';
    document.body.prepend(banner);
  }

  // ── Public API ─────────────────────────────────────────────────────────────

  window.AMLAuth = {
    /**
     * Log in with username + password.
     * On success, saves the session and resolves with the TokenResponse.
     * On failure, rejects with the error detail string.
     */
    login: async function (username, password) {
      const res = await _originalFetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });

      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || "Login failed.");
      }

      saveSession(data);
      return data;
    },

    /**
     * Log out: notify the server (audit log), clear local session,
     * and redirect to the login page.
     */
    logout: async function () {
      try {
        await fetch("/auth/logout", { method: "POST" });
      } catch {
        /* ignore network errors on logout */
      }
      clearSession();
      window.location.replace(LOGIN_PATH + "?reason=logged_out");
    },

    /** Return the current user object from sessionStorage, or null. */
    getCurrentUser,

    /** Return true if a valid, non-expired token is present. */
    isAuthenticated: function () {
      return !!getToken() && !isTokenExpired();
    },

    /**
     * Apply data-requires-role visibility rules and populate username/role
     * display elements.  Call this at DOMContentLoaded.
     */
    applyRoleUI,

    /** Show a toast notification manually. */
    showToast: _showToast,

    /** Role constants for convenience in page scripts. */
    Roles: {
      SUPER_ADMIN: "SUPER_ADMIN",
      SENIOR_INVESTIGATOR: "SENIOR_INVESTIGATOR",
      ANALYST: "ANALYST",
    },
  };

  // ── Auto-guard on load ────────────────────────────────────────────────────
  // If the current page is not a public path and there is no valid token,
  // redirect to login immediately — before any page content renders.

  (function _autoGuard() {
    const isPublic = PUBLIC_PATHS.some((p) =>
      window.location.pathname.startsWith(p)
    );
    if (isPublic) return;

    if (!getToken() || isTokenExpired()) {
      clearSession();
      redirectToLogin("no_session");
    }
  })();

  // Apply role-based UI once the DOM is ready.
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", applyRoleUI);
  } else {
    applyRoleUI();
  }
})();
