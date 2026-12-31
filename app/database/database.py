import sqlite3
import uuid
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional, List
from app.config import settings
from app.database.models import BotState, Meeting, MeetingPlatform, User, MeetingAccount, MeetingAccountCreate, MeetingAccountUpdate


class Database:
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or settings.db_file_path
        self._lock = threading.Lock()

    @property
    def is_postgres(self) -> bool:
        return settings.db_provider.lower() == "supabase"

    def _get_connection(self):
        if self.is_postgres:
            from app.database.pg import PgConnection
            return PgConnection(settings.supabase_db_url)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        """Initialize SQLite tables, perform schema migrations safely, and seed defaults."""
        settings.meetings_dir.mkdir(parents=True, exist_ok=True)
        settings.browser_profile_dir.mkdir(parents=True, exist_ok=True)

        if self.is_postgres:
            from app.database.pg import run_migrations
            with self._lock:
                run_migrations(settings.supabase_db_url)
            return

        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    # 1. Create Users Table
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS users (
                            id TEXT PRIMARY KEY,
                            email TEXT NOT NULL,
                            full_name TEXT NOT NULL,
                            created_at TEXT NOT NULL
                        )
                    """)

                    # 2. Create Meeting Accounts Table
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS meeting_accounts (
                            id TEXT PRIMARY KEY,
                            user_id TEXT NOT NULL,
                            email TEXT NOT NULL,
                            display_name TEXT NOT NULL,
                            platform TEXT NOT NULL,
                            status TEXT NOT NULL,
                            is_default INTEGER NOT NULL DEFAULT 0,
                            session_profile_path TEXT,
                            created_at TEXT NOT NULL,
                            updated_at TEXT,
                            FOREIGN KEY(user_id) REFERENCES users(id)
                        )
                    """)
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_accounts_user_id ON meeting_accounts(user_id)")

                    # 3. Create Meetings Table
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS meetings (
                            id TEXT PRIMARY KEY,
                            meet_url TEXT NOT NULL,
                            status TEXT NOT NULL,
                            error_message TEXT,
                            created_at TEXT NOT NULL,
                            started_at TEXT,
                            ended_at TEXT,
                            audio_path TEXT,
                            transcript_txt_path TEXT,
                            transcript_json_path TEXT,
                            notes_path TEXT,
                            summary_path TEXT,
                            platform TEXT DEFAULT 'GOOGLE_MEET',
                            user_id TEXT,
                            meeting_account_id TEXT
                        )
                    """)
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_meetings_created_at ON meetings(created_at DESC)")

                    # 4. Safe Column Migrations for Meetings Table
                    cursor = conn.execute("PRAGMA table_info(meetings)")
                    existing_columns = {row["name"] for row in cursor.fetchall()}

                    if "platform" not in existing_columns:
                        conn.execute("ALTER TABLE meetings ADD COLUMN platform TEXT DEFAULT 'GOOGLE_MEET'")
                    if "user_id" not in existing_columns:
                        conn.execute("ALTER TABLE meetings ADD COLUMN user_id TEXT")
                    if "meeting_account_id" not in existing_columns:
                        conn.execute("ALTER TABLE meetings ADD COLUMN meeting_account_id TEXT")

                    # Notepad columns (additive, idempotent)
                    for col, ddl in (
                        ("my_notes", "TEXT NOT NULL DEFAULT ''"),
                        ("title", "TEXT"),
                        ("template_id", "TEXT"),
                        ("deleted_at", "TEXT"),
                    ):
                        if col not in existing_columns:
                            conn.execute(f"ALTER TABLE meetings ADD COLUMN {col} {ddl}")

                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS folders (
                            id TEXT PRIMARY KEY,
                            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                            name TEXT NOT NULL,
                            created_at TEXT NOT NULL)"""
                    )
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_folders_user ON folders(user_id)")
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS folder_notes (
                            folder_id TEXT NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
                            meeting_id TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
                            added_at TEXT NOT NULL,
                            PRIMARY KEY (folder_id, meeting_id))"""
                    )
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_folder_notes_meeting ON folder_notes(meeting_id)")
                    conn.execute(
                        """CREATE TABLE IF NOT EXISTS user_templates (
                            id TEXT PRIMARY KEY,
                            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                            name TEXT NOT NULL,
                            description TEXT NOT NULL DEFAULT '',
                            sections_json TEXT NOT NULL,
                            created_at TEXT NOT NULL)"""
                    )
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_user_templates_user ON user_templates(user_id)")

                    # Backfill any legacy records with NULL user_id to 'default_user'
                    conn.execute("UPDATE meetings SET user_id = 'default_user' WHERE user_id IS NULL")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_meetings_user_id ON meetings(user_id)")

                    # 5. Create User Sessions Table
                    conn.execute("""
                        CREATE TABLE IF NOT EXISTS user_sessions (
                            token_hash TEXT PRIMARY KEY,
                            user_id TEXT NOT NULL,
                            created_at TEXT NOT NULL,
                            expires_at TEXT NOT NULL,
                            ip_address TEXT,
                            user_agent TEXT,
                            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                        )
                    """)
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON user_sessions(user_id)")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON user_sessions(expires_at)")

                    # 6. Safe Column Migrations for Users Table
                    user_cursor = conn.execute("PRAGMA table_info(users)")
                    existing_user_columns = {row["name"] for row in user_cursor.fetchall()}
                    if "password_hash" not in existing_user_columns:
                        conn.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
                    if "salt" not in existing_user_columns:
                        conn.execute("ALTER TABLE users ADD COLUMN salt TEXT")

                    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower ON users(LOWER(email))")

                    # 7. Seed default local user and meeting account if none exist
                    cursor = conn.execute("SELECT COUNT(*) as cnt FROM users")
                    if cursor.fetchone()["cnt"] == 0:
                        default_user_id = "default_user"
                        now = datetime.now().isoformat()
                        conn.execute(
                            "INSERT INTO users (id, email, full_name, created_at) VALUES (?, ?, ?, ?)",
                            (default_user_id, "user@local.app", "Default User", now),
                        )
                        conn.execute(
                            """
                            INSERT INTO meeting_accounts (
                                id, user_id, email, display_name, platform, status, is_default, session_profile_path, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                "default_account",
                                default_user_id,
                                "default@gmail.com",
                                settings.bot_display_name,
                                MeetingPlatform.GOOGLE_MEET.value,
                                "connected",
                                1,
                                str(settings.browser_profile_dir),
                                now,
                            ),
                        )
            finally:
                conn.close()

    # --- User Operations ---

    def get_or_create_default_user(self) -> User:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute("SELECT * FROM users LIMIT 1")
                row = cursor.fetchone()
                if row:
                    return User(**dict(row))
                
                # Create default user
                user_id = "default_user"
                now = datetime.now().isoformat()
                with conn:
                    conn.execute(
                        "INSERT INTO users (id, email, full_name, created_at) VALUES (?, ?, ?, ?)",
                        (user_id, "user@local.app", "Default User", now),
                    )
                return User(id=user_id, email="user@local.app", full_name="Default User", created_at=now)
            finally:
                conn.close()

    def get_user(self, user_id: str) -> Optional[User]:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))
                row = cursor.fetchone()
                return User(**dict(row)) if row else None
            finally:
                conn.close()

    def get_user_by_email(self, email: str) -> Optional[User]:
        clean_email = email.strip().lower()
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute("SELECT * FROM users WHERE LOWER(email) = ?", (clean_email,))
                row = cursor.fetchone()
                return User(**dict(row)) if row else None
            finally:
                conn.close()

    def create_user(
        self,
        email: str,
        full_name: str,
        password_hash: str,
        salt: str,
        user_id: Optional[str] = None,
    ) -> User:
        clean_email = email.strip().lower()
        uid = user_id or f"usr_{uuid.uuid4().hex[:16]}"
        now = datetime.now().isoformat()
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO users (id, email, full_name, created_at, password_hash, salt)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (uid, clean_email, full_name.strip(), now, password_hash, salt),
                    )
                return User(
                    id=uid,
                    email=clean_email,
                    full_name=full_name.strip(),
                    created_at=now,
                    password_hash=password_hash,
                    salt=salt,
                )
            finally:
                conn.close()

    def update_user_full_name(self, user_id: str, full_name: str) -> Optional[User]:
        clean_name = full_name.strip()
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    cursor = conn.execute(
                        "UPDATE users SET full_name = ? WHERE id = ?",
                        (clean_name, user_id),
                    )
                    if cursor.rowcount == 0:
                        return None
                cursor = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))
                row = cursor.fetchone()
                return User(**dict(row)) if row else None
            finally:
                conn.close()

    # --- Session Operations ---

    def create_session(
        self,
        token_hash: str,
        user_id: str,
        expires_at: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        now = datetime.now().isoformat()
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at, ip_address, user_agent)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (token_hash, user_id, now, expires_at, ip_address, user_agent),
                    )
            finally:
                conn.close()

    def get_session(self, token_hash: str) -> Optional[dict]:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute("SELECT * FROM user_sessions WHERE token_hash = ?", (token_hash,))
                row = cursor.fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    def delete_session(self, token_hash: str) -> bool:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    cursor = conn.execute("DELETE FROM user_sessions WHERE token_hash = ?", (token_hash,))
                    return cursor.rowcount > 0
            finally:
                conn.close()

    def delete_user_sessions(self, user_id: str) -> int:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    cursor = conn.execute("DELETE FROM user_sessions WHERE user_id = ?", (user_id,))
                    return cursor.rowcount
            finally:
                conn.close()

    def delete_user_extension_sessions(self, user_id: str) -> int:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    cursor = conn.execute(
                        "DELETE FROM user_sessions WHERE user_id = ? AND SUBSTR(COALESCE(user_agent, ''), 1, 15) = 'zorva-extension'",
                        (user_id,),
                    )
                    return cursor.rowcount
            finally:
                conn.close()

    def cleanup_expired_sessions(self) -> int:
        now = datetime.now().isoformat()
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    cursor = conn.execute("DELETE FROM user_sessions WHERE expires_at < ?", (now,))
                    return cursor.rowcount
            finally:
                conn.close()

    # --- Meeting Account Operations ---

    def create_meeting_account(
        self,
        user_id: str,
        email: str,
        display_name: str,
        platform: MeetingPlatform = MeetingPlatform.GOOGLE_MEET,
        is_default: bool = False,
        session_profile_path: Optional[str] = None,
    ) -> MeetingAccount:
        account_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        # Generate isolated profile directory if not provided
        if not session_profile_path:
            profile_dir = settings.resolved_data_dir / "browser_profiles" / account_id
            profile_dir.mkdir(parents=True, exist_ok=True)
            session_profile_path = str(profile_dir)

        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    # If this is the first account or set as default, reset other accounts
                    if is_default:
                        conn.execute(
                            "UPDATE meeting_accounts SET is_default = 0 WHERE user_id = ?",
                            (user_id,),
                        )
                    else:
                        # Check if any account exists; if none, make this default
                        cur = conn.execute("SELECT COUNT(*) as cnt FROM meeting_accounts WHERE user_id = ?", (user_id,))
                        if cur.fetchone()["cnt"] == 0:
                            is_default = True

                    conn.execute(
                        """
                        INSERT INTO meeting_accounts (
                            id, user_id, email, display_name, platform, status, is_default, session_profile_path, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            account_id,
                            user_id,
                            email,
                            display_name,
                            platform.value if isinstance(platform, MeetingPlatform) else str(platform),
                            "connected",
                            1 if is_default else 0,
                            session_profile_path,
                            now,
                        ),
                    )
            finally:
                conn.close()

        return self.get_meeting_account(account_id)

    def get_meeting_account(self, account_id: str) -> Optional[MeetingAccount]:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute("SELECT * FROM meeting_accounts WHERE id = ?", (account_id,))
                row = cursor.fetchone()
                if not row:
                    return None
                d = dict(row)
                d["is_default"] = bool(d["is_default"])
                return MeetingAccount(**d)
            finally:
                conn.close()

    def get_default_meeting_account(self, user_id: str) -> Optional[MeetingAccount]:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute(
                    "SELECT * FROM meeting_accounts WHERE user_id = ? AND is_default = 1 LIMIT 1",
                    (user_id,),
                )
                row = cursor.fetchone()
                if not row:
                    # Fallback to first account
                    cursor = conn.execute(
                        "SELECT * FROM meeting_accounts WHERE user_id = ? ORDER BY created_at ASC LIMIT 1",
                        (user_id,),
                    )
                    row = cursor.fetchone()
                if not row:
                    return None
                d = dict(row)
                d["is_default"] = bool(d["is_default"])
                return MeetingAccount(**d)
            finally:
                conn.close()

    def list_meeting_accounts(self, user_id: str) -> List[MeetingAccount]:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute(
                    "SELECT * FROM meeting_accounts WHERE user_id = ? ORDER BY is_default DESC, created_at ASC",
                    (user_id,),
                )
                rows = cursor.fetchall()
                results = []
                for row in rows:
                    d = dict(row)
                    d["is_default"] = bool(d["is_default"])
                    results.append(MeetingAccount(**d))
                return results
            finally:
                conn.close()

    def set_default_meeting_account(self, user_id: str, account_id: str) -> Optional[MeetingAccount]:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute("UPDATE meeting_accounts SET is_default = 0 WHERE user_id = ?", (user_id,))
                    conn.execute("UPDATE meeting_accounts SET is_default = 1 WHERE id = ? AND user_id = ?", (account_id, user_id))
            finally:
                conn.close()
        return self.get_meeting_account(account_id)

    def update_meeting_account(self, account_id: str, updates: MeetingAccountUpdate) -> Optional[MeetingAccount]:
        fields = []
        values = []

        if updates.display_name is not None:
            fields.append("display_name = ?")
            values.append(updates.display_name)
        if updates.status is not None:
            fields.append("status = ?")
            values.append(updates.status)
        if updates.is_default is not None:
            fields.append("is_default = ?")
            values.append(1 if updates.is_default else 0)

        if not fields:
            return self.get_meeting_account(account_id)

        now = datetime.now().isoformat()
        fields.append("updated_at = ?")
        values.append(now)

        values.append(account_id)
        sql = f"UPDATE meeting_accounts SET {', '.join(fields)} WHERE id = ?"

        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(sql, tuple(values))
            finally:
                conn.close()

        return self.get_meeting_account(account_id)

    def delete_meeting_account(self, account_id: str) -> bool:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    cur = conn.execute("DELETE FROM meeting_accounts WHERE id = ?", (account_id,))
                    return cur.rowcount > 0
            finally:
                conn.close()

    # --- Meeting Operations ---

    def _meeting_source(self, meeting_id: str, meet_url: Optional[str]) -> Optional[str]:
        src_file = settings.meetings_dir / meeting_id / "source.txt"
        try:
            if src_file.is_file() and src_file.read_text(encoding="utf-8").strip() == "EXTENSION":
                return "EXTENSION"
        except OSError:
            pass
        if (meet_url or "").strip():
            return "BOT"
        return None

    def _build_meeting(self, row_dict: dict) -> Meeting:
        d = dict(row_dict)
        d["source"] = self._meeting_source(d["id"], d.get("meet_url"))
        return Meeting(**d)

    def create_meeting(
        self,
        meet_url: str,
        platform: MeetingPlatform = MeetingPlatform.GOOGLE_MEET,
        user_id: Optional[str] = None,
        meeting_account_id: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Meeting:
        meeting_id = str(uuid.uuid4())
        created_at = datetime.now().isoformat()
        status = BotState.IDLE.value
        plat_val = platform.value if isinstance(platform, MeetingPlatform) else str(platform)

        # Fallback to default user if not specified
        if not user_id:
            default_user = self.get_or_create_default_user()
            user_id = default_user.id

        # Fallback to default meeting account if not specified
        if not meeting_account_id:
            default_acc = self.get_default_meeting_account(user_id)
            if default_acc:
                meeting_account_id = default_acc.id

        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO meetings (id, meet_url, status, created_at, platform, user_id, meeting_account_id, title)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (meeting_id, meet_url, status, created_at, plat_val, user_id, meeting_account_id, title),
                    )
            finally:
                conn.close()

        # Create meeting folder structure in data/meetings/<id>
        self.ensure_meeting_folders(meeting_id)

        return Meeting(
            id=meeting_id,
            meet_url=meet_url,
            status=BotState.IDLE,
            platform=platform,
            user_id=user_id,
            meeting_account_id=meeting_account_id,
            created_at=created_at,
            title=title,
            source=self._meeting_source(meeting_id, meet_url),
        )

    def ensure_meeting_folders(self, meeting_id: str) -> Path:
        """Create the data folder hierarchy for a specific meeting."""
        meeting_dir = settings.meetings_dir / meeting_id
        (meeting_dir / "audio").mkdir(parents=True, exist_ok=True)
        (meeting_dir / "transcript").mkdir(parents=True, exist_ok=True)
        (meeting_dir / "notes").mkdir(parents=True, exist_ok=True)
        (meeting_dir / "summary").mkdir(parents=True, exist_ok=True)
        return meeting_dir

    def get_meeting(self, meeting_id: str) -> Optional[Meeting]:
        with self._lock:
            conn = self._get_connection()
            try:
                cursor = conn.execute("SELECT * FROM meetings WHERE id = ?", (meeting_id,))
                row = cursor.fetchone()
                if not row:
                    return None
                return self._build_meeting(dict(row))
            finally:
                conn.close()

    def list_meetings(
        self,
        limit: int = 50,
        offset: int = 0,
        user_id: Optional[str] = None,
        q: Optional[str] = None,
        folder_id: Optional[str] = None,
        trashed: bool = False,
    ) -> List[Meeting]:
        where = ["deleted_at IS NOT NULL" if trashed else "deleted_at IS NULL"]
        params: list = []
        if user_id:
            where.append("user_id = ?")
            params.append(user_id)
        if folder_id:
            where.append("id IN (SELECT meeting_id FROM folder_notes WHERE folder_id = ?)")
            params.append(folder_id)
        sql = "SELECT * FROM meetings WHERE " + " AND ".join(where) + " ORDER BY created_at DESC"
        with self._lock:
            conn = self._get_connection()
            try:
                rows = conn.execute(sql, tuple(params)).fetchall()
            finally:
                conn.close()
        meetings = [self._build_meeting(dict(row)) for row in rows]
        needle = (q or "").strip().lower()
        if needle:
            meetings = [m for m in meetings if needle in self.meeting_search_text(m)]
        return meetings[offset:offset + limit]

    @staticmethod
    def meeting_search_text(m: Meeting) -> str:
        """Lower-cased haystack: title, url, my notes, enhanced notes and transcript text."""
        parts = [m.title or "", m.meet_url or "", m.my_notes or ""]
        base = settings.meetings_dir / m.id
        for explicit, fallback in (
            (m.notes_path, base / "notes" / "notes.md"),
            (m.transcript_txt_path, base / "transcript" / "transcript.txt"),
        ):
            for cand in (explicit, str(fallback)):
                if cand:
                    try:
                        pth = Path(cand)
                        if pth.exists():
                            parts.append(pth.read_text(encoding="utf-8"))
                            break
                    except Exception:
                        pass
        return "\n".join(parts).lower()

    def get_user_meeting(self, meeting_id: str, user_id: str) -> Optional[Meeting]:
        m = self.get_meeting(meeting_id)
        return m if m and m.user_id == user_id else None

    def update_meeting_fields(self, meeting_id: str, **fields) -> Optional[Meeting]:
        allowed = {"my_notes", "title", "template_id", "deleted_at"}
        cols = [k for k in fields if k in allowed]
        if not cols:
            return self.get_meeting(meeting_id)
        sql = f"UPDATE meetings SET {', '.join(c + ' = ?' for c in cols)} WHERE id = ?"
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(sql, tuple(fields[c] for c in cols) + (meeting_id,))
            finally:
                conn.close()
        return self.get_meeting(meeting_id)

    def purge_meeting(self, meeting_id: str) -> None:
        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute("DELETE FROM folder_notes WHERE meeting_id = ?", (meeting_id,))
                    conn.execute("DELETE FROM meetings WHERE id = ?", (meeting_id,))
            finally:
                conn.close()

    # --- Folders ---

    def _run(self, sql: str, params: tuple = (), write: bool = False, one: bool = False):
        with self._lock:
            conn = self._get_connection()
            try:
                if write:
                    with conn:
                        cur = conn.execute(sql, params)
                        return cur.rowcount
                cur = conn.execute(sql, params)
                rows = [dict(r) for r in cur.fetchall()]
                return (rows[0] if rows else None) if one else rows
            finally:
                conn.close()

    def create_folder(self, user_id: str, name: str) -> dict:
        fid = f"fld_{uuid.uuid4().hex[:16]}"
        now = datetime.now().isoformat()
        self._run("INSERT INTO folders (id, user_id, name, created_at) VALUES (?, ?, ?, ?)",
                  (fid, user_id, name, now), write=True)
        return self.get_folder(fid, user_id)

    def get_folder(self, folder_id: str, user_id: str) -> Optional[dict]:
        return self._run(
            """SELECT f.id, f.name, f.created_at,
                      (SELECT COUNT(*) FROM folder_notes fn JOIN meetings m ON m.id = fn.meeting_id
                        WHERE fn.folder_id = f.id AND m.deleted_at IS NULL) AS note_count
               FROM folders f WHERE f.id = ? AND f.user_id = ?""",
            (folder_id, user_id), one=True)

    def list_folders(self, user_id: str) -> List[dict]:
        return self._run(
            """SELECT f.id, f.name, f.created_at,
                      (SELECT COUNT(*) FROM folder_notes fn JOIN meetings m ON m.id = fn.meeting_id
                        WHERE fn.folder_id = f.id AND m.deleted_at IS NULL) AS note_count
               FROM folders f WHERE f.user_id = ? ORDER BY f.created_at ASC""", (user_id,))

    def rename_folder(self, folder_id: str, user_id: str, name: str) -> Optional[dict]:
        n = self._run("UPDATE folders SET name = ? WHERE id = ? AND user_id = ?",
                      (name, folder_id, user_id), write=True)
        return self.get_folder(folder_id, user_id) if n else None

    def delete_folder(self, folder_id: str, user_id: str) -> bool:
        if not self.get_folder(folder_id, user_id):
            return False
        self._run("DELETE FROM folder_notes WHERE folder_id = ?", (folder_id,), write=True)
        self._run("DELETE FROM folders WHERE id = ? AND user_id = ?", (folder_id, user_id), write=True)
        return True

    def add_note_to_folder(self, folder_id: str, meeting_id: str) -> None:
        self._run("INSERT OR IGNORE INTO folder_notes (folder_id, meeting_id, added_at) VALUES (?, ?, ?)",
                  (folder_id, meeting_id, datetime.now().isoformat()), write=True)

    def remove_note_from_folder(self, folder_id: str, meeting_id: str) -> None:
        self._run("DELETE FROM folder_notes WHERE folder_id = ? AND meeting_id = ?",
                  (folder_id, meeting_id), write=True)

    # --- User templates ---

    def create_user_template(self, user_id: str, name: str, description: str, sections_json: str) -> dict:
        tid = f"tpl_{uuid.uuid4().hex[:16]}"
        self._run(
            "INSERT INTO user_templates (id, user_id, name, description, sections_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (tid, user_id, name, description, sections_json, datetime.now().isoformat()), write=True)
        return self.get_user_template(tid, user_id)

    def get_user_template(self, template_id: str, user_id: str) -> Optional[dict]:
        return self._run("SELECT * FROM user_templates WHERE id = ? AND user_id = ?",
                         (template_id, user_id), one=True)

    def list_user_templates(self, user_id: str) -> List[dict]:
        return self._run("SELECT * FROM user_templates WHERE user_id = ? ORDER BY created_at ASC", (user_id,))

    def delete_user_template(self, template_id: str, user_id: str) -> bool:
        return self._run("DELETE FROM user_templates WHERE id = ? AND user_id = ?",
                         (template_id, user_id), write=True) > 0


    def update_status(
        self,
        meeting_id: str,
        status: BotState,
        error_message: Optional[str] = None,
        started_at: Optional[str] = None,
        ended_at: Optional[str] = None,
    ) -> Optional[Meeting]:
        with self._lock:
            conn = self._get_connection()
            try:
                # Protect terminal STOPPED / ERROR state from being overwritten by active pipeline states
                cursor = conn.execute("SELECT status FROM meetings WHERE id = ?", (meeting_id,))
                row = cursor.fetchone()
                if row:
                    curr_status = row["status"]
                    if curr_status in (BotState.STOPPED.value, BotState.ERROR.value) and status not in (BotState.STOPPED, BotState.ERROR):
                        return self._build_meeting(dict(row))

                fields = ["status = ?"]
                values = [status.value]

                if error_message is not None:
                    fields.append("error_message = ?")
                    values.append(error_message)

                if started_at is not None:
                    fields.append("started_at = ?")
                    values.append(started_at)

                if ended_at is not None:
                    fields.append("ended_at = ?")
                    values.append(ended_at)

                values.append(meeting_id)
                sql = f"UPDATE meetings SET {', '.join(fields)} WHERE id = ?"

                with conn:
                    conn.execute(sql, tuple(values))
            finally:
                conn.close()

        return self.get_meeting(meeting_id)

    def update_artifacts(
        self,
        meeting_id: str,
        audio_path: Optional[str] = None,
        transcript_txt_path: Optional[str] = None,
        transcript_json_path: Optional[str] = None,
        notes_path: Optional[str] = None,
        summary_path: Optional[str] = None,
    ) -> Optional[Meeting]:
        fields = []
        values = []

        if audio_path is not None:
            fields.append("audio_path = ?")
            values.append(audio_path)
        if transcript_txt_path is not None:
            fields.append("transcript_txt_path = ?")
            values.append(transcript_txt_path)
        if transcript_json_path is not None:
            fields.append("transcript_json_path = ?")
            values.append(transcript_json_path)
        if notes_path is not None:
            fields.append("notes_path = ?")
            values.append(notes_path)
        if summary_path is not None:
            fields.append("summary_path = ?")
            values.append(summary_path)

        if not fields:
            return self.get_meeting(meeting_id)

        values.append(meeting_id)
        sql = f"UPDATE meetings SET {', '.join(fields)} WHERE id = ?"

        with self._lock:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(sql, tuple(values))
            finally:
                conn.close()

        return self.get_meeting(meeting_id)

    def fail_stuck_meetings(self) -> int:
        """After a restart, mark meetings left mid-processing as ERROR so users can retry."""
        stuck = (
            BotState.MEETING_ENDED.value,
            BotState.TRANSCRIBING.value,
            BotState.GENERATING_NOTES.value,
            BotState.GENERATING_SUMMARY.value,
        )
        marks = ", ".join("?" for _ in stuck)
        sql = f"UPDATE meetings SET status = ?, error_message = ? WHERE status IN ({marks})"
        params = (BotState.ERROR.value, "The server restarted while this meeting was processing. Press Retry.") + stuck
        return self._run(sql, params, write=True)

    def reset_for_retry(self, meeting_id: str) -> int:
        """Move an ERROR meeting back to MEETING_ENDED. Returns 0 if the meeting was not in ERROR."""
        return self._run(
            "UPDATE meetings SET status = ?, error_message = NULL WHERE id = ? AND status = ?",
            (BotState.MEETING_ENDED.value, meeting_id, BotState.ERROR.value),
            write=True,
        )


db = Database()
