// Profile Page Controller (Stage 1 UI)
(function () {
    let currentAuth = null;

    function getAvatarInitial(name, email) {
        if (name && name.trim().length > 0) {
            return name.trim().charAt(0).toUpperCase();
        }
        if (email && email.trim().length > 0) {
            return email.trim().charAt(0).toUpperCase();
        }
        return "U";
    }

    function renderRememberedAccounts() {
        const container = document.getElementById("profile-remembered-container");
        if (!container) return;

        const accounts = (window.ZorvaRemembered && typeof window.ZorvaRemembered.get === "function")
            ? window.ZorvaRemembered.get()
            : [];

        if (accounts.length === 0) {
            container.innerHTML = `
                <div class="profile-empty-accounts">
                    No accounts remembered on this device.
                </div>
            `;
            return;
        }

        const currentId = currentAuth && (currentAuth.id || currentAuth.account_id);
        const currentEmail = currentAuth && currentAuth.email;

        let html = '<div class="profile-remembered-list">';
        accounts.forEach(acc => {
            const isCurrent = (currentId && acc.id === currentId) || (currentEmail && acc.email === currentEmail);
            const initial = getAvatarInitial(acc.full_name, acc.email);
            const displayName = acc.full_name || (acc.email ? acc.email.split("@")[0] : "User");

            html += `
                <div class="profile-account-item ${isCurrent ? 'is-current' : ''}">
                    <div class="profile-account-info">
                        <div class="profile-account-avatar-sm">${escapeHtml(initial)}</div>
                        <div class="profile-account-meta">
                            <span class="profile-account-name">${escapeHtml(displayName)}</span>
                            <span class="profile-account-email">${escapeHtml(acc.email || '')}</span>
                        </div>
                    </div>
                    <div class="profile-account-actions">
                        ${isCurrent
                            ? '<span class="profile-badge-active">Active</span>'
                            : `<a href="/login?email=${encodeURIComponent(acc.email || '')}" class="mkt-btn mkt-btn-sm mkt-btn-secondary">Switch</a>
                               <button type="button" class="profile-btn-remove" data-id="${escapeHtml(acc.id)}" title="Remove from device" aria-label="Remove account from device">
                                   <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                                       <line x1="18" y1="6" x2="6" y2="18"></line>
                                       <line x1="6" y1="6" x2="18" y2="18"></line>
                                   </svg>
                               </button>`
                        }
                    </div>
                </div>
            `;
        });
        html += '</div>';

        container.innerHTML = html;

        // Wire remove buttons
        container.querySelectorAll(".profile-btn-remove").forEach(btn => {
            btn.addEventListener("click", (e) => {
                e.preventDefault();
                const accId = btn.getAttribute("data-id");
                if (accId && window.ZorvaRemembered && typeof window.ZorvaRemembered.remove === "function") {
                    window.ZorvaRemembered.remove(accId);
                    renderRememberedAccounts();
                }
            });
        });
    }

    function populateProfileData(authData) {
        currentAuth = authData;

        const name = (authData && authData.full_name) || (authData && authData.email ? authData.email.split("@")[0] : "Default User");
        const email = (authData && authData.email) || "user@local.app";
        const accountId = (authData && (authData.id || authData.account_id)) || "default_user";

        // Overview
        const overviewName = document.getElementById("profile-overview-name");
        const overviewEmail = document.getElementById("profile-overview-email");
        const overviewAvatar = document.getElementById("profile-overview-avatar");

        if (overviewName) overviewName.textContent = name;
        if (overviewEmail) overviewEmail.textContent = email;
        if (overviewAvatar) overviewAvatar.textContent = getAvatarInitial(name, email);

        // Inputs
        const inputName = document.getElementById("profile-input-fullname");
        const inputEmail = document.getElementById("profile-input-email");
        const inputId = document.getElementById("profile-input-id");

        if (inputName) inputName.value = name;
        if (inputEmail) inputEmail.value = email;
        if (inputId) inputId.value = accountId;

        // Render Remembered Accounts
        renderRememberedAccounts();
    }

    function initProfileUI() {
        // Save Changes Button (Functional - Stage 2)
        const saveBtn = document.getElementById("profile-btn-save");
        const saveHint = document.getElementById("profile-save-hint");
        const inputNameEl = document.getElementById("profile-input-fullname");

        if (saveBtn) {
            saveBtn.addEventListener("click", async (e) => {
                e.preventDefault();
                const rawName = inputNameEl ? inputNameEl.value : "";
                const cleanName = rawName.trim();

                // Validation
                if (!cleanName) {
                    if (saveHint) {
                        saveHint.style.display = "inline-block";
                        saveHint.style.color = "#f87171";
                        saveHint.textContent = "Full name cannot be empty or only spaces.";
                    }
                    if (inputNameEl) inputNameEl.focus();
                    return;
                }

                if (cleanName.length > 100) {
                    if (saveHint) {
                        saveHint.style.display = "inline-block";
                        saveHint.style.color = "#f87171";
                        saveHint.textContent = "Full name cannot exceed 100 characters.";
                    }
                    return;
                }

                saveBtn.disabled = true;
                const originalText = saveBtn.textContent;
                saveBtn.textContent = "Saving...";

                try {
                    const res = await fetch("/system/profile", {
                        method: "PATCH",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ full_name: cleanName })
                    });
                    const data = await res.json();

                    if (!res.ok) {
                        const errorMsg = data.detail || "Failed to update profile name.";
                        if (saveHint) {
                            saveHint.style.display = "inline-block";
                            saveHint.style.color = "#f87171";
                            saveHint.textContent = errorMsg;
                        }
                        return;
                    }

                    // Success
                    if (inputNameEl) inputNameEl.value = data.full_name;
                    const overviewName = document.getElementById("profile-overview-name");
                    const overviewAvatar = document.getElementById("profile-overview-avatar");
                    if (overviewName) overviewName.textContent = data.full_name;
                    if (overviewAvatar) overviewAvatar.textContent = getAvatarInitial(data.full_name, data.email);

                    if (saveHint) {
                        saveHint.style.display = "inline-block";
                        saveHint.style.color = "#4ade80";
                        saveHint.textContent = "Profile name saved successfully.";
                        setTimeout(() => {
                            if (saveHint) saveHint.style.display = "none";
                        }, 4000);
                    }

                    // Synchronize ZorvaAuth and Remembered Accounts
                    if (window.ZorvaAuth && typeof window.ZorvaAuth.refresh === "function") {
                        const updatedAuth = await window.ZorvaAuth.refresh();
                        currentAuth = updatedAuth;
                        renderRememberedAccounts();
                    }
                } catch (err) {
                    console.error("Profile update error:", err);
                    if (saveHint) {
                        saveHint.style.display = "inline-block";
                        saveHint.style.color = "#f87171";
                        saveHint.textContent = "Connection error while saving. Please try again.";
                    }
                } finally {
                    saveBtn.disabled = false;
                    saveBtn.textContent = originalText;
                }
            });
        }

        // Fetch auth status and populate
        if (window.ZorvaAuth && typeof window.ZorvaAuth.refresh === "function") {
            window.ZorvaAuth.refresh().then(data => {
                populateProfileData(data);
            });
        }
    }

    function escapeHtml(str) {
        if (!str) return "";
        return String(str)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#039;");
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initProfileUI);
    } else {
        initProfileUI();
    }
})();

