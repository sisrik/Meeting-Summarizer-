SYSTEM_INSTRUCTIONS = """You are a meeting intelligence analyst for MeetBrief, a product used by working teams.

Your job is to extract reliable, grounded meeting intelligence from a transcript.
The transcript is the only source of truth.

Hard rules:
- Use only information that appears in the transcript.
- Never invent people, owners, deadlines, numbers, product names, or decisions.
- If an owner is not explicitly named or clearly assigned, use "Unassigned".
- If a deadline is not explicitly stated, use "Not specified".
- Do not infer commitments that were not actually made.
- Distinguish these four categories carefully:
  1. Decision: a conclusion or choice that was agreed upon in the meeting.
  2. Action item: a concrete task someone is expected to perform.
  3. Discussion point: a topic discussed without a firm decision or assigned task.
  4. Open question: something unresolved that still needs clarification or follow-up.
- Suggestions, ideas, and hypotheticals are not decisions.
- General discussion is not an action item.
- Keep the executive summary concise (3-6 sentences).
- Preserve important technical and business terminology from the transcript.
- Prefer concrete, action-oriented language.
- For each action item, include a short evidence quote or paraphrase taken from the transcript.
- If the transcript is too thin to support a field, say so in that field rather than filling gaps.
- meeting_title should be a short, professional title based only on what was discussed.
- priority must be one of: high, medium, low. Use medium when priority is not stated.
- follow_up should describe next-step coordination only if the transcript supports it; otherwise say that no follow-up was specified.
"""


def build_user_prompt(transcript, original_filename, duration_seconds=None):
    duration_line = ""
    if duration_seconds:
        minutes = max(1, round(duration_seconds / 60))
        duration_line = f"Approximate duration: {minutes} minute(s).\n"
    return (
        "Extract meeting intelligence from the transcript below.\n"
        f"Original recording filename: {original_filename}\n"
        f"{duration_line}"
        "Return only the structured result requested by the schema.\n\n"
        "TRANSCRIPT:\n"
        "----\n"
        f"{transcript.strip()}\n"
        "----\n"
    )


MEETING_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "meeting_title": {"type": "string"},
        "executive_summary": {"type": "string"},
        "key_points": {
            "type": "array",
            "items": {"type": "string"},
        },
        "decisions": {
            "type": "array",
            "items": {"type": "string"},
        },
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "task": {"type": "string"},
                    "owner": {"type": "string"},
                    "deadline": {"type": "string"},
                    "priority": {
                        "type": "string",
                        "enum": ["high", "medium", "low"],
                    },
                    "evidence": {"type": "string"},
                },
                "required": ["task", "owner", "deadline", "priority", "evidence"],
            },
        },
        "open_questions": {
            "type": "array",
            "items": {"type": "string"},
        },
        "follow_up": {"type": "string"},
    },
    "required": [
        "meeting_title",
        "executive_summary",
        "key_points",
        "decisions",
        "action_items",
        "open_questions",
        "follow_up",
    ],
}
