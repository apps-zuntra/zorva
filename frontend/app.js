// State management
let activeMeetingId = null;
let selectedMeetingId = null;
let pollTimer = null;
let allMeetings = [];
let isDemoMode = false;

const PIPELINE_ORDER = [
    "LAUNCHING_BROWSER",
    "OPENING_MEET",
    "PRE_JOIN",
    "JOINING",
    "IN_MEETING",
    "RECORDING",
    "MEETING_ENDED",
    "TRANSCRIBING",
    "GENERATING_NOTES",
    "GENERATING_SUMMARY",
    "COMPLETED"
];

// DOM Elements
const meetForm = document.getElementById("meet-form");
const platformSelect = document.getElementById("platform-select");
const googleMeetFields = document.getElementById("google-meet-fields");
const zoomFields = document.getElementById("zoom-fields");
const meetUrlInput = document.getElementById("meet-url");
const zoomMeetingIdInput = document.getElementById("zoom-meeting-id");
const zoomPasscodeInput = document.getElementById("zoom-passcode");
const zoomDisplayNameInput = document.getElementById("zoom-display-name");
const teamsFields = document.getElementById("teams-fields");
const teamsUrlInput = document.getElementById("teams-url");
const teamsDisplayNameInput = document.getElementById("teams-display-name");
const stepOpeningMeetLabel = document.getElementById("step-opening-meet-label");
const btnStartLabel = document.getElementById("btn-start-label");
const formDesc = document.getElementById("form-desc");
const btnStart = document.getElementById("btn-start");
const btnStop = document.getElementById("btn-stop");
const formError = document.getElementById("form-error");
const activeBadge = document.getElementById("active-badge");
const metaMeetingId = document.getElementById("meta-meeting-id");
const metaMeetUrl = document.getElementById("meta-meet-url");
const meetingsList = document.getElementById("meetings-list");
const btnRefreshHistory = document.getElementById("btn-refresh-history");
const meetingsSearch = document.getElementById("meetings-search");

// Auth Warning Elements
const authWarningBox = document.getElementById("auth-warning-box");
const btnAuthNow = document.getElementById("btn-auth-now");
const btnProceedGuest = document.getElementById("btn-proceed-guest");
const btnGoogleAuth = document.getElementById("btn-google-auth");
let isGoogleSignedIn = false;
let bypassAuthWarning = false;

// Toolbar & Audio Elements
const meetingToolbar = document.getElementById("meeting-toolbar");
const toolbarMeetingTitle = document.getElementById("toolbar-meeting-title");
const btnReprocess = document.getElementById("btn-reprocess");
const btnExportDropdown = document.getElementById("btn-export-dropdown");
const exportMenu = document.getElementById("export-menu");
const audioPlayerCard = document.getElementById("audio-player-card");
const meetingAudioPlayer = document.getElementById("meeting-audio-player");
const audioDownloadLink = document.getElementById("audio-download-link");

// Tab Elements
const tabBtns = document.querySelectorAll(".tab-btn");
const tabPanes = document.querySelectorAll(".tab-pane");
const summaryContent = document.getElementById("summary-content");
const notesContent = document.getElementById("notes-content");
const transcriptContent = document.getElementById("transcript-content");

// Copy Buttons
const btnCopySummary = document.getElementById("btn-copy-summary");
const btnCopyNotes = document.getElementById("btn-copy-notes");
const btnCopyTranscript = document.getElementById("btn-copy-transcript");

// System Pills
const pillAudio = document.getElementById("pill-audio");
const pillWhisper = document.getElementById("pill-whisper");
const pillOllama = document.getElementById("pill-ollama");
const pillServer = document.getElementById("pill-server");

// Initialize on page load
document.addEventListener("DOMContentLoaded", () => {
    initTabs();
    loadSystemDiagnostics();
    loadPreviousMeetings();

    meetForm.addEventListener("submit", handleStartMeeting);
    btnStop.addEventListener("click", handleStopMeeting);
    btnRefreshHistory.addEventListener("click", loadPreviousMeetings);
    
    if (platformSelect) {
        platformSelect.addEventListener("change", handlePlatformChange);
    }
    
    if (meetingsSearch) {
        meetingsSearch.addEventListener("input", handleSearchMeetings);
    }

    if (btnExportDropdown && exportMenu) {
        btnExportDropdown.addEventListener("click", (e) => {
            e.stopPropagation();
            exportMenu.classList.toggle("show");
        });
        document.addEventListener("click", () => exportMenu.classList.remove("show"));
        exportMenu.querySelectorAll(".dropdown-item").forEach(item => {
            item.addEventListener("click", handleExportClick);
        });
    }

    if (btnReprocess) {
        btnReprocess.addEventListener("click", handleReprocessMeeting);
    }

    // Copy event listeners
    if (btnCopySummary) btnCopySummary.addEventListener("click", () => copyText(summaryContent.innerText, "Summary copied to clipboard!"));
    if (btnCopyNotes) btnCopyNotes.addEventListener("click", () => copyText(notesContent.innerText, "Meeting Notes copied to clipboard!"));
    if (btnCopyTranscript) btnCopyTranscript.addEventListener("click", () => copyText(transcriptContent.innerText, "Transcript copied to clipboard!"));

    // Google Sign-In Actions
    if (btnGoogleAuth) {
        btnGoogleAuth.addEventListener("click", handleOpenAuthBrowser);
    }
    if (btnAuthNow) {
        btnAuthNow.addEventListener("click", handleOpenAuthBrowser);
    }
    if (btnProceedGuest) {
        btnProceedGuest.addEventListener("click", () => {
            if (authWarningBox) authWarningBox.classList.add("hidden");
            bypassAuthWarning = true;
            showToast("Proceeding as guest. Note: Host must admit guest bot.", "info");
            meetForm.requestSubmit();
        });
    }
});

async function handleOpenAuthBrowser() {
    if (btnGoogleAuth) btnGoogleAuth.textContent = "Opening Chrome...";
    try {
        const res = await fetch("/meetings/auth-browser", { method: "POST" });
        const data = await res.json();
        showToast("Chrome opened! Sign into Google in that window.", "info");
        
        // Periodically check if sign-in completes
        let checksLeft = 20;
        const checkTimer = setInterval(async () => {
            checksLeft--;
            const authRes = await fetch("/system/auth-status");
            if (authRes.ok) {
                const authData = await authRes.json();
                if (authData.is_signed_in) {
                    clearInterval(checkTimer);
                    loadSystemDiagnostics();
                    if (authWarningBox) authWarningBox.classList.add("hidden");
                    showToast(`Signed in successfully as ${authData.email}!`, "success");
                }
            }
            if (checksLeft <= 0) clearInterval(checkTimer);
        }, 3000);
    } catch (e) {
        showToast("Failed to launch auth browser: " + e.message, "error");
    } finally {
        setTimeout(loadSystemDiagnostics, 1500);
    }
}

// Tab switching
function initTabs() {
    tabBtns.forEach(btn => {
        btn.addEventListener("click", () => {
            const targetTab = btn.getAttribute("data-tab");
            tabBtns.forEach(b => b.classList.remove("active"));
            tabPanes.forEach(p => p.classList.remove("active"));
            btn.classList.add("active");
            document.getElementById(targetTab).classList.add("active");
        });
    });
}

// Simple Client-side Markdown to HTML renderer
function renderMarkdown(mdText) {
    if (!mdText) return '<div class="empty-state">No content available.</div>';
    
    let html = mdText
        // Headers
        .replace(/^### (.*$)/gim, '<h3>$1</h3>')
        .replace(/^## (.*$)/gim, '<h2>$1</h2>')
        .replace(/^# (.*$)/gim, '<h2>$1</h2>')
        // Bold & Italic
        .replace(/\*\*(.*?)\*\*/gim, '<strong>$1</strong>')
        .replace(/\*(.*?)\*/gim, '<em>$1</em>')
        // Horizontal Rules
        .replace(/^---$/gim, '<hr />')
        // Checkbox items
        .replace(/^- \[ \] (.*$)/gim, '<li style="list-style: none;">⬜ $1</li>')
        .replace(/^- \[x\] (.*$)/gim, '<li style="list-style: none;">✅ $1</li>')
        // List items
        .replace(/^\- (.*$)/gim, '<li>$1</li>')
        // Line breaks
        .replace(/\n\n/gim, '<br />');

    return html;
}

// System diagnostics
async function loadSystemDiagnostics() {
    try {
        const res = await fetch("/system/status");
        if (res.ok) {
            const data = await res.json();
            
            // Google Auth Status
            if (data.google_auth && data.google_auth.is_signed_in) {
                isGoogleSignedIn = true;
                if (btnGoogleAuth) {
                    btnGoogleAuth.className = "pill pill-auth pill-signed-in";
                    const shortName = data.google_auth.email ? data.google_auth.email.split("@")[0] : "Google";
                    btnGoogleAuth.textContent = `✓ Signed In: ${shortName}`;
                    btnGoogleAuth.title = `Google Account: ${data.google_auth.email} (${data.google_auth.full_name || ''})\nClick to open Chrome and manage account.`;
                }
                if (authWarningBox) {
                    authWarningBox.classList.add("hidden");
                }
            } else {
                isGoogleSignedIn = false;
                if (btnGoogleAuth) {
                    btnGoogleAuth.className = "pill pill-auth pill-not-signed-in";
                    btnGoogleAuth.textContent = "⚠️ Sign In to Google";
                    btnGoogleAuth.title = "Not signed into Google. Google Meet may deny guest bot access. Click to sign in.";
                }
            }

            // Ollama / LLM status (if pill is present)
            if (pillOllama && data.ollama) {
                if (data.ollama.online) {
                    pillOllama.className = "pill pill-online";
                    pillOllama.textContent = `LLM: ${data.ollama.target_model}`;
                    pillOllama.title = `Ollama Online (${data.ollama.available_models.length} models available)`;
                } else {
                    pillOllama.className = "pill pill-info";
                    pillOllama.textContent = "LLM: Template Fallback";
                    pillOllama.title = "Ollama daemon offline. Running template fallback mode.";
                }
            }

            // Audio loopback (if pill is present)
            if (pillAudio && data.audio) {
                if (data.audio.loopback_available) {
                    pillAudio.className = "pill pill-online";
                    pillAudio.textContent = "Audio: System Capture Ready";
                    pillAudio.title = `Loopback device: ${data.audio.device_name}`;
                } else {
                    pillAudio.className = "pill pill-info";
                    pillAudio.textContent = "Audio: System Capture";
                }
            }

            // Whisper (if pill is present)
            if (pillWhisper && data.whisper) {
                pillWhisper.className = "pill pill-online";
                pillWhisper.textContent = "STT: Speech-to-Text Active";
            }
            
            if (pillServer) {
                pillServer.className = "pill pill-online";
                pillServer.textContent = "Server: Online";
            }
        }
    } catch (e) {
        console.warn("Diagnostics check failed:", e);
    }
}

function handlePlatformChange() {
    const platform = platformSelect ? platformSelect.value : "GOOGLE_MEET";
    hideError();
    if (googleMeetFields) googleMeetFields.classList.add("hidden");
    if (zoomFields) zoomFields.classList.add("hidden");
    if (teamsFields) teamsFields.classList.add("hidden");
    if (authWarningBox) authWarningBox.classList.add("hidden");

    if (platform === "ZOOM") {
        if (zoomFields) zoomFields.classList.remove("hidden");
        if (btnStartLabel) btnStartLabel.textContent = "Join Zoom Meeting";
        if (formDesc) formDesc.textContent = "Enter Zoom Meeting ID and Passcode to launch the local automated assistant.";
        if (stepOpeningMeetLabel) stepOpeningMeetLabel.textContent = "Opening Zoom";
    } else if (platform === "TEAMS") {
        if (teamsFields) teamsFields.classList.remove("hidden");
        if (btnStartLabel) btnStartLabel.textContent = "Join Teams Meeting";
        if (formDesc) formDesc.textContent = "Enter Teams Meeting Link and Display Name to launch the local automated assistant.";
        if (stepOpeningMeetLabel) stepOpeningMeetLabel.textContent = "Opening Microsoft Teams";
    } else {
        if (googleMeetFields) googleMeetFields.classList.remove("hidden");
        if (btnStartLabel) btnStartLabel.textContent = "Start Meeting Bot";
        if (formDesc) formDesc.textContent = "Enter a Google Meet link to launch the local automated assistant.";
        if (stepOpeningMeetLabel) stepOpeningMeetLabel.textContent = "Opening Google Meet";
    }
}

// Start meeting workflow
async function handleStartMeeting(e) {
    e.preventDefault();
    hideError();

    const platform = platformSelect ? platformSelect.value : "GOOGLE_MEET";
    let requestPayload = {};

    if (platform === "ZOOM") {
        const meetingId = zoomMeetingIdInput ? zoomMeetingIdInput.value.trim() : "";
        const passcode = zoomPasscodeInput ? zoomPasscodeInput.value.trim() : "";
        const displayName = zoomDisplayNameInput ? zoomDisplayNameInput.value.trim() : "AI Meeting Bot";

        if (!meetingId) {
            showError("Please enter a Zoom Meeting ID.");
            return;
        }
        if (!passcode) {
            showError("Please enter a Zoom Passcode.");
            return;
        }
        if (!displayName) {
            showError("Please enter a Display Name.");
            return;
        }

        requestPayload = {
            platform: "ZOOM",
            meeting_id: meetingId,
            passcode: passcode,
            display_name: displayName,
        };
    } else if (platform === "TEAMS") {
        const teamsUrl = teamsUrlInput ? teamsUrlInput.value.trim() : "";
        const displayName = teamsDisplayNameInput ? teamsDisplayNameInput.value.trim() : "AI Meeting Bot";

        if (!teamsUrl) {
            showError("Please enter a Microsoft Teams meeting link.");
            return;
        }
        if (!displayName) {
            showError("Please enter a Display Name.");
            return;
        }

        requestPayload = {
            platform: "TEAMS",
            meet_url: teamsUrl,
            display_name: displayName,
        };
    } else {
        const meetUrl = meetUrlInput.value.trim();
        if (!meetUrl) {
            showError("Please enter a Google Meet link.");
            return;
        }

        // Google Sign-In prompt check
        if (!isGoogleSignedIn && !bypassAuthWarning) {
            if (authWarningBox) {
                authWarningBox.classList.remove("hidden");
                authWarningBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
            }
            showToast("Please sign in to Google before starting the bot to avoid being blocked by Google Meet.", "warning");
            return;
        }

        // Reset bypass flag for subsequent runs
        bypassAuthWarning = false;

        requestPayload = {
            platform: "GOOGLE_MEET",
            meet_url: meetUrl,
        };
    }

    try {
        btnStart.disabled = true;
        btnStart.textContent = "Creating...";
        clearArtifactsUI();

        // 1. Create meeting record
        const createRes = await fetch("/meetings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(requestPayload),
        });

        if (!createRes.ok) {
            const err = await createRes.json();
            throw new Error(err.detail || "Failed to create meeting.");
        }

        const meeting = await createRes.json();
        activeMeetingId = meeting.id;
        selectedMeetingId = meeting.id;

        // 2. Start meeting bot execution
        const startRes = await fetch(`/meetings/${meeting.id}/start`, { method: "POST" });
        if (!startRes.ok) {
            const err = await startRes.json();
            throw new Error(err.detail || "Failed to start meeting bot.");
        }

        let displayLabel = meeting.meet_url || "Meeting Active";
        if (platform === "ZOOM") displayLabel = `Zoom: ${requestPayload.meeting_id}`;
        else if (platform === "TEAMS") displayLabel = `Teams: ${requestPayload.meet_url}`;

        updateActiveMeetingUI(meeting.id, displayLabel, "LAUNCHING_BROWSER");
        btnStop.disabled = false;
        btnStart.textContent = "Bot Running";
        showToast("Bot launched successfully!", "success");

        // Start status polling
        startPolling(meeting.id);

    } catch (err) {
        showError(err.message);
        btnStart.disabled = false;
        let defaultLabel = "Start Meeting Bot";
        if (platform === "ZOOM") defaultLabel = "Join Zoom Meeting";
        else if (platform === "TEAMS") defaultLabel = "Join Teams Meeting";
        btnStart.innerHTML = `<span class="btn-icon">▶</span> <span id="btn-start-label">${defaultLabel}</span>`;
    }
}

// Stop meeting workflow
async function handleStopMeeting() {
    if (!activeMeetingId) return;

    try {
        btnStop.disabled = true;
        btnStop.textContent = "Stopping...";

        const res = await fetch(`/meetings/${activeMeetingId}/stop`, { method: "POST" });
        if (res.ok) {
            showToast("Meeting is stopped", "info");
        }
    } catch (err) {
        showError("Failed to stop meeting: " + err.message);
    }
}

// Status Polling
function startPolling(meetingId) {
    if (pollTimer) clearInterval(pollTimer);

    pollTimer = setInterval(async () => {
        try {
            const res = await fetch(`/meetings/${meetingId}`);
            if (!res.ok) return;

            const meeting = await res.json();
            updatePipelineUI(meeting.status);

            // If terminal state reached
            const terminalStates = ["COMPLETED", "ERROR", "STOPPED"];
            if (terminalStates.includes(meeting.status)) {
                clearInterval(pollTimer);
                pollTimer = null;
                btnStart.disabled = false;
                btnStart.innerHTML = '<span class="btn-icon">▶</span> Start Meeting Bot';
                btnStop.disabled = true;
                btnStop.innerHTML = '<span class="btn-icon">■</span> Stop Bot';

                if (meeting.status === "ERROR") {
                    showError(meeting.error_message || "Bot encountered an error.");
                } else if (meeting.status === "STOPPED") {
                    hideError();
                } else {
                    hideError();
                    showToast("Meeting processing complete!", "success");
                }

                // Load all artifacts
                loadMeetingArtifacts(meeting.id);
                loadPreviousMeetings();
            }
        } catch (e) {
            console.error("Polling error:", e);
        }
    }, 2000);
}

// UI State Updates
function updateActiveMeetingUI(id, url, status) {
    if (metaMeetingId) metaMeetingId.textContent = id;
    if (metaMeetUrl) {
        metaMeetUrl.textContent = url;
        metaMeetUrl.title = url;
    }
    updatePipelineUI(status);
}

function updatePipelineUI(status) {
    activeBadge.textContent = status;
    activeBadge.className = "badge";

    if (status === "IDLE") activeBadge.classList.add("badge-idle");
    else if (status === "RECORDING") activeBadge.classList.add("badge-recording");
    else if (status === "COMPLETED") activeBadge.classList.add("badge-completed");
    else if (["ERROR", "STOPPED"].includes(status)) activeBadge.classList.add("badge-error");
    else if (["TRANSCRIBING", "GENERATING_NOTES", "GENERATING_SUMMARY"].includes(status)) activeBadge.classList.add("badge-processing");
    else activeBadge.classList.add("badge-active");

    const steps = document.querySelectorAll(".tracker-step");
    const currentIndex = PIPELINE_ORDER.indexOf(status);

    steps.forEach((step) => {
        const stepState = step.getAttribute("data-state");
        const stepIndex = PIPELINE_ORDER.indexOf(stepState);

        step.classList.remove("current", "completed");

        if (status === "COMPLETED") {
            step.classList.add("completed");
        } else if (stepIndex < currentIndex) {
            step.classList.add("completed");
        } else if (stepIndex === currentIndex) {
            step.classList.add("current");
        }
    });
}

function clearArtifactsUI() {
    if (summaryContent) summaryContent.innerHTML = '<div class="empty-state">Meeting is starting... Summary will appear once meeting completes.</div>';
    if (notesContent) notesContent.innerHTML = '<div class="empty-state">Meeting is starting... Notes will appear once meeting completes.</div>';
    if (transcriptContent) transcriptContent.innerHTML = '<div class="empty-state">Meeting is starting... Live speech transcript will appear here.</div>';
    if (audioPlayerCard) audioPlayerCard.style.display = "none";
}

// Demonstration meetings data for unauthenticated preview
const DEMO_MEETINGS = [
    {
        id: "demo-weekly-sync",
        is_demo: true,
        title: "Weekly Team Sync",
        platform_label: "Google Meet",
        date_label: "Yesterday, 10:00 AM",
        duration: "34m 12s",
        status: "COMPLETED",
        summary: `### Executive Summary
The engineering team conducted the weekly sync to review sprint velocity, cross-service audio capture reliability, and upcoming Phase 7 milestones. The team achieved 94% sprint goal completion with all core pipeline components operating within normal latency bounds.

### Key Highlights
- **Audio Capture Reliability**: Loopback audio capture stability reached 99.8% across local test environments.
- **Transcription Latency**: Speech-to-text processing time decreased by 18% following model caching improvements.
- **Milestone Progress**: Multi-platform joining automation on track for staged release.`,
        notes: `### Decisions Made
- Proceed with weekly releases for minor performance patches.
- Retain local SQLite architecture while isolating session management for future hosted deployment.

### Action Items
- [x] Alex: Verify WASAPI loopback device selection fallback on Windows 11.
- [ ] Sarah: Finalize benchmark comparison between Whisper base and small models.
- [ ] David: Document rate limiting parameters for authentication endpoints.`,
        transcript: `[00:00:01] Alex Morgan: Good morning everyone, let's start with our sprint review.
[00:00:14] Sarah Chen: Morning. On the transcription side, we've reduced processing latency by about eighteen percent.
[00:00:32] David Kim: The audio capture loopback has also been stable throughout all twenty test sessions.
[00:01:05] Alex Morgan: That's great progress. Let's make sure Sarah's benchmarks are finalized before our next deployment cycle.`
    },
    {
        id: "demo-product-dev",
        is_demo: true,
        title: "Product Development Discussion",
        platform_label: "Zoom",
        date_label: "Nov 11, 2026, 2:30 PM",
        duration: "48m 05s",
        status: "COMPLETED",
        summary: `### Executive Summary
Product and engineering leads reviewed the user workspace interface design, focusing on clarity in meeting history navigation and transparent artifact export formats.

### Key Highlights
- **User Interface Alignment**: Agreed on standardizing typography across hero and workspace sections.
- **Export Standards**: Validated JSON, Markdown, and ZIP archive export package consistency.`,
        notes: `### Decisions Made
- Maintain single-column collapsible design for previous meeting history cards.
- Default to Markdown view when viewing meeting summaries.

### Action Items
- [x] Elena: Update export schema documentation.
- [ ] Mark: Audit mobile responsive breakpoints on the workspace view.`,
        transcript: `[00:00:05] Elena Rostova: Welcome everyone. Today we are reviewing the user workspace interface.
[00:00:22] Mark Sanders: The previous meetings card now aligns with our typography hierarchy.
[00:01:10] Elena Rostova: Excellent. Let's ensure the export package options remain easily accessible from the toolbar.`
    },
    {
        id: "demo-project-planning",
        is_demo: true,
        title: "Project Planning Meeting",
        platform_label: "Microsoft Teams",
        date_label: "Nov 10, 2026, 11:15 AM",
        duration: "52m 40s",
        status: "COMPLETED",
        summary: `### Executive Summary
Quarterly planning session to define architectural requirements for autonomous meeting lifecycle management, browser session persistence, and error recovery policies.

### Key Highlights
- **Browser Lifecycle**: Defined strict timeout policies for pre-join waiting rooms.
- **Fail-Safe Mechanism**: Implemented automatic audio buffer flushing on unexpected meeting termination.`,
        notes: `### Decisions Made
- Standardize maximum wait time in meeting lobbies to 10 minutes before clean shutdown.
- Ensure all transient audio chunks are stored in dedicated per-meeting subdirectories.

### Action Items
- [x] Rachel: Review coordinator state transition diagram.
- [ ] James: Benchmark local Whisper memory consumption under sustained recording.`,
        transcript: `[00:00:02] Rachel Vance: Let's walk through our quarterly architecture milestones.
[00:00:18] James Patel: The priority item is establishing our lobby timeout thresholds.
[00:00:45] Rachel Vance: Agreed. A ten-minute cutoff prevents orphaned browser processes.`
    }
];

function resetMeetingPanels() {
    selectedMeetingId = null;
    if (meetingToolbar) {
        meetingToolbar.style.display = "none";
    }
    if (meetingAudioPlayer) {
        meetingAudioPlayer.pause();
        meetingAudioPlayer.removeAttribute("src");
        meetingAudioPlayer.load();
    }
    if (audioPlayerCard) {
        audioPlayerCard.style.display = "none";
    }
    if (summaryContent) {
        summaryContent.innerHTML = '<div class="empty-state">Select a meeting to view its AI summary.</div>';
    }
    if (notesContent) {
        notesContent.innerHTML = '<div class="empty-state">Select a meeting to view its structured notes.</div>';
    }
    if (transcriptContent) {
        transcriptContent.innerHTML = '<div class="empty-state">Select a meeting to view its speech transcript.</div>';
    }
}

function loadDemoMeetingArtifacts(demoId) {
    selectedMeetingId = demoId;
    const demo = DEMO_MEETINGS.find(d => d.id === demoId);
    if (!demo) return;

    // Reset audio player state
    if (meetingAudioPlayer) {
        meetingAudioPlayer.pause();
        meetingAudioPlayer.removeAttribute("src");
    }
    if (audioPlayerCard) {
        audioPlayerCard.style.display = "none";
    }

    // Set toolbar
    if (meetingToolbar) {
        meetingToolbar.style.display = "flex";
        if (toolbarMeetingTitle) {
            toolbarMeetingTitle.textContent = `Demo: ${demo.title}`;
        }
    }

    // Update pipeline status badge
    updatePipelineUI(demo.status);

    // Populate panels using existing renderer
    if (summaryContent) {
        summaryContent.innerHTML = renderMarkdown(demo.summary);
    }
    if (notesContent) {
        notesContent.innerHTML = renderMarkdown(demo.notes);
    }
    if (transcriptContent) {
        transcriptContent.textContent = demo.transcript;
    }
}

function renderDemoMeetingsList(demos) {
    if (!meetingsList) return;
    meetingsList.innerHTML = "";

    demos.forEach(demo => {
        const item = document.createElement("div");
        item.className = "meeting-item";
        if (selectedMeetingId === demo.id) {
            item.classList.add("active-item");
        }

        item.innerHTML = `
            <div>
                <div class="item-url">${demo.title}</div>
                <div class="item-date">${demo.platform_label} • ${demo.date_label} • ${demo.duration}</div>
            </div>
            <span class="badge" style="background: rgba(148, 163, 184, 0.12); color: #94a3b8; border: 1px solid rgba(148, 163, 184, 0.25);">Demo</span>
        `;

        item.addEventListener("click", () => {
            document.querySelectorAll(".meeting-item").forEach(i => i.classList.remove("active-item"));
            item.classList.add("active-item");
            loadDemoMeetingArtifacts(demo.id);
        });

        meetingsList.appendChild(item);
    });
}

// Load and render meeting outputs
async function loadMeetingArtifacts(meetingId) {
    if (!meetingId || meetingId.startsWith("demo-")) return;
    selectedMeetingId = meetingId;
    
    // Show toolbar & set title
    if (meetingToolbar) {
        meetingToolbar.style.display = "flex";
        toolbarMeetingTitle.textContent = `Meeting: ${meetingId.substring(0, 18)}...`;
    }

    // Audio Playback check
    try {
        const audioUrl = `/meetings/${meetingId}/audio`;
        const testRes = await fetch(audioUrl, { method: "HEAD" });
        if (testRes.ok) {
            meetingAudioPlayer.src = audioUrl;
            audioDownloadLink.href = audioUrl;
            audioPlayerCard.style.display = "block";
        } else {
            audioPlayerCard.style.display = "none";
        }
    } catch (e) {
        audioPlayerCard.style.display = "none";
    }

    // 1. Fetch Summary
    try {
        const res = await fetch(`/meetings/${meetingId}/summary`);
        if (res.ok) {
            const data = await res.json();
            if (data.available && data.summary) {
                summaryContent.innerHTML = renderMarkdown(data.summary);
            } else {
                summaryContent.innerHTML = '<div class="empty-state">No executive summary available for this meeting.</div>';
            }
        }
    } catch (e) {
        summaryContent.innerHTML = '<div class="empty-state">Failed to load summary.</div>';
    }

    // 2. Fetch Notes
    try {
        const res = await fetch(`/meetings/${meetingId}/notes`);
        if (res.ok) {
            const data = await res.json();
            if (data.available && data.notes) {
                notesContent.innerHTML = renderMarkdown(data.notes);
            } else {
                notesContent.innerHTML = '<div class="empty-state">No structured notes available for this meeting.</div>';
            }
        }
    } catch (e) {
        notesContent.innerHTML = '<div class="empty-state">Failed to load notes.</div>';
    }

    // 3. Fetch Transcript
    try {
        const res = await fetch(`/meetings/${meetingId}/transcript`);
        if (res.ok) {
            const data = await res.json();
            if (data.available && data.transcript) {
                transcriptContent.textContent = data.transcript;
            } else {
                transcriptContent.innerHTML = '<div class="empty-state">No transcript recorded for this meeting.</div>';
            }
        }
    } catch (e) {
        transcriptContent.innerHTML = '<div class="empty-state">Failed to load transcript.</div>';
    }
}

// Load Previous Meetings
async function loadPreviousMeetings() {
    try {
        const res = await fetch("/meetings?limit=50");

        // 1. Logged-out visitor: show demonstration meetings
        if (res.status === 401) {
            isDemoMode = true;
            allMeetings = [...DEMO_MEETINGS];
            selectedMeetingId = "demo-weekly-sync";
            renderDemoMeetingsList(allMeetings);
            loadDemoMeetingArtifacts("demo-weekly-sync");
            return;
        }

        // 2. Authenticated user
        if (res.status === 200) {
            const data = await res.json();
            isDemoMode = false;
            allMeetings = data;

            // 2A. Authenticated with NO meetings
            if (data.length === 0) {
                resetMeetingPanels();
                if (meetingsList) {
                    meetingsList.innerHTML = `
                        <div class="empty-state" style="text-align: center; padding: 36px 16px; color: var(--text-muted); font-size: 13.5px; line-height: 1.6;">
                            You haven't joined any meetings using Zorva yet. Once you complete your first meeting, it will appear here.
                        </div>
                    `;
                }
                return;
            }

            // 2B. Authenticated with meetings
            resetMeetingPanels();
            renderMeetingsList(data);
            return;
        }

        // 3. Unexpected HTTP error status (500, etc.) - DO NOT enter demo mode
        resetMeetingPanels();
        if (meetingsList) {
            meetingsList.innerHTML = `
                <div class="empty-state" style="text-align: center; padding: 24px 16px; color: var(--danger); font-size: 13.5px;">
                    Unable to load meeting records. Please try again.
                </div>
            `;
        }
    } catch (e) {
        console.error("Failed to load meetings history:", e);
        // 4. Network or fetch error - DO NOT enter demo mode
        resetMeetingPanels();
        if (meetingsList) {
            meetingsList.innerHTML = `
                <div class="empty-state" style="text-align: center; padding: 24px 16px; color: var(--danger); font-size: 13.5px;">
                    Unable to load meeting records. Please check your connection.
                </div>
            `;
        }
    }
}

function renderMeetingsList(meetings) {
    if (!meetings || meetings.length === 0) {
        meetingsList.innerHTML = `
            <div class="empty-state" style="text-align: center; padding: 36px 16px; color: var(--text-muted); font-size: 13.5px; line-height: 1.6;">
                You haven't joined any meetings using Zorva yet. Once you complete your first meeting, it will appear here.
            </div>
        `;
        return;
    }

    meetingsList.innerHTML = "";
    meetings.forEach(m => {
        const item = document.createElement("div");
        item.className = "meeting-item";
        if (selectedMeetingId === m.id) item.classList.add("active-item");
        
        const dateStr = new Date(m.created_at).toLocaleString();
        
        item.innerHTML = `
            <div>
                <div class="item-url">${m.meet_url}</div>
                <div class="item-date">${dateStr}</div>
            </div>
            <span class="badge badge-${m.status.toLowerCase()}">${m.status}</span>
        `;

        item.addEventListener("click", () => {
            document.querySelectorAll(".meeting-item").forEach(i => i.classList.remove("active-item"));
            item.classList.add("active-item");
            updateActiveMeetingUI(m.id, m.meet_url, m.status);
            loadMeetingArtifacts(m.id);
        });

        meetingsList.appendChild(item);
    });
}

function handleSearchMeetings(e) {
    const query = e.target.value.toLowerCase().trim();
    if (isDemoMode) {
        if (!query) {
            renderDemoMeetingsList(DEMO_MEETINGS);
            return;
        }
        const filtered = DEMO_MEETINGS.filter(d => 
            d.title.toLowerCase().includes(query) || 
            d.platform_label.toLowerCase().includes(query) || 
            d.date_label.toLowerCase().includes(query)
        );
        renderDemoMeetingsList(filtered);
        return;
    }

    if (!query) {
        renderMeetingsList(allMeetings);
        return;
    }
    const filtered = allMeetings.filter(m => 
        m.id.toLowerCase().includes(query) || 
        m.meet_url.toLowerCase().includes(query) ||
        m.created_at.toLowerCase().includes(query)
    );
    renderMeetingsList(filtered);
}

// Reprocess action
async function handleReprocessMeeting() {
    if (!selectedMeetingId || isDemoMode || selectedMeetingId.startsWith("demo-")) return;

    btnReprocess.disabled = true;
    btnReprocess.textContent = "Processing...";

    try {
        const res = await fetch(`/meetings/${selectedMeetingId}/reprocess?action=all`, { method: "POST" });
        if (res.ok) {
            showToast("Meeting notes and summary regenerated!", "success");
            await loadMeetingArtifacts(selectedMeetingId);
        } else {
            showToast("Failed to re-summarize meeting.", "error");
        }
    } catch (e) {
        showToast("Reprocess error: " + e.message, "error");
    } finally {
        btnReprocess.disabled = false;
        btnReprocess.innerHTML = "<span>✨</span> Re-summarize";
    }
}

// Export handler
function handleExportClick(e) {
    e.preventDefault();
    if (!selectedMeetingId || isDemoMode || selectedMeetingId.startsWith("demo-")) {
        showToast("Export is only available for your recorded meetings.", "info");
        return;
    }

    const format = e.target.getAttribute("data-format") || "markdown";
    const exportUrl = `/meetings/${selectedMeetingId}/export?format=${format}`;
    window.open(exportUrl, "_blank");
    showToast(`Downloading ${format.toUpperCase()} export...`, "info");
}

// Toast helper
function showToast(message, type = "info") {
    const container = document.getElementById("toast-container");
    if (!container) return;

    // Remove any previous toasts so they don't stack
    container.innerHTML = "";

    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = message;

    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = "0";
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

// Copy helper
function copyText(text, successMsg) {
    if (!text || text.includes("No content available") || text.includes("Summary will appear here")) {
        showToast("No content to copy.", "error");
        return;
    }
    navigator.clipboard.writeText(text).then(() => {
        showToast(successMsg, "success");
    }).catch(() => {
        showToast("Copy failed.", "error");
    });
}

function showError(msg) {
    formError.textContent = msg;
    formError.classList.remove("hidden");
}

function hideError() {
    formError.textContent = "";
    formError.classList.add("hidden");
}
