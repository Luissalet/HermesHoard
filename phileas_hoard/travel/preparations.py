"""Dates and counts for preparation tasks stored on a trip."""


def items_for(trip):
    return (trip.get("extra") or {}).get("preparations") or []


def summary(tasks, today):
    pending = [task for task in tasks if not task["done"]]
    due = sorted(task["due"] for task in pending if task.get("due"))
    return {"pending": len(pending), "next_due": due[0] if due else "",
            "overdue": sum(day < today for day in due)}
