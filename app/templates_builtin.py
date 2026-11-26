"""Built-in note templates. Each section has a title and a prompt guiding the enhancer."""
from typing import Dict, List, Optional


def _t(id_: str, name: str, description: str, sections: List[tuple]) -> Dict:
    return {
        "id": id_,
        "name": name,
        "description": description,
        "builtin": True,
        "sections": [{"title": a, "prompt": b} for a, b in sections],
    }


BUILTIN_TEMPLATES: List[Dict] = [
    _t("general", "General meeting", "A flexible layout for any conversation.", [
        ("Overview", "Two or three sentences on what the meeting was about and who took part."),
        ("Key points", "The main ideas and information that came up, grouped by topic."),
        ("Decisions", "Anything the group agreed on, with the reasoning if it was stated."),
        ("Action items", "Concrete follow-ups with an owner and a due date when mentioned."),
    ]),
    _t("one-on-one", "One-on-one", "Check-ins between a manager and a report.", [
        ("How things are going", "Mood, energy and anything personal or professional the person raised."),
        ("Progress and blockers", "What moved forward, what is stuck and why."),
        ("Feedback", "Feedback given in either direction, kept specific."),
        ("Growth and goals", "Career, learning and goal discussions."),
        ("Next steps", "Commitments made by each side before the next check-in."),
    ]),
    _t("standup", "Daily standup", "Quick team sync, one block per person.", [
        ("Done since last time", "Work completed, listed per person."),
        ("Planned next", "What each person intends to do before the next sync."),
        ("Blockers", "Anything slowing someone down and who can help."),
    ]),
    _t("interview", "Interview", "Candidate conversations and hiring signals.", [
        ("Candidate background", "Role history and experience as described by the candidate."),
        ("Strengths observed", "Evidence of skills, with short examples from the answers."),
        ("Concerns", "Gaps, red flags or unanswered questions."),
        ("Candidate questions", "What the candidate asked and how it was answered."),
        ("Recommendation", "Stated leaning or next stage, only if it was said aloud."),
    ]),
    _t("sales-call", "Sales call", "Qualify an opportunity and capture next moves.", [
        ("Prospect and context", "Who they are, their team, and why they took the call."),
        ("Pain and goals", "Problems they described and what success means to them."),
        ("Budget, authority, timeline", "Anything said about spend, decision makers and deadlines."),
        ("Objections", "Concerns raised and how they were answered."),
        ("Next steps", "Agreed follow-ups with dates and owners."),
    ]),
    _t("customer-discovery", "Customer discovery", "Learn how someone works today and what hurts.", [
        ("Who they are", "Role, company type and responsibilities."),
        ("Current workflow", "How they handle the problem now, including tools used."),
        ("Pain points", "Frustrations in their own words, ranked by intensity if possible."),
        ("Workarounds", "Hacks and manual steps they rely on."),
        ("Memorable quotes", "Short verbatim lines worth keeping."),
        ("Follow-up", "Introductions, trials or further conversations offered."),
    ]),
]


def get_builtin_template(template_id: str) -> Optional[Dict]:
    for t in BUILTIN_TEMPLATES:
        if t["id"] == template_id:
            return t
    return None
