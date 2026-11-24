// Profile Dropdown Menu & Authentication Handler
(function () {
    let currentAuthState = null;
    const REMEMBERED_STORAGE_KEY = "zorva_remembered_accounts";

    // Ensure scoped navbar authentication styles are injected
    if (!document.getElementById("mkt-nav-auth-styles")) {
        const styleEl = document.createElement("style");
        styleEl.id = "mkt-nav-auth-styles";
        styleEl.textContent = `
            .mkt-nav-actions.is-authenticated .mkt-nav-login,
            .mkt-nav-actions.is-authenticated > a.mkt-btn-primary {
                display: none !important;
            }
        `;
        document.head.appendChild(styleEl);
    }

    // Non-sensitive Remembered Accounts Storage Helper
    const ZorvaRemembered = {
        get: function () {
            try {
                const raw = localStorage.getItem(REMEMBERED_STORAGE_KEY);
                if (!raw) return [];
                const parsed = JSON.parse(raw);
                return Array.isArray(parsed) ? parsed : [];
            } catch (e) {
                return [];
            }
        },
        save: function (userData) {
            if (!userData || !userData.is_signed_in) return;
            try {
                const id = userData.id || userData.account_id;
                const email = userData.email;
                if (!id && !email) return;

                let accounts = this.get();
                const name = userData.full_name || (email ? email.split("@")[0] : "User");
                const accountEntry = {
                    id: id || email,
                    email: email || "",
                    full_name: name,
                    last_active: Date.now()
                };

                const existingIndex = accounts.findIndex(acc => (id && acc.id === id) || (email && acc.email === email));
                if (existingIndex >= 0) {
                    accounts[existingIndex] = { ...accounts[existingIndex], ...accountEntry };
                } else {
                    accounts.push(accountEntry);
                }
                localStorage.setItem(REMEMBERED_STORAGE_KEY, JSON.stringify(accounts));
            } catch (err) {
                console.debug("Could not save remembered account:", err);
            }
        },
        remove: function (accountIdOrEmail) {
            try {
                let accounts = this.get();
                accounts = accounts.filter(acc => acc.id !== accountIdOrEmail && acc.email !== accountIdOrEmail);
                localStorage.setItem(REMEMBERED_STORAGE_KEY, JSON.stringify(accounts));
                return accounts;
            } catch (err) {
                console.debug("Could not remove remembered account:", err);
                return [];
            }
        }
    };
    window.ZorvaRemembered = ZorvaRemembered;

    async function checkAuthStatus() {
        try {
            const res = await fetch("/system/auth-status", { cache: "no-store" });
            if (res.ok) {
                const data = await res.json();
                return data;
            }
        } catch (e) {
            console.debug("Could not fetch auth status:", e);
        }
        return { is_signed_in: false };
    }

    function updateDropdownUI(data) {
        currentAuthState = data;
        const isAuth = Boolean(data && data.is_signed_in);
        const authViews = document.querySelectorAll(".mkt-profile-auth-view");
        const guestViews = document.querySelectorAll(".mkt-profile-guest-view");

        // 1. Precise Navbar Authentication Visibility
        document.querySelectorAll(".mkt-nav-actions").forEach(container => {
            if (isAuth) {
                container.classList.add("is-authenticated");
            } else {
                container.classList.remove("is-authenticated");
            }
        });

        // Targeted exact selectors display control
        document.querySelectorAll(".mkt-nav-actions .mkt-nav-login").forEach(el => {
            el.style.display = isAuth ? "none" : "";
        });
        document.querySelectorAll(".mkt-nav-actions > a.mkt-btn-primary").forEach(el => {
            el.style.display = isAuth ? "none" : "";
        });

        // 2. Dropdown & Profile View Updates
        if (isAuth) {
            const name = data.full_name || (data.email ? data.email.split("@")[0] : "User");
            const email = data.email || "";

            document.querySelectorAll(".mkt-profile-name").forEach(el => {
                el.textContent = name;
            });
            document.querySelectorAll(".mkt-profile-email").forEach(el => {
                el.textContent = email;
            });

            authViews.forEach(v => {
                v.style.display = "block";
            });
            guestViews.forEach(v => {
                v.style.display = "none";
            });

            // Automatically remember non-sensitive account metadata in localStorage
            ZorvaRemembered.save(data);

            // Update legacy elements if present on /profile
            const pageName = document.getElementById("profile-page-name");
            const pageEmail = document.getElementById("profile-page-email");
            const pageAccountId = document.getElementById("profile-page-account-id");
            if (pageName) pageName.textContent = name;
            if (pageEmail) pageEmail.textContent = email;
            if (pageAccountId && (data.account_id || data.id)) {
                pageAccountId.textContent = data.account_id || data.id;
            }

            // Pre-fill Zoom and Teams guest display names with user's full name if on bot dashboard
            const zoomInput = document.getElementById("zoom-display-name");
            const teamsInput = document.getElementById("teams-display-name");
            if (zoomInput && (!zoomInput.value || zoomInput.value === "AI Meeting Bot")) {
                zoomInput.value = name;
            }
            if (teamsInput && (!teamsInput.value || teamsInput.value === "AI Meeting Bot")) {
                teamsInput.value = name;
            }
        } else {
            authViews.forEach(v => {
                v.style.display = "none";
            });
            guestViews.forEach(v => {
                v.style.display = "block";
            });
        }
    }

    async function refreshAuth() {
        const data = await checkAuthStatus();
        updateDropdownUI(data);
        return data;
    }

    function initProfileMenu() {
        const btn = document.getElementById("mkt-profile-btn");
        const dropdown = document.getElementById("mkt-profile-dropdown");
        if (!btn || !dropdown) return;

        function adjustPosition() {
            dropdown.style.left = "";
            dropdown.style.right = "0px";
            const rect = dropdown.getBoundingClientRect();
            if (rect.left < 12) {
                const shift = 12 - rect.left;
                dropdown.style.right = `${-shift}px`;
            }
            const updatedRect = dropdown.getBoundingClientRect();
            if (updatedRect.right > window.innerWidth - 12) {
                const overflowRight = updatedRect.right - (window.innerWidth - 12);
                dropdown.style.right = `${overflowRight}px`;
            }
        }

        function openMenu() {
            dropdown.classList.add("open");
            dropdown.setAttribute("aria-hidden", "false");
            btn.setAttribute("aria-expanded", "true");
            adjustPosition();
        }

        function closeMenu() {
            dropdown.classList.remove("open");
            dropdown.setAttribute("aria-hidden", "true");
            btn.setAttribute("aria-expanded", "false");
        }

        function toggleMenu(e) {
            e.preventDefault();
            e.stopPropagation();
            if (dropdown.classList.contains("open")) {
                closeMenu();
            } else {
                openMenu();
            }
        }

        btn.addEventListener("click", toggleMenu);

        // Outside click closes menu
        document.addEventListener("click", (e) => {
            if (!dropdown.contains(e.target) && !btn.contains(e.target)) {
                closeMenu();
            }
        });

        // Escape key closes menu
        document.addEventListener("keydown", (e) => {
            if (e.key === "Escape" && dropdown.classList.contains("open")) {
                closeMenu();
                btn.focus();
            }
        });

        // Logout handling
        const logoutBtns = document.querySelectorAll(".mkt-profile-item-logout, #mkt-profile-logout-btn");
        logoutBtns.forEach(logoutBtn => {
            logoutBtn.addEventListener("click", async (e) => {
                e.preventDefault();
                e.stopPropagation();
                closeMenu();
                try {
                    await fetch("/system/logout", { method: "POST" });
                } catch (err) {
                    console.error("Logout request error:", err);
                }
                document.cookie = "zorva_auth_session=logged_out; path=/; max-age=86400";
                updateDropdownUI({ is_signed_in: false });

                if (typeof showToast === "function") {
                    showToast("You have signed out.", "info");
                }

                if (typeof loadPreviousMeetings === "function") {
                    loadPreviousMeetings();
                }

                if (window.location.pathname === "/profile") {
                    window.location.href = "/login";
                }
            });
        });

        // Initial check and synchronization
        refreshAuth();
    }

    window.ZorvaAuth = {
        refresh: refreshAuth,
        getState: () => currentAuthState,
        setUI: updateDropdownUI
    };

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initProfileMenu);
    } else {
        initProfileMenu();
    }
})();
