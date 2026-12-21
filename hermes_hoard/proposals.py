"""Hermes's proposals: one store for the whole app, over the trips and shipments of its module."""
from phileas_hoard.agent_tools import TOOLS, call_tool, uncapped
from phileas_hoard.errors import PhileasError
from phileas_hoard.family_proposals import build
from phileas_hoard.hoard_link import fam_proposals
from phileas_hoard.hoard_link.agentkit import AppError

HOST_TOOLS = ("trip_preparation_set",)          # tools of the host whose changes are proposed place by place


def _uncapped(svc, name, arguments):
    with uncapped():
        return call_tool(svc, name, arguments)


def create(data_dir):
    """The store. The runtime hangs its ``modules`` on it once they exist."""
    def services():
        app = proposals.modules["shipments"].app
        if app is None:
            raise AppError("module_disabled", "Shipments and trips are off.", hint="Turn them on in Hermes.", status=409)
        return app.state.services
    proposals = build(data_dir, services, call=_uncapped, tools=TOOLS)
    proposals.modules = {}
    return proposals


def install(app, proposals):
    fam_proposals.install_fastapi(app, proposals)


def catalog():
    """The common tools without opening any store: for the bridge, which lists them with the app stopped."""
    return build(".", lambda: None, call=_uncapped, tools=()).catalog()
