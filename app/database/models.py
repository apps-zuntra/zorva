from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator
import re


class MeetingPlatform(str, Enum):
    GOOGLE_MEET = "GOOGLE_MEET"
    ZOOM = "ZOOM"
    TEAMS = "TEAMS"
    UNKNOWN = "UNKNOWN"


class BotState(str, Enum):
    IDLE = "IDLE"
    LAUNCHING_BROWSER = "LAUNCHING_BROWSER"
    OPENING_MEET = "OPENING_MEET"
    PRE_JOIN = "PRE_JOIN"
    JOINING = "JOINING"
    IN_MEETING = "IN_MEETING"
    RECORDING = "RECORDING"
    MEETING_ENDED = "MEETING_ENDED"
    TRANSCRIBING = "TRANSCRIBING"
    GENERATING_NOTES = "GENERATING_NOTES"
    GENERATING_SUMMARY = "GENERATING_SUMMARY"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"
    STOPPED = "STOPPED"


class User(BaseModel):
    id: str
    email: str
    full_name: str
    created_at: str
    password_hash: Optional[str] = None
    salt: Optional[str] = None


class UserSignup(BaseModel):
    email: str
    full_name: str
    password: str
    confirm_password: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", clean):
            raise ValueError("Invalid email format.")
        return clean

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        return v

    @field_validator("confirm_password")
    @classmethod
    def passwords_match(cls, v: str, info) -> str:
        if "password" in info.data and v != info.data["password"]:
            raise ValueError("Passwords do not match.")
        return v


class UserLogin(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    created_at: str


class UserProfileUpdate(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=100)

    @field_validator("full_name")
    @classmethod
    def validate_and_strip_name(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("Full name cannot be empty or whitespace-only.")
        if len(stripped) > 100:
            raise ValueError("Full name cannot exceed 100 characters.")
        return stripped


class MeetingAccount(BaseModel):
    id: str
    user_id: str
    email: str
    display_name: str
    platform: MeetingPlatform = MeetingPlatform.GOOGLE_MEET
    status: str = "connected"
    is_default: bool = False
    session_profile_path: Optional[str] = None
    created_at: str
    updated_at: Optional[str] = None


class MeetingAccountCreate(BaseModel):
    email: str
    display_name: str
    platform: MeetingPlatform = MeetingPlatform.GOOGLE_MEET
    is_default: bool = False


class MeetingAccountUpdate(BaseModel):
    display_name: Optional[str] = None
    is_default: Optional[bool] = None
    status: Optional[str] = None


class MeetingCreate(BaseModel):
    meet_url: Optional[str] = Field(None, description="Meeting URL (e.g. https://meet.google.com/abc-defg-hij)")
    platform: Optional[MeetingPlatform] = Field(None, description="Target platform (GOOGLE_MEET, ZOOM, TEAMS)")
    meeting_id: Optional[str] = Field(None, description="Zoom Meeting ID (e.g. 854 716 9999)")
    passcode: Optional[str] = Field(None, description="Zoom Passcode (transient, not stored)")
    display_name: Optional[str] = Field(None, description="Participant display name")
    meeting_account_id: Optional[str] = Field(None, description="Optional Meeting Account ID to join with")
    user_id: Optional[str] = Field(None, description="Optional Website User ID")
    title: Optional[str] = Field(None, description="Optional note title")

    @field_validator("meet_url", mode="before")
    @classmethod
    def validate_meeting_url(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return v
        clean = v.strip()
        url_pattern = r"^https?://[a-zA-Z0-9_\-\.]+(/.*)?$"
        if not re.match(url_pattern, clean):
            raise ValueError("Invalid meeting URL format.")
        return clean

    def get_zoom_meeting_id(self) -> Optional[str]:
        if self.meeting_id:
            return re.sub(r"[^0-9a-zA-Z]", "", self.meeting_id)
        if self.meet_url:
            match = re.search(r"/(?:j|s|wc)/([0-9a-zA-Z]+)", self.meet_url)
            if match:
                return match.group(1)
        return None

    def get_effective_meet_url(self) -> str:
        if self.meet_url:
            return self.meet_url.strip()
        if self.meeting_id:
            clean_id = re.sub(r"[^0-9a-zA-Z]", "", self.meeting_id)
            return f"https://zoom.us/j/{clean_id}"
        raise ValueError("Either meet_url or meeting_id must be provided.")


class Meeting(BaseModel):
    id: str
    meet_url: str
    status: BotState = BotState.IDLE
    platform: MeetingPlatform = MeetingPlatform.GOOGLE_MEET
    user_id: Optional[str] = None
    meeting_account_id: Optional[str] = None
    error_message: Optional[str] = None
    created_at: str
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    audio_path: Optional[str] = None
    transcript_txt_path: Optional[str] = None
    transcript_json_path: Optional[str] = None
    notes_path: Optional[str] = None
    summary_path: Optional[str] = None
    my_notes: str = ""
    title: Optional[str] = None
    template_id: Optional[str] = None
    deleted_at: Optional[str] = None
    source: Optional[str] = None


class MeetingStatusResponse(BaseModel):
    id: str
    status: BotState
    error_message: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None

