"""Centralized DOM selectors for Zoom Web Client joining and monitoring."""
from typing import Dict, List

ZOOM_SELECTORS: Dict[str, List[str]] = {
    # 1. Landing & Join entry on zoom.us/join
    "meeting_id_input": [
        'input#join-confno',
        'input[name="join-confno"]',
        'input[placeholder*="Meeting ID" i]',
        'input[aria-label*="Meeting ID" i]',
        'input#meeting_id',
        'input[type="text"]',
    ],
    "join_submit_button": [
        'button:has-text("Join")',
        'button#btnSubmit',
        'a:has-text("Join")',
        'button.btn-primary',
        'a#btnSubmit',
        'button[type="submit"]',
        'form button',
    ],

    # 2. Privacy & Cookie consent dialogs
    "cookie_banner": [
        'button#onetrust-accept-btn-handler',
        'button:has-text("Accept All")',
        'button:has-text("I Agree")',
        'button:has-text("Accept Cookies")',
        'button:has-text("Agree")',
        'button:has-text("Close")',
        '[aria-label*="Close" i]',
    ],

    # 3. Zoom Launch Page -> Web Client redirection
    "launch_meeting_button": [
        'a:has-text("Launch Meeting")',
        'button:has-text("Launch Meeting")',
        '//a[contains(text(), "Launch Meeting")]',
    ],
    "join_from_browser_link": [
        'a:has-text("Join from your browser")',
        '//a[contains(text(), "Join from your browser")]',
        'button:has-text("Join from your browser")',
        'a.webclient-link',
        'a[href*="/wc/"]',
        'a:has-text("join from browser")',
    ],

    # 4. Web Client Pre-join credentials
    "display_name_input": [
        'input#inputname',
        'input[name="inputname"]',
        'input[placeholder*="Your Name" i]',
        'input[aria-label*="Your Name" i]',
        'input[name="display_name"]',
        'input#input-for-name',
        'input[type="text"]',
    ],
    "passcode_input": [
        'input#inputpasscode',
        'input[name="inputpasscode"]',
        'input[placeholder*="Passcode" i]',
        'input[placeholder*="Password" i]',
        'input[aria-label*="Passcode" i]',
        'input[type="password"]',
    ],

    # 5. Pre-join & In-meeting media controls (ensure mic/cam OFF)
    "audio_off_checkbox": [
        'input#audio',
        'input[name="audio"]',
        'label:has-text("Don\'t connect to audio")',
        '[aria-label*="Don\'t connect to audio" i]',
    ],
    "video_off_checkbox": [
        'input#video',
        'input[name="video"]',
        'label:has-text("Turn off my video")',
        '[aria-label*="Turn off my video" i]',
    ],
    "mic_mute_button": [
        'button[aria-label="mute my microphone" i]',
        'button[aria-label="Mute" i]',
        'button:has-text("Mute")',
        '#foot-bar button:has-text("Mute")',
        'button[aria-label*="mute" i]',
        'button[aria-label*="turn off microphone" i]',
        '[aria-label*="mute my audio" i]',
        'div.join-audio-container button',
        'div.audio-btn-container button',
    ],
    "mic_unmute_button": [
        'button[aria-label="unmute my microphone" i]',
        'button[aria-label="Unmute" i]',
        'button:has-text("Unmute")',
        '#foot-bar button:has-text("Unmute")',
        'button[aria-label*="unmute" i]',
        'button[aria-label*="turn on microphone" i]',
        '[aria-label*="unmute my audio" i]',
    ],
    "video_stop_button": [
        'button[aria-label="stop my video" i]',
        'button[aria-label="Stop Video" i]',
        'button:has-text("Stop Video")',
        'button[aria-label*="stop video" i]',
        'button[aria-label*="turn off video" i]',
        'button[aria-label*="turn off camera" i]',
    ],

    # 5b. Invalid meeting error indicators
    "invalid_meeting_indicator": [
        '*:has-text("Meeting ID is not valid")',
        '*:has-text("This meeting ID is not valid")',
        '*:has-text("Please enter a valid meeting ID")',
        '*:has-text("The meeting is not valid")',
        '*:has-text("Meeting does not exist")',
        '*:has-text("Invalid meeting ID")',
        '*:has-text("Meeting is not valid")',
        'div.error-message',
        'div.alert-danger:has-text("Meeting")',
    ],

    # 6. Web Client pre-join submit
    "preview_join_button": [
        'button.preview-join-button',
        'button#preview-join-btn',
        'button:has-text("Join")',
        'button[type="submit"]:has-text("Join")',
        'button.btn-primary:has-text("Join")',
        'button[aria-label*="Join" i]',
    ],

    # 7. Post-admission audio modal
    "computer_audio_button": [
        'button:has-text("Join Audio by Computer")',
        'button:has-text("Computer Audio")',
        'button.join-audio-by-voip__join-btn',
        'button[aria-label*="Join Audio by Computer" i]',
        'button:has-text("Join with Computer Audio")',
        'button:has-text("Automatically join audio by computer")',
    ],

    # 8. Waiting room & lobby
    "waiting_room_indicator": [
        '*:has-text("Please wait, the meeting host will let you in soon")',
        '*:has-text("Please wait for the host to start this meeting")',
        'div:has-text("Waiting for host")',
        'div:has-text("waiting room")',
        '*:has-text("The meeting host will let you in shortly")',
    ],

    # 9. In-meeting indicators
    "in_meeting_indicator": [
        'button[aria-label*="Leave" i]',
        'button:has-text("Leave")',
        'div#foot-bar',
        'div.meeting-app',
        'div.footer__leave-btn-container',
        'button.footer-button-base',
        '[aria-label*="Participants" i]',
        '[aria-label*="Chat" i]',
        'button[aria-label*="Mute" i]',
        'button[aria-label*="Unmute" i]',
    ],

    # 10. Call ended & removal indicators
    "call_ended_indicator": [
        '*:has-text("This meeting has been ended by host")',
        '*:has-text("The meeting has ended")',
        '*:has-text("You have been removed")',
        '*:has-text("You have left the meeting")',
        'div.meeting-ended-dialog',
        'div:has-text("Meeting Ended")',
    ],

    # 11. Leave & End Meeting confirmation (strictly scoped to footer and popover)
    "leave_button": [
        '#foot-bar .footer__leave-btn-container button',
        '#foot-bar button.footer-button__leave-btn',
        '#foot-bar button.footer-button-base:has-text("Leave")',
        '#foot-bar button.footer-button-base:has-text("End")',
        '#foot-bar button:has-text("Leave")',
        '#foot-bar button:has-text("End")',
        '#foot-bar button[aria-label*="Leave" i]',
        '#foot-bar button[aria-label*="End" i]',
        'div.footer__leave-btn-container button',
        'button.footer-button__leave-btn',
        'div.leave-btn button',
        'footer button:has-text("Leave")',
        'footer button:has-text("End")',
        '.meeting-app footer button:has-text("Leave")',
    ],
    "leave_confirm_button": [
        'div.leave-meeting-options button.leave-meeting-options__btn',
        'button.leave-meeting-options__btn',
        'div.leave-meeting-options button:has-text("Leave Meeting")',
        'div.leave-meeting-options button:has-text("End Meeting for All")',
        'div.leave-meeting-options button.zm-btn-danger',
        'div.leave-meeting-options button.btn-danger',
        'button.zm-btn-danger:has-text("Leave Meeting")',
        'button.btn-danger:has-text("Leave Meeting")',
        'button:has-text("Leave Meeting")',
        'button:has-text("End Meeting for All")',
        'div.leave-meeting-options button',
    ],
}
