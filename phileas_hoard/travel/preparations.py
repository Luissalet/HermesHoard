"""Dates and counts for preparation tasks stored on a trip."""


def items_for(trip):
    return (trip.get("extra") or {}).get("preparations") or []


def summary(tasks, today):
    pending = [task for task in tasks if not task["done"]]
    dated = [task for task in pending if task.get("due")]
    earliest = min(dated, key=lambda task: task["due"], default={})
    return {"pending": len(pending), "next_due": earliest.get("due", ""),
            "next_task": earliest.get("id", ""), "next_title": earliest.get("title", ""),
            "overdue": sum(task["due"] < today for task in dated)}
