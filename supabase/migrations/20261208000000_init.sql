-- Zorva core schema for Supabase Postgres. Idempotent: safe to re-run.
-- Timestamps are ISO-8601 UTC text, matching the app's models.
-- The backend connects with the database role (bypasses RLS). RLS is enabled with NO
-- policies so the public anon/authenticated PostgREST keys can read or write nothing.

create table if not exists users (
  id text primary key,
  email text not null,
  full_name text not null,
  created_at text not null,
  password_hash text,
  salt text
);
create unique index if not exists idx_users_email_lower on users (lower(email));

create table if not exists meeting_accounts (
  id text primary key,
  user_id text not null references users(id) on delete cascade,
  email text not null,
  display_name text not null,
  platform text not null,
  status text not null,
  is_default integer not null default 0,
  session_profile_path text,
  created_at text not null,
  updated_at text
);
create index if not exists idx_accounts_user_id on meeting_accounts (user_id);

create table if not exists meetings (
  id text primary key,
  meet_url text not null,
  status text not null,
  error_message text,
  created_at text not null,
  started_at text,
  ended_at text,
  audio_path text,
  transcript_txt_path text,
  transcript_json_path text,
  notes_path text,
  summary_path text,
  platform text default 'GOOGLE_MEET',
  user_id text references users(id) on delete cascade,
  meeting_account_id text references meeting_accounts(id) on delete set null,
  my_notes text not null default '',
  title text,
  template_id text,
  deleted_at text
);
create index if not exists idx_meetings_user_created on meetings (user_id, created_at desc);
create index if not exists idx_meetings_created_at on meetings (created_at desc);
create index if not exists idx_meetings_account on meetings (meeting_account_id);

create table if not exists folders (
  id text primary key,
  user_id text not null references users(id) on delete cascade,
  name text not null,
  created_at text not null
);
create index if not exists idx_folders_user on folders (user_id);

create table if not exists folder_notes (
  folder_id text not null references folders(id) on delete cascade,
  meeting_id text not null references meetings(id) on delete cascade,
  added_at text not null,
  primary key (folder_id, meeting_id)
);
create index if not exists idx_folder_notes_meeting on folder_notes (meeting_id);

create table if not exists user_templates (
  id text primary key,
  user_id text not null references users(id) on delete cascade,
  name text not null,
  description text not null default '',
  sections_json text not null,
  created_at text not null
);
create index if not exists idx_user_templates_user on user_templates (user_id);

create table if not exists user_sessions (
  token_hash text primary key,
  user_id text not null references users(id) on delete cascade,
  created_at text not null,
  expires_at text not null,
  ip_address text,
  user_agent text
);
create index if not exists idx_sessions_user_id on user_sessions (user_id);
create index if not exists idx_sessions_expires_at on user_sessions (expires_at);

alter table users enable row level security;
alter table meeting_accounts enable row level security;
alter table meetings enable row level security;
alter table folders enable row level security;
alter table folder_notes enable row level security;
alter table user_templates enable row level security;
alter table user_sessions enable row level security;
