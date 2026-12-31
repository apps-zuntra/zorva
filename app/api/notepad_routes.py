"""Notepad routes: autosave, enhance, lines, chat, trash, folders and templates."""
import json
import re
import difflib
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app import notepad_llm
from app.api.auth import get_current_user
from app.config import settings
from app.database import BotState, db, Meeting
from app.database.models import User
from app.templates_builtin import BUILTIN_TEMPLATES, get_builtin_template

notepad_router = APIRouter(prefix="/meetings", tags=["notepad"])
chat_router = APIRouter(tags=["chat"])
templates_router = APIRouter(prefix="/templates", tags=["templates"])
folders_router = APIRouter(prefix="/folders", tags=["folders"])

MAX_NOTES_CHARS = 200_000
MAX_PROMPT_TRANSCRIPT = 120_000


def _404(what: str = "Meeting"):
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


def _own_meeting(meeting_id: str, user: User) -> Meeting:
    m = db.get_user_meeting(meeting_id, user.id)
    if not m:
        raise _404()
    return m


def _own_folder(folder_id: str, user: User) -> dict:
    f = db.get_folder(folder_id, user.id)
    if not f:
        raise _404("Folder")
    return f


def _llm(prompt: str) -> str:
    try:
        return notepad_llm.call_llm(prompt)
    except notepad_llm.LLMUnavailable as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))


# --- file helpers ---

def _read(path: Optional[str], fallback: Path) -> str:
    for cand in (Path(path) if path else None, fallback):
        try:
            if cand and cand.exists():
                return cand.read_text(encoding="utf-8")
        except Exception:
            pass
    return ""


def _transcript(m: Meeting) -> str:
    return _read(m.transcript_txt_path, settings.meetings_dir / m.id / "transcript" / "transcript.txt")


def _notes(m: Meeting) -> str:
    return _read(m.notes_path, settings.meetings_dir / m.id / "notes" / "notes.md")


def _segments(m: Meeting) -> List[dict]:
    raw = _read(m.transcript_json_path, settings.meetings_dir / m.id / "transcript" / "transcript.json")
    try:
        segs = json.loads(raw).get("segments", []) if raw else []
        return [s for s in segs if isinstance(s, dict) and s.get("text")]
    except Exception:
        return []


def _lines_file(m: Meeting) -> Path:
    return settings.meetings_dir / m.id / "notes" / "enhanced_lines.json"


def _find_template(template_id: str, user: User) -> Optional[dict]:
    b = get_builtin_template(template_id)
    if b:
        return b
    row = db.get_user_template(template_id, user.id)
    return _present_template(row) if row else None


def _present_template(row: dict) -> dict:
    try:
        sections = json.loads(row["sections_json"])
    except Exception:
        sections = []
    return {"id": row["id"], "name": row["name"], "description": row["description"],
            "builtin": False, "sections": sections}


def _extract_json(text: str) -> Any:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])
        raise


# --- fuzzy matching ---

def _tokens(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", s.lower()) if len(w) > 2}


def _match_segments(text: str, segs: List[dict], transcript: str, top: int = 2) -> List[dict]:
    """Keyword-overlap match of one output line against transcript segments/lines."""
    toks = _tokens(text)
    if not toks:
        return []
    cands = []
    if segs:
        for s in segs:
            start = s.get("start")
            cands.append((s["text"], int(float(start) * 1000) if start is not None else None, s.get("speaker")))
    else:
        for ln in transcript.splitlines():
            ln = re.sub(r"^\[[^\]]*\]\s*", "", ln).strip()
            if ln:
                cands.append((ln, None, None))
    scored = []
    for t, ms, sp in cands:
        ct = _tokens(t)
        if not ct:
            continue
        overlap = len(toks & ct) / max(1, min(len(toks), len(ct)))
        if overlap >= 0.5 and len(toks & ct) >= 2 or (len(toks) == 1 and toks <= ct):
            scored.append((overlap, t, ms, sp))
    scored.sort(key=lambda x: -x[0])
    return [{"start_ms": ms, "speaker": sp, "text": t} for _, t, ms, sp in scored[:top]]


def _derives_from_notes(text: str, my_notes: str) -> bool:
    if not my_notes.strip():
        return False
    toks = _tokens(text)
    for ln in my_notes.splitlines():
        lt = _tokens(ln)
        if lt and len(toks & lt) / len(lt) >= 0.6:
            return True
        if ln.strip() and difflib.SequenceMatcher(None, ln.strip().lower(), text.lower()).ratio() > 0.75:
            return True
    return False


def _lines_from_markdown(md: str, my_notes: str, segs: List[dict], transcript: str) -> List[dict]:
    out = []
    section = ""
    for raw in md.splitlines():
        t = raw.strip()
        if not t:
            continue
        if t.startswith("#"):
            section = re.sub(r"^#+\s*", "", t).strip()
            continue
        t = re.sub(r"^[-*•]\s+|^\d+[.)]\s+", "", t).strip()
        if not t:
            continue
        out.append({
            "id": f"l{len(out) + 1}",
            "text": t,
            "section": section,
            "from_user_note": _derives_from_notes(t, my_notes),
            "quotes": _match_segments(t, segs, transcript),
        })
    return out


# --- models ---

class MeetingPatch(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    my_notes: Optional[str] = Field(default=None, max_length=MAX_NOTES_CHARS)


class EnhanceRequest(BaseModel):
    template_id: Optional[str] = None


class RenameSpeakerRequest(BaseModel):
    old: str
    new: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    folder_id: Optional[str] = None


class Section(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    prompt: str = Field(default="", max_length=2000)


class TemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    sections: List[Section] = Field(..., min_length=1, max_length=30)


class FolderBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)


# --- meeting notepad routes ---

@notepad_router.patch("/{meeting_id}", response_model=Meeting)
async def patch_meeting(meeting_id: str, payload: MeetingPatch, user: User = Depends(get_current_user)):
    _own_meeting(meeting_id, user)
    fields = {}
    if payload.title is not None:
        fields["title"] = payload.title.strip() or None
    if payload.my_notes is not None:
        fields["my_notes"] = payload.my_notes
    return db.update_meeting_fields(meeting_id, **fields)


@notepad_router.post("/{meeting_id}/enhance", response_model=Meeting)
async def enhance_meeting(meeting_id: str, payload: Optional[EnhanceRequest] = None,
                          user: User = Depends(get_current_user)):
    m = _own_meeting(meeting_id, user)
    template_id = (payload.template_id if payload else None) or m.template_id or "general"
    tpl = _find_template(template_id, user)
    if not tpl:
        raise _404("Template")
    transcript = _transcript(m)
    if not transcript.strip() and not m.my_notes.strip():
        raise HTTPException(status_code=400, detail="Nothing to enhance: add notes or a transcript first.")
    sections = "\n".join(f"- {s['title']}: {s.get('prompt', '')}" for s in tpl["sections"])
    prompt = (
        "You turn meeting material into clear notes. Use ONLY the transcript and the user's own notes below; "
        "never invent facts. Organise the output under these template sections:\n"
        f"{sections}\n\n"
        "Return ONLY JSON: {\"lines\":[{\"text\":str,\"section\":str,\"from_user_note\":bool}]}. "
        "Each line is one short bullet. Set from_user_note=true when the line expands or restates something "
        "in the user's notes.\n\n"
        f"=== USER NOTES ===\n{m.my_notes or '(none)'}\n\n"
        f"=== TRANSCRIPT ===\n{transcript[:MAX_PROMPT_TRANSCRIPT] or '(none)'}\n"
    )
    raw = _llm(prompt)
    try:
        data = _extract_json(raw)
        items = [x for x in data["lines"] if isinstance(x, dict) and str(x.get("text", "")).strip()]
        if not items:
            raise ValueError("no lines")
    except Exception:
        raise HTTPException(status_code=502, detail="The AI returned an unreadable response. Try again.")
    segs = _segments(m)
    md_parts: List[str] = []
    lines: List[dict] = []
    current = None
    for it in items:
        sec = str(it.get("section") or "").strip()
        if sec and sec != current:
            md_parts.append(f"\n## {sec}")
            current = sec
        text = str(it["text"]).strip()
        md_parts.append(f"- {text}")
        lines.append({
            "id": f"l{len(lines) + 1}",
            "text": text,
            "section": sec,
            "from_user_note": bool(it.get("from_user_note")) or _derives_from_notes(text, m.my_notes),
            "quotes": _match_segments(text, segs, transcript),
        })
    notes_dir = settings.meetings_dir / m.id / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    notes_file = notes_dir / "notes.md"
    notes_file.write_text("\n".join(md_parts).strip() + "\n", encoding="utf-8")
    _lines_file(m).write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
    db.update_artifacts(m.id, notes_path=str(notes_file))
    if m.status == BotState.COMPLETED and m.error_message:
        next_err = "" if m.summary_path else "The summary could not be generated. Your transcript and notes are saved."
        db.update_status(m.id, BotState.COMPLETED, error_message=next_err)
    return db.update_meeting_fields(m.id, template_id=tpl["id"])


@notepad_router.get("/{meeting_id}/lines")
async def meeting_lines(meeting_id: str, user: User = Depends(get_current_user)):
    m = _own_meeting(meeting_id, user)
    notes_md = _notes(m)
    stored = _lines_file(m)
    if stored.exists() and notes_md:
        try:
            lines = json.loads(stored.read_text(encoding="utf-8"))
            if isinstance(lines, list):
                return {"lines": lines}
        except Exception:
            pass
    # Fallback: split notes by bullet and fuzzy-match quotes (no LLM needed)
    return {"lines": _lines_from_markdown(notes_md, m.my_notes, _segments(m), _transcript(m))}


_GENERIC_SPEAKER_RE = re.compile(r"^(Them|Me|Speaker) \d+$")
_LINE_PREFIX_RE = re.compile(r"^((?:\[\d{1,2}:\d{2}(?::\d{2})?\]\s*)?)([^:\[\]\r\n]+?):(?=\s|$)", re.MULTILINE)


def _resolve_path(path: Optional[str], fallback: Path) -> Optional[Path]:
    for cand in (Path(path) if path else None, fallback):
        if cand and cand.exists():
            return cand
    return None


def _replace_prefixes(text: str, old: str, new: str) -> str:
    def _repl(match: re.Match) -> str:
        if match.group(2).strip() == old:
            return f"{match.group(1)}{new}:"
        return match.group(0)

    return _LINE_PREFIX_RE.sub(_repl, text)


@notepad_router.post("/{meeting_id}/rename-speaker")
async def rename_speaker(meeting_id: str, payload: RenameSpeakerRequest, user: User = Depends(get_current_user)):
    old = payload.old.strip()
    new = payload.new.strip()
    if not old or not new:
        raise HTTPException(status_code=400, detail="Speaker name cannot be empty.")
    if old == new:
        raise HTTPException(status_code=400, detail="New speaker name must be different.")
    if len(new) > 40:
        raise HTTPException(status_code=400, detail="Speaker name must be 40 characters or fewer.")
    if any(c in new for c in (":", "[", "]")) or any(ord(c) < 32 or ord(c) == 127 for c in new):
        raise HTTPException(status_code=400, detail="Speaker name contains invalid characters.")
    if old.lower() in ("me", "you") or new.lower() in ("me", "you"):
        raise HTTPException(status_code=400, detail='Cannot rename "Me" or "You".')

    m = _own_meeting(meeting_id, user)
    if m.status != BotState.COMPLETED:
        raise HTTPException(status_code=409, detail="Speakers can only be renamed after processing is complete.")

    txt_path = _resolve_path(m.transcript_txt_path, settings.meetings_dir / m.id / "transcript" / "transcript.txt")
    json_path = _resolve_path(m.transcript_json_path, settings.meetings_dir / m.id / "transcript" / "transcript.json")
    txt_raw = txt_path.read_text(encoding="utf-8") if txt_path else ""
    json_data = None
    if json_path:
        try:
            json_data = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            json_data = None

    speakers: set[str] = set()
    if isinstance(json_data, dict) and isinstance(json_data.get("segments"), list):
        for seg in json_data["segments"]:
            if isinstance(seg, dict) and isinstance(seg.get("speaker"), str) and seg["speaker"].strip():
                speakers.add(seg["speaker"].strip())
    if txt_raw:
        for match in _LINE_PREFIX_RE.finditer(txt_raw):
            sp = match.group(2).strip()
            if sp:
                speakers.add(sp)

    if old not in speakers:
        raise _404("Speaker")
    if any(s != old and s.lower() == new.lower() for s in speakers):
        raise HTTPException(status_code=409, detail="A speaker with that name already exists.")

    if txt_path:
        txt_path.write_text(_replace_prefixes(txt_raw, old, new), encoding="utf-8")

    if json_path and isinstance(json_data, dict):
        if isinstance(json_data.get("segments"), list):
            for seg in json_data["segments"]:
                if isinstance(seg, dict) and isinstance(seg.get("speaker"), str) and seg["speaker"].strip() == old:
                    seg["speaker"] = new
        if isinstance(json_data.get("text"), str):
            json_data["text"] = _replace_prefixes(json_data["text"], old, new)
        json_path.write_text(json.dumps(json_data, ensure_ascii=False), encoding="utf-8")

    if _GENERIC_SPEAKER_RE.match(old):
        whole_re = re.compile(rf"(?<!\w){re.escape(old)}(?!\w)")
        replace_whole = lambda s: whole_re.sub(lambda _: new, s)
        for p in (
            _resolve_path(m.notes_path, settings.meetings_dir / m.id / "notes" / "notes.md"),
            _resolve_path(m.summary_path, settings.meetings_dir / m.id / "summary" / "summary.md"),
        ):
            if p:
                p.write_text(replace_whole(p.read_text(encoding="utf-8")), encoding="utf-8")
        lines_path = _lines_file(m)
        if lines_path.exists():
            try:
                lines_data = json.loads(lines_path.read_text(encoding="utf-8"))
            except Exception:
                lines_data = None
            if isinstance(lines_data, list):
                for line in lines_data:
                    if not isinstance(line, dict):
                        continue
                    for key in ("text", "section"):
                        if isinstance(line.get(key), str):
                            line[key] = replace_whole(line[key])
                    if isinstance(line.get("quotes"), list):
                        for q in line["quotes"]:
                            if not isinstance(q, dict):
                                continue
                            for qkey in ("text", "speaker"):
                                if isinstance(q.get(qkey), str):
                                    q[qkey] = replace_whole(q[qkey])
                lines_path.write_text(json.dumps(lines_data, ensure_ascii=False), encoding="utf-8")

    return {"ok": True, "old": old, "new": new}


def _chat_context(m: Meeting) -> str:
    return (f"[Note: {m.title or m.meet_url or m.id}]\nMy notes:\n{m.my_notes}\n"
            f"Enhanced notes:\n{_notes(m)}\nTranscript:\n{_transcript(m)[:MAX_PROMPT_TRANSCRIPT]}")


def _parse_answer(raw: str) -> dict:
    try:
        d = _extract_json(raw)
        if isinstance(d, dict) and "answer" in d:
            return d
    except Exception:
        pass
    return {"answer": raw.strip(), "citations": []}


@notepad_router.post("/{meeting_id}/chat")
async def chat_meeting(meeting_id: str, payload: ChatRequest, user: User = Depends(get_current_user)):
    m = _own_meeting(meeting_id, user)
    prompt = (
        "Answer the question using ONLY the material below. If the answer is not there, say so. "
        "Return JSON: {\"answer\":str,\"citations\":[{\"quote\":str}]} where each quote is copied verbatim.\n\n"
        f"{_chat_context(m)}\n\nQuestion: {payload.question}"
    )
    d = _parse_answer(_llm(prompt))
    segs, transcript = _segments(m), _transcript(m)
    cites = []
    for c in d.get("citations") or []:
        q = str(c.get("quote", "") if isinstance(c, dict) else c).strip()
        if not q:
            continue
        hit = _match_segments(q, segs, transcript, top=1)
        cites.append({"quote": q, "start_ms": hit[0]["start_ms"] if hit else None})
    return {"answer": str(d.get("answer", "")), "citations": cites}


@chat_router.post("/chat")
async def chat_all(payload: ChatRequest, user: User = Depends(get_current_user)):
    if payload.folder_id:
        _own_folder(payload.folder_id, user)
    metas = db.list_meetings(limit=100, user_id=user.id, folder_id=payload.folder_id)
    qt = _tokens(payload.question)
    scored = []
    for m in metas:
        hay = db.meeting_search_text(m)
        score = len(qt & _tokens(hay))
        if score:
            scored.append((score, m))
    scored.sort(key=lambda x: -x[0])
    top = [m for _, m in scored[:4]]
    if not top:
        return {"answer": "I could not find anything relevant in your notes.", "citations": []}
    ctx = "\n\n".join(f"[meeting_id={m.id}]\n{_chat_context(m)[:30000]}" for m in top)
    prompt = (
        "Answer using ONLY the notes below. Return JSON: "
        "{\"answer\":str,\"citations\":[{\"meeting_id\":str,\"quote\":str}]} with verbatim quotes.\n\n"
        f"{ctx}\n\nQuestion: {payload.question}"
    )
    d = _parse_answer(_llm(prompt))
    by_id = {m.id: m for m in top}
    cites = []
    for c in d.get("citations") or []:
        if not isinstance(c, dict) or c.get("meeting_id") not in by_id:
            continue  # drop anything not from the caller's retrieved notes
        m = by_id[c["meeting_id"]]
        cites.append({"meeting_id": m.id, "title": m.title, "quote": str(c.get("quote", ""))})
    return {"answer": str(d.get("answer", "")), "citations": cites}


# --- trash ---

@notepad_router.delete("/{meeting_id}")
async def delete_meeting(meeting_id: str, permanent: bool = Query(default=False),
                         user: User = Depends(get_current_user)):
    m = _own_meeting(meeting_id, user)
    if permanent:
        if not m.deleted_at:
            raise HTTPException(status_code=400, detail="Move the note to trash before deleting it permanently.")
        db.purge_meeting(m.id)
        import shutil
        shutil.rmtree(settings.meetings_dir / m.id, ignore_errors=True)
        return {"ok": True}
    from datetime import datetime
    db.update_meeting_fields(m.id, deleted_at=m.deleted_at or datetime.now().isoformat())
    return {"ok": True}


@notepad_router.post("/{meeting_id}/restore", response_model=Meeting)
async def restore_meeting(meeting_id: str, user: User = Depends(get_current_user)):
    _own_meeting(meeting_id, user)
    return db.update_meeting_fields(meeting_id, deleted_at=None)


# --- templates ---

@templates_router.get("")
async def list_templates(user: User = Depends(get_current_user)):
    return list(BUILTIN_TEMPLATES) + [_present_template(r) for r in db.list_user_templates(user.id)]


@templates_router.post("", status_code=status.HTTP_201_CREATED)
async def create_template(payload: TemplateCreate, user: User = Depends(get_current_user)):
    row = db.create_user_template(
        user.id, payload.name.strip(), payload.description.strip(),
        json.dumps([s.model_dump() for s in payload.sections]))
    return _present_template(row)


@templates_router.delete("/{template_id}")
async def delete_template(template_id: str, user: User = Depends(get_current_user)):
    if get_builtin_template(template_id):
        raise HTTPException(status_code=400, detail="Built-in templates cannot be deleted.")
    if not db.delete_user_template(template_id, user.id):
        raise _404("Template")
    return {"ok": True}


# --- folders ---

@folders_router.get("")
async def list_folders(user: User = Depends(get_current_user)):
    return db.list_folders(user.id)


@folders_router.post("", status_code=status.HTTP_201_CREATED)
async def create_folder(payload: FolderBody, user: User = Depends(get_current_user)):
    return db.create_folder(user.id, payload.name.strip())


@folders_router.patch("/{folder_id}")
async def rename_folder(folder_id: str, payload: FolderBody, user: User = Depends(get_current_user)):
    f = db.rename_folder(folder_id, user.id, payload.name.strip())
    if not f:
        raise _404("Folder")
    return f


@folders_router.delete("/{folder_id}")
async def delete_folder(folder_id: str, user: User = Depends(get_current_user)):
    if not db.delete_folder(folder_id, user.id):
        raise _404("Folder")
    return {"ok": True}


@folders_router.put("/{folder_id}/notes/{meeting_id}")
async def add_to_folder(folder_id: str, meeting_id: str, user: User = Depends(get_current_user)):
    _own_folder(folder_id, user)
    _own_meeting(meeting_id, user)
    db.add_note_to_folder(folder_id, meeting_id)
    return {"ok": True}


@folders_router.delete("/{folder_id}/notes/{meeting_id}")
async def remove_from_folder(folder_id: str, meeting_id: str, user: User = Depends(get_current_user)):
    _own_folder(folder_id, user)
    _own_meeting(meeting_id, user)
    db.remove_note_from_folder(folder_id, meeting_id)
    return {"ok": True}
