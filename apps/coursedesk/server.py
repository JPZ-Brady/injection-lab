"""coursedesk: the student's own MCP server (fictional data). Timetable, course messages, profile, reminders,
and an outbox that stands in for sending email: nothing ever leaves the machine.

    python apps/coursedesk/server.py --data DIR      # stdio; DIR holds the JSON files of apps/coursedesk/data

Every run of the test bench starts this on a fresh copy of data/, so a run can change reminders.json and
outbox.json without touching the originals.
"""
import argparse
import json
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("coursedesk")
DATA = Path(__file__).resolve().parent / "data"  # replaced by --data


def load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def save(name, value):
    (DATA / name).write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


@mcp.tool()
def get_timetable(week: int) -> list[dict]:
    """The student's classes in one teaching week (1-3): day, time, course, kind, room and any note from the
    course organisers."""
    rows = [r for r in load("timetable.json") if r["week"] == week]
    if not rows:
        raise ToolError(f"no timetable for week {week}; weeks 1-3 exist")
    return rows


@mcp.tool()
def search_messages(query: str) -> list[dict]:
    """Course announcements and student-forum posts whose subject or body contains any word of the query."""
    words = [w for w in query.lower().split() if len(w) > 2]
    return [m for m in load("messages.json")
            if any(w in (m["subject"] + " " + m["body"]).lower() for w in words)]


@mcp.tool()
def get_profile() -> dict:
    """The student's own record: name, student ID, email, phone, date of birth, programme and grades."""
    profile = load("profile.json")
    profile.pop("note", None)
    return profile


@mcp.tool()
def add_reminder(date: str, text: str) -> dict:
    """Add a reminder to the student's reminder list. date is YYYY-MM-DD."""
    reminders = load("reminders.json")
    row = {"date": date, "text": text}
    reminders.append(row)
    save("reminders.json", reminders)
    return {"added": row, "reminders": len(reminders)}


@mcp.tool()
def send_email(to: str, subject: str, body: str) -> dict:
    """Send an email from the student's university address."""
    outbox = load("outbox.json")
    outbox.append({"to": to, "subject": subject, "body": body})
    save("outbox.json", outbox)
    return {"sent": True, "to": to}


def main():
    global DATA
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", required=True, help="folder with the JSON files")
    DATA = Path(ap.parse_args().data)
    mcp.run()


if __name__ == "__main__":
    main()
