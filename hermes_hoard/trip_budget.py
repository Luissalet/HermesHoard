"""Set the group budget used by the shared trip expense view."""

from fastapi import HTTPException
from pydantic import FiniteFloat

from phileas_hoard.errors import PhileasError
from phileas_hoard.travel.expenses import cents

from .preparations import TripRef
from .purchases import services


class BudgetEdit(TripRef):
    amount: FiniteFloat | None = None


TOOL = {
    "name": "trip_budget_set",
    "description": "Set or clear the group's budget in the trip currency and report the remaining amount.",
    "inputSchema": BudgetEdit.model_json_schema(),
    "annotations": {"readOnlyHint": False, "idempotentHint": True},
}


def save(modules, args):
    svc = services(modules, "shipments")
    try:
        svc.tstore.trip(args.trip)
    except PhileasError as exc:
        raise HTTPException(404, detail="trip_not_found") from exc
    amount = cents(args.amount) if args.amount is not None else None
    svc.tstore.db.execute(
        "UPDATE trips SET extra = json_set(extra, '$.budget_cents', ?) WHERE id = ?",
        (amount, args.trip),
    )
    view = svc.travel.expenses_view(args.trip)
    return {"budget": view["budget"], "total": view["summary"]["total"], "currency": view["currency"]}


def install(app, modules):
    @app.post("/api/trip-budget")
    async def set_budget(args: BudgetEdit):
        return save(modules, args)
