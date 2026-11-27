"""Reviewable shift handoffs from short spoken updates."""
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
import json
import re
import subprocess
import sys

NUMBERS = dict(zip("one two three four five six seven eight nine ten eleven twelve".split(), range(1, 13)))
ITEM = re.compile(r"^(freezer|fridge|oven|station|register|terminal|pump|line)\s+(\d+|" + "|".join(NUMBERS) + r")\b", re.I)
TIME = re.compile(r"^(\d{1,2}(?::\d{2})?|"+ "|".join(NUMBERS) + r")(?:\s*([ap])\.?m\.?)?$", re.I)


def time_candidate(value):
    match = TIME.fullmatch(value.strip(" .").lower())
    if not match:
        return None
    raw, period = match.groups()
    parts = str(NUMBERS.get(raw, raw)).split(":")
    hour, minute = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    if not 0 <= minute < 60 or not (1 <= hour <= 12 if period else 0 <= hour <= 23):
        return None
    suffix = f" {period.upper()}M" if period else ""
    return f"{hour}:{minute:02}{suffix}"


@dataclass
class Row:
    item: str
    status: str = ""
    owner: str = ""
    follow_up: str = ""
    notes: list = field(default_factory=list)
    evidence: list = field(default_factory=list)


class Board:
    def __init__(self):
        self.rows = {}
        self.active = None
        self.last_due = None

    def ingest(self, caption):
        changed = []
        for clause in re.split(r"(?<=[.!?])\s+|\s+(?=actually\b)", caption, flags=re.I):
            clause = clause.strip(" .!?")
            item = ITEM.match(clause)
            if item:
                kind, number = item.groups()
                key = f"{kind.capitalize()} {NUMBERS.get(number.lower(), number)}"
                self.active = self.rows.setdefault(key, Row(key))
                self.last_due = None
                status = re.sub(r"^(?:is|was)\s+", "", clause[item.end():].strip(), flags=re.I)
                if status:
                    self.active.status = status
                row = self.active
            elif self.active:
                row = self.active
                fix = re.match(r"^actually[, ]+make (?:that|it) (.+)$", clause, re.I)
                follow = re.search(r"\b(?:check back|follow up) at (.+)$", clause, re.I)
                owner = re.match(r"^(.+?) (?:owns this|will (?:check|follow up))\b", clause, re.I)
                if fix:
                    value = time_candidate(fix[1])
                    if not self.last_due or not value:
                        continue
                    row = self.last_due
                    row.follow_up = value
                elif follow:
                    value = time_candidate(follow[1])
                    if not value:
                        continue
                    row.follow_up = value
                    self.last_due = row
                elif owner:
                    row.owner = owner[1]
                elif re.search(r"\bcalled (?:the )?vendor\b", clause, re.I):
                    row.notes.append(clause)
                else:
                    continue
            else:
                continue
            row.evidence.append(clause)
            changed.append(row)
        return changed

    def save(self, path):
        with Path(path).open("x", encoding="utf-8") as output:
            json.dump({"rows": [asdict(row) for row in self.rows.values()]}, output,
                      ensure_ascii=False, indent=2)


def save_reminder(jarvis, title, at):
    date = datetime.strptime(at, "%Y-%m-%d %H:%M")
    subprocess.run([sys.executable, str(jarvis), "add", title, "--at",
                    date.strftime("%Y-%m-%d %H:%M")], check=True)
