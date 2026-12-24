import { canWait, send } from "../../hermes_hoard/web/outbox.js";

/** Sends one action, or keeps it for later when it can be repeated safely and there is no network. */
export const act = (module, request) => (name, args) => canWait(name)
  ? send(name, `/${module}/api/ui/call`, { name, arguments: args || {} })
  : request("POST", `/${module}/api/ui/call`, { body: { name, arguments: args || {} } });
