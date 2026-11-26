# Recon map: Granola (desktop + web viewer, notes slice)

Scope: the meeting-notepad loop only: ambient note taking during a call, AI "enhanced" notes merged with the user's own notes, templates, transcript with provenance, folders, sharing, and chat over notes. Excluded: mobile apps, Apple Watch, admin/compliance, CRM integrations.
For: Zorva's own web app at `/app` (own brand, Oura theme). Inspiration for UX patterns only; no code, copy, or assets from the original.
Date: 2026-11-26
Method: public pages only (marketing site, help center, pricing, changelog, public API docs). No account used, no network inspection.

## Sources

| # | source | URL | notes |
| --- | --- | --- | --- |
| 1 | marketing site | https://www.granola.ai | positioning, "no bot" pitch |
| 2 | pricing | https://www.granola.ai/pricing | Basic $0 (30-day history), Business $14, Enterprise $35 |
| 3 | changelog | https://www.granola.ai/updates | briefs, chat with citations, recipes, MCP, @mentions, trash restore |
| 4 | help: transcription | https://docs.granola.ai/help-center/taking-notes/transcription.md | capture triggers, transcript bubbles, speaker labels |
| 5 | help: enhanced notes | https://docs.granola.ai/help-center/taking-notes/ai-enhanced-notes.md | merge of typed notes + transcript, provenance, regenerate |
| 6 | help: templates | https://docs.granola.ai/help-center/taking-notes/customise-notes-with-templates.md | "/" in notes, template manager, sharing scope |
| 7 | help: spaces & folders | https://docs.granola.ai/help-center/sharing/folders/spaces-and-folders.md | multi-folder membership, roles, link sharing |
| 8 | integrations | https://www.granola.ai/integrations | Slack, Notion, HubSpot, Zapier, MCP |
| 9 | public API docs | https://docs.granola.ai/introduction | notes, transcripts, search, folders, webhooks |
| 10 | help index | https://docs.granola.ai/llms.txt | full article list (recipes, people, briefs listed but not opened) |

## Core loop

You type rough private notes while a meeting is transcribed; when it ends, AI merges your notes with the transcript into clean, structured notes (in a chosen template), where every line can be traced back to what was said, and the result is searchable, shareable and chat-able.

## Screens

| ID | screen | route / how to reach | purpose | key components | states seen |
| --- | --- | --- | --- | --- | --- |
| S01 | Home / upcoming + recent | app home | calendar-linked upcoming meetings, recent notes | meeting list grouped by day, "+ New note" | empty, filled, loading |
| S02 | Note editor | open any note | the notepad: title, private notes, enhanced output | title, "My notes" / "Enhanced" tabs, template picker, regenerate, "Ask anything" bar | empty, recording, enhancing, enhanced, error |
| S03 | Transcript panel | waveform button in S02 | live/after transcript | colour-coded bubbles (mic vs system audio), search, copy, delete chunk | live, complete, empty |
| S04 | Provenance popover | magnifier on an enhanced line | prove a summary line | source summary + matching quotes, click to jump to transcript | open, no-match |
| S05 | Template picker / manager | note menu, workspace menu | choose/create templates | built-in list, custom template editor (sections + prompts), sharing scope | list, editing |
| S06 | Sidebar: folders/spaces | Cmd/Ctrl+S | organise notes | folder list, multi-select, drag to folder, auto-add recurring | collapsed, filled |
| S07 | Folder view | click folder | notes in a folder, folder-wide chat | note list, folder chat, share button | empty, filled |
| S08 | Share dialog | share in S02/S07 | email invite roles, link access levels | role select (owner/collaborator/viewer), link scope | default, shared |
| S09 | Chat over notes | "Ask anything" / chat page | questions across one or many meetings | prompt bar, answer with citations, recipes (saved prompts) | empty, answering, answered |
| S10 | Recipes | chat menu | saved reusable prompts | list, create/edit | empty, filled |
| S11 | People / companies (listed only) | sidebar | directory built from attendees | list of people with their meetings | not opened |
| S12 | Pre-meeting brief (listed only) | note open before call | context from past meetings | brief card | not opened |
| S13 | Trash | sidebar | restore deleted notes | list, restore | empty, filled |
| S14 | Settings | workspace menu | preferences, profile, connectors, API keys | toggles, key list | default |
| S15 | Public web viewer | share link | read-only note | summary only (no transcript on web) | viewable, no access |

## Flows

```
F01 Take notes in a meeting (the core loop)
    S01 -> S02 (type notes, transcription on) -> call ends -> auto-enhance -> S02 Enhanced
    happy path clicks: 2 (open note, nothing else; enhance is automatic)
    edge: no audio captured, long silence, resume transcription, regenerate warns about overwriting edits

F02 Re-run with a different template
    S02 -> template picker (S05) -> pick -> regenerate
    happy path clicks: 3
    edge: user edited the output (warn before overwriting)

F03 Verify a line
    S02 -> magnifier (S04) -> click quote -> S03 scrolls to that spot
    happy path clicks: 2

F04 File and share
    S02 -> add to folder (S06) -> share (S08) -> invite or copy link
    happy path clicks: 4
    edge: viewer without access, web viewer sees no transcript

F05 Ask across meetings
    S09 -> prompt (or recipe) -> answer with citations -> click citation -> S02/S03
    happy path clicks: 2

F06 Clean up
    S02 delete -> S13 trash -> restore
```

## Components

| component | variants | states | used on |
| --- | --- | --- | --- |
| Button | primary, secondary, ghost, danger, icon | default, hover, focus, disabled, loading | all |
| Notepad editor | rich text with "/" command menu (templates) | empty, typing, read-only | S02 |
| Tabs | underline/pill | active, hover | S02 |
| Transcript bubble | mic (right/green), system (left/gray) | normal, highlighted (jump target), selected | S03 |
| Provenance popover | with 1..n quotes | open, closed | S04 |
| Template card | built-in, custom, shared | selected, hover | S05 |
| Prompt bar | with recipe chips | empty, typing, sending | S02, S09 |
| Citation chip | numbered | hover, click | S09 |
| Folder row | personal, shared | selected, drop target | S06 |
| Share dialog | invite / link | default, error | S08 |
| Toast | success, error | auto-dismiss | all |
| Empty state | per screen | static | all lists |

## Inferred data model

```
Note        id, owner_id, title, meeting_id?, my_notes (rich text), enhanced (rich text),
            template_id, status (empty|recording|enhancing|enhanced|error), created_at, deleted_at
            evidence: S02 tabs, help "AI enhanced notes", trash S13        confidence: high
TranscriptChunk  id, note_id, start_ms, end_ms, speaker (me|them|name), source (mic|system), text
            evidence: S03 bubbles, API get-transcript                       confidence: high
EnhancedLine     id, note_id, text, from_user_note (bool), chunk_refs[]
            evidence: S04 provenance, black highlight for user-origin       confidence: medium
Template    id, owner_id, name, sections[{title, prompt}], scope (private|domain|builtin)
            evidence: help "templates"                                      confidence: high
Folder      id, owner_id, name, share_mode; Folder n-n Note
            evidence: help spaces & folders                                 confidence: high
Share       folder_id|note_id, principal (email|link), role (owner|collaborator|viewer)
            evidence: S08                                                   confidence: high
Recipe      id, owner_id, name, prompt
            evidence: changelog, help index                                 confidence: medium
ChatThread / ChatMessage  id, scope (note|folder|all), messages[{role, text, citations[]}]
            evidence: S09                                                   confidence: medium
Meeting     id, title, start_at, end_at, attendees[], platform, url         (Zorva already has this)
```

Relationships: User 1-n Note; Note n-n Folder; Note 1-n TranscriptChunk; Note 1-n EnhancedLine; EnhancedLine n-n TranscriptChunk; Folder 1-n Share; User 1-n Template/Recipe; Meeting 1-1 Note.

## Feature matrix

See `features.csv`.

## Out of scope (cannot or should not be cloned)

- Granola's brand, logo, copy, illustrations, template wording: Zorva writes its own.
- Device-level audio capture with no meeting bot: Zorva joins as a bot via Playwright (existing); different mechanism, same UX target.
- Mobile apps, Apple Watch, voice typing, live-meeting overlay indicator.
- Enterprise admin: SSO/SCIM, HIPAA, audit/legal-hold APIs, retention policies.
- Third-party CRM and Zapier integrations; MCP server.
- Their hosted models and the 32-language transcription stack.

## Size

Screens 15 (13 in scope), flows 6, entities 9 (3 already exist in Zorva). Hard parts: (1) the notes+transcript merge prompt with line-level provenance, (2) a rich-text editor with a "/" command menu, (3) multi-user sharing/permissions (Zorva is currently single-user-owned meetings). Size: **M** for the single-user notepad slice (S02-S05, S06, S13, S09 basic); sharing/permissions pushes it to **L**.
