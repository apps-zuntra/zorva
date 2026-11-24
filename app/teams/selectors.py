"""Microsoft Teams Web Client UI selectors and helper definitions."""

TEAMS_SELECTORS = {
    # Web Launcher Interstitial / Desktop App prompt bypass
    "web_launcher_buttons": [
        "button[data-tid='joinOnWeb']",
        "a[data-tid='joinOnWeb']",
        "button:has-text('Continue on this browser')",
        "a:has-text('Continue on this browser')",
        "button:has-text('Join on the web instead')",
        "a:has-text('Join on the web instead')",
        "button[aria-label*='Continue on this browser' i]",
        "a[aria-label*='Continue on this browser' i]",
        "button[aria-label*='Join on the web' i]",
        "a[aria-label*='Join on the web' i]",
        "[data-tid='open-app-dismiss']",
        "button:has-text('Cancel')",
        "button[id*='openTeamsClientInBrowser']",
        "a[id*='openTeamsClientInBrowser']",
        "button.join-web",
        "a.join-web",
        "[data-tid='launcher-join-web-btn']",
    ],

    # Pre-join Display Name input
    "prejoin_display_name_inputs": [
        "input[placeholder='Type your name']",
        "input[placeholder*='Type your name' i]",
        "input[aria-label*='Type your name' i]",
        "input[aria-label*='name' i]",
        "input[placeholder*='your name' i]",
        "input[data-tid='prejoin-display-name-input']",
        "input[data-tid*='name' i]",
    ],

    # Pre-join Microphone Toggle Controls (Teams-specific data-tid first, then role/label switches)
    "prejoin_mic_buttons": [
        "button[data-tid='toggle-mute']",
        "[data-tid='toggle-mute']",
        "button[data-tid='prejoin-mic-toggle']",
        "[data-tid='prejoin-mic-toggle']",
        "[data-tid='prejoin-mic-mute-toggle']",
        "button[data-tid='callingButtons-toggleMicrophone']",
        "[data-tid='toggle-microphone']",
        "[data-tid='prejoin-toggle-micro']",
        "[data-tid='prejoin-screen-audio-toggle']",
        "button[role='switch'][aria-label*='mic' i]",
        "button[role='switch'][aria-label*='mute' i]",
        "[role='switch'][aria-label*='microphone' i]",
        "[role='switch'][aria-label*='mic' i]",
        "[role='switch'][aria-label*='mute' i]",
        "button[aria-label*='Turn off microphone' i]",
        "button[aria-label*='Turn on microphone' i]",
        "button[aria-label*='Mute microphone' i]",
        "button[aria-label*='Unmute microphone' i]",
        "button[aria-label*='Turn microphone off' i]",
        "button[aria-label*='Turn microphone on' i]",
        "div:has-text('Microphone Array') [role='switch']",
        "div:has-text('Microphone') [role='switch']",
        "div:has-text('Audio') [role='switch']",
        "div[data-tid='prejoin-audio-toggle'] [role='switch']",
    ],

    # Pre-join Camera Toggle Controls (Teams-specific data-tid first, then role/label switches)
    "prejoin_cam_buttons": [
        "button[data-tid='toggle-video']",
        "[data-tid='toggle-video']",
        "button[data-tid='prejoin-camera-toggle']",
        "[data-tid='prejoin-camera-toggle']",
        "[data-tid='prejoin-cam-toggle']",
        "button[data-tid='callingButtons-toggleVideo']",
        "[data-tid='toggle-camera']",
        "[data-tid='prejoin-toggle-camera']",
        "[data-tid='prejoin-screen-video-toggle']",
        "button[role='switch'][aria-label*='camera' i]",
        "button[role='switch'][aria-label*='video' i]",
        "[role='switch'][aria-label*='camera' i]",
        "[role='switch'][aria-label*='video' i]",
        "button[aria-label*='Turn off camera' i]",
        "button[aria-label*='Turn on camera' i]",
        "button[aria-label*='Turn camera off' i]",
        "button[aria-label*='Turn camera on' i]",
        "button[aria-label*='Stop video' i]",
        "button[aria-label*='Start video' i]",
        "div:has-text('Camera') [role='switch']",
        "div:has-text('Video') [role='switch']",
        "div[data-tid='prejoin-video-toggle'] [role='switch']",
    ],

    # Pre-join Join Meeting Button
    "prejoin_join_buttons": [
        "button[data-tid='prejoin-join-button']",
        "button:has-text('Join now')",
        "button[aria-label*='Join now' i]",
        "button[data-tid*='prejoin-join' i]",
        "[data-tid='prejoin-join-button']",
    ],

    # Pre-join Page Indicators (used to verify prejoin screen has loaded)
    "prejoin_page_indicators": [
        "h1:has-text('Microsoft Teams meeting')",
        "h2:has-text('Microsoft Teams meeting')",
        "div:has-text('Microsoft Teams meeting')",
        "text='Microsoft Teams meeting'",
        "text='Choose your audio and video settings'",
        "input[placeholder*='Type your name' i]",
        "button:has-text('Join now')",
        "[data-tid='prejoin-join-button']",
    ],

    # Waiting Room / Lobby Indicators
    "lobby_indicators": [
        "[data-tid='lobby-screen']",
        "text='Someone in the meeting should let you in soon'",
        "text=\"We've let people in the meeting know you're waiting\"",
        "text='Waiting for the host to admit you'",
        "text=\"When the meeting starts, we'll let people know you're waiting\"",
        "div:has-text('let you in soon')",
        "div:has-text('know you\'re waiting')",
    ],

    # In-Meeting Confirmation Elements (Toolbar, Hangup Button, Roster)
    "in_meeting_indicators": [
        "button[data-tid='hangup-button']",
        "button[aria-label*='Leave' i]",
        "button[aria-label*='Hang up' i]",
        "button#hangup-button",
        "[data-tid='calling-toolbar']",
        "[data-tid='roster-button']",
        "[data-tid='call-controls']",
    ],

    # Leave / Hang Up Buttons in Call Toolbar
    "leave_buttons": [
        "button[data-tid='hangup-button']",
        "button#hangup-button",
        "button[aria-label*='Leave' i]",
        "button[aria-label*='Hang up' i]",
        "button[data-tid='callingButtons-hangup']",
        "button:has-text('Leave')",
        "button:has-text('Hang up')",
    ],

    # Leave Meeting Confirmation Popovers / Buttons
    "leave_confirmation_buttons": [
        "button[data-tid='confirm-leave-button']",
        "button[data-tid='leave-dialog-confirm']",
        "div[role='dialog'] button:has-text('Leave')",
        "div[role='dialog'] button:has-text('Leave meeting')",
        "div[role='alertdialog'] button:has-text('Leave')",
        "button:has-text('Leave meeting')",
        "button[aria-label*='Leave meeting' i]",
    ],

    # Denied or Ended Indicators / Departure Observable States
    "call_ended_indicators": [
        "[data-tid='call-ended']",
        "text=\"You left the meeting\"",
        "text=\"You've left the meeting\"",
        "text='The meeting has ended'",
        "text=\"You've been removed from the meeting\"",
        "text=\"We couldn't connect to the meeting\"",
        "text=\"You can't join this meeting\"",
        "button:has-text('Rejoin')",
        "[data-tid='rejoin-button']",
        "div:has-text('You left the meeting')",
    ],

    # Denied or Ended Indicators (Legacy key compatibility)
    "denied_or_ended_indicators": [
        "text=\"You've been removed from the meeting\"",
        "text=\"We couldn't connect to the meeting\"",
        "text='The meeting has ended'",
        "text=\"You can't join this meeting\"",
        "[data-tid='call-ended']",
    ],
}
