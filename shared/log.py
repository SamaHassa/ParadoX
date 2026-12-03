"""b10: the meeting log. Every step of the negotiation becomes one LogEntry.

The dashboard shows it like a chat (who said what, in order).
It is saved in two places:
  1. inside the DecisionPackage as `conversation` (Member C gets it with the decision)
  2. appended to data/negotiation_log.jsonl (full history of every run, one JSON per line)
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

LOG_FILE = Path(__file__).resolve().parent.parent / "data" / "negotiation_log.jsonl"

Round = Literal["detect", "round1", "scoring", "round2", "decision", "replan"]
EntryType = Literal["event", "proposal", "score", "vote", "objection", "decision", "warning", "error"]


class LogEntry(BaseModel):
    time: str
    run_id: str
    round: Round
    speaker: str = Field(description="inventory / supplier / production / finance / optimizer / orchestrator / system")
    type: EntryType
    message: str = Field(description="What a human reads on the dashboard. Full text, never cut.")
    data: dict = Field(default_factory=dict, description="The exact numbers behind the message")


class ConversationLog:
    def __init__(self, run_id: str | None = None):
        self.run_id = run_id or uuid4().hex[:8]
        self.entries: list[LogEntry] = []

    def add(self, round: Round, speaker: str, type: EntryType, message: str, **data) -> LogEntry:
        entry = LogEntry(
            time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            run_id=self.run_id, round=round, speaker=speaker, type=type,
            message=message, data=data,
        )
        self.entries.append(entry)
        print(f"  [{entry.round:<8}] {entry.speaker:<12} {entry.type:<9} {entry.message[:110]}")
        return entry

    def save(self, path: Path = LOG_FILE) -> None:
        with open(path, "a", encoding="utf-8") as f:
            for entry in self.entries:
                f.write(entry.model_dump_json() + "\n")