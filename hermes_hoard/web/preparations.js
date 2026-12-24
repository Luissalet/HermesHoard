import { node, request } from "./module-actions.js";
import { isWaiting, send } from "./outbox.js";

const bar = document.querySelector(".fusion-bar");
const copy = {
  es: { queued: "Se enviará cuando haya red.", title: "Preparativos", pending: "pendientes", loading: "Cargando preparativos…",
    empty: "Añade lo que te queda por preparar para el viaje.", failed: "No se han podido cargar o guardar los preparativos.",
    retry: "Reintentar", label: "Nuevo preparativo", due: "Fecha límite (opcional)", overdue: "fuera de plazo",
    add: "Añadir", remove: "Quitar", save: "Guardar", close: "Cerrar", reuse: "Copiar de otro viaje",
    source: "Viaje de origen", choose: "Elige un viaje", none: "No hay otros viajes con preparativos.",
    copied: (count) => count ? "Preparativos copiados: " + count : "Los preparativos de este viaje ya estaban copiados.",
    agenda: "Añadir a Agenda", agendaUpdate: "Actualizar Agenda", agendaProject: "Proyecto de Atlas",
    agendaRevision: "Revisión, si no consta en la memoria", agendaSave: "Guardar en Agenda", agendaDate: "Indica una fecha para el preparativo.",
    agendaPending: "Agenda está procesando el preparativo.", agendaError: "No se ha podido guardar en Agenda. Reinténtalo.",
    agendaReady: "Preparativo en Agenda", agendaCancelled: "Cancelado desde Agenda",
    agendaAll: "Enviar pendientes con fecha a Agenda",
    agendaCounts: ({done, pending, failed}) => done + " en Agenda · " + pending + " en curso · " + failed + " con error",
    boardBack: "Volver a preparativos", missing: "Este preparativo ya no está en la lista." },
  en: { queued: "It will be sent when there is network.", title: "Preparations", pending: "pending", loading: "Loading preparations…",
    empty: "Add what you still need to do before the trip.", failed: "Preparations could not be loaded or saved.",
    retry: "Retry", label: "New preparation", due: "Due date (optional)", overdue: "overdue",
    add: "Add", remove: "Remove", save: "Save", close: "Close", reuse: "Copy from another trip",
    source: "Source trip", choose: "Choose a trip", none: "No other trips have preparations.",
    copied: (count) => count ? "Preparations copied: " + count : "Preparations from this trip were already copied.",
    agenda: "Add to Agenda", agendaUpdate: "Update Agenda", agendaProject: "Atlas project",
    agendaRevision: "Revision, if unavailable in memory", agendaSave: "Save to Agenda", agendaDate: "Enter a date for the preparation.",
    agendaPending: "Agenda is processing the preparation.", agendaError: "Could not save to Agenda. Try again.",
    agendaReady: "Preparation in Agenda", agendaCancelled: "Cancelled from Agenda",
    agendaAll: "Send dated pending tasks to Agenda",
    agendaCounts: ({done, pending, failed}) => done + " in Agenda · " + pending + " in progress · " + failed + " failed",
    boardBack: "Back to preparations", missing: "This preparation is no longer in the list." },
};

let renderVersion = 0;
let sent = () => {};
let familyLinks;
let linkController;
async function render() {
  const version = ++renderVersion;
  sent = () => {};
  linkController?.disconnect();
  linkController = undefined;
  document.getElementById("trip-preparations")?.remove();
  document.getElementById("trip-preparations-toggle")?.remove();
  const match = /^#\/?viaje\/([^/?]+)(?:\?|$)/.exec(location.hash);
  if (!match) return;
  const trip = decodeURIComponent(match[1]);
  const lang = document.documentElement.lang === "en" ? "en" : "es";
  const words = copy[lang];
  const query = new URLSearchParams(location.hash.split("?")[1]);
  const requestedTask = query.get("preparation");
  const opened = query.get("panel") === "preparations" || !!requestedTask;
  const button = node("button", words.title, { type: "button", className: "fusion-purchase-link", id: "trip-preparations-toggle" });
  button.setAttribute("aria-expanded", String(opened));
  button.setAttribute("aria-controls", "trip-preparations");
  const section = node("section", "", { className: "fusion-purchase", id: "trip-preparations", hidden: !opened });
  const title = node("h2", words.title, { id: "trip-preparations-title", tabIndex: -1 });
  section.setAttribute("aria-labelledby", title.id);
  const status = node("p", words.loading);
  status.setAttribute("role", "status");
  const list = node("ul", "", { className: "preparations-list" });
  const form = node("form", "", { hidden: true });
  const label = node("label", words.label);
  const entry = node("input", "", { name: "title", required: true });
  const deadlineLabel = node("label", words.due);
  const deadline = node("input", "", { name: "due", type: "date" });
  label.append(entry);
  deadlineLabel.append(deadline);
  form.append(label, deadlineLabel, node("button", words.add, { type: "submit" }));
  const retry = node("button", words.retry, { type: "button", hidden: true });
  const reuse = node("details");
  const reuseStatus = node("p");
  reuseStatus.setAttribute("role", "status");
  const reuseForm = node("form", "", { hidden: true });
  const choice = node("select");
  const sourceLabel = node("label", words.source);
  sourceLabel.append(choice);
  const copyButton = node("button", words.reuse, { type: "submit", disabled: true });
  reuseForm.append(sourceLabel, copyButton);
  reuse.append(node("summary", words.reuse), reuseStatus, reuseForm);
  const agendaStatus = node("p", "", { hidden: true });
  agendaStatus.setAttribute("role", "status");
  const agendaAll = node("button", words.agendaAll, { type: "button", hidden: true });
  const agendaForm = node("form", "", { hidden: true });
  const projectLabel = node("label", words.agendaProject);
  const projectUri = node("input", "", { required: true });
  projectLabel.append(projectUri);
  const revisionLabel = node("label", words.agendaRevision);
  const revision = node("input");
  revisionLabel.append(revision);
  const agendaSave = node("button", words.agendaSave, { type: "submit" });
  agendaForm.append(projectLabel, revisionLabel, agendaSave);
  const board = query.get("board");
  if (["all", "overdue", "upcoming", "undated"].includes(board)) {
    const origin = new URLSearchParams({ view: board, page: query.get("board_page") || "1", trip, task: requestedTask || "" });
    section.append(node("a", words.boardBack, { href: "/#trip-preparations-board?" + origin }));
  }
  section.append(title, status, agendaAll, list, agendaStatus, agendaForm, form, reuse, retry);
  bar.after(section);
  bar.append(button);
  button.onclick = () => {
    section.hidden = !section.hidden;
    button.setAttribute("aria-expanded", String(!section.hidden));
    if (!section.hidden && !form.hidden) entry.focus();
  };
  choice.onchange = () => { copyButton.disabled = !choice.value; };
  reuse.ontoggle = async () => {
    if (!reuse.open) return;
    reuseStatus.textContent = words.loading;
    reuseForm.hidden = true;
    try {
      const { items } = await request("/api/trips/" + match[1] + "/preparation-sources");
      if (version !== renderVersion) return;
      choice.replaceChildren(node("option", words.choose, { value: "" }), ...items.map((item) =>
        node("option", [item.title || item.trip, item.start].filter(Boolean).join(" · ") + " (" + item.count + ")", { value: item.trip })));
      copyButton.disabled = true;
      reuseForm.hidden = !items.length;
      reuseStatus.textContent = items.length ? "" : words.none;
    } catch {
      if (version === renderVersion) reuseStatus.textContent = words.failed;
    }
  };
  reuseForm.onsubmit = (event) => {
    event.preventDefault();
    if (choice.value) void change({ source: choice.value });
  };

  let agendaTarget;
  let agendaBusy = false;
  function agendaMessage(message) {
    agendaStatus.textContent = message;
    agendaStatus.hidden = !message;
  }
  async function publish(item, project, control) {
    if (agendaBusy) return;
    agendaTarget = item;
    agendaBusy = true;
    control.disabled = true;
    agendaMessage("");
    try {
      const path = item ? "/api/trip-preparation-agenda" : "/api/trip-preparation-agenda/batch";
      const answer = await request(path, "POST", { trip, task: item?.id, project });
      if (version !== renderVersion) return;
      if (answer.code === "missing_project") {
        agendaForm.hidden = false;
        if (project) agendaMessage(words.agendaError);
        projectUri.focus();
        return;
      }
      if (answer.preparations) show(answer.preparations);
      if (answer.counts) {
        agendaForm.hidden = true;
        agendaMessage(words.agendaCounts(answer.counts));
      } else if (answer.status === "done") {
        agendaForm.hidden = true;
        agendaMessage(words.agendaReady);
      } else {
        agendaMessage(answer.status === "pending" ? words.agendaPending : answer.code === "missing_preparation_date" ? words.agendaDate : words.agendaError);
      }
    } catch {
      if (version === renderVersion) agendaMessage(words.agendaError);
    } finally {
      control.disabled = false;
      agendaBusy = false;
    }
  }
  agendaAll.onclick = () => void publish(null, undefined, agendaAll);
  agendaForm.onsubmit = (event) => {
    event.preventDefault();
    if (agendaTarget !== undefined && projectUri.value.trim()) {
      void publish(agendaTarget, { uri: projectUri.value.trim(), revision: revision.value.trim() }, agendaSave);
    }
  };

  let arrived = false;
  function show(data) {
    button.textContent = words.title + " (" + data.pending + ")";
    status.textContent = data.items.length
      ? data.pending + " " + words.pending + (data.overdue ? " · " + data.overdue + " " + words.overdue : "")
      : words.empty;
    form.hidden = false;
    agendaAll.hidden = data.items.filter((item) => item.due && !item.done).length < 2;
    let activeRow;
    list.replaceChildren(...data.items.map((item) => {
      const row = node("li");
      if (item.id === requestedTask) {
        row.tabIndex = -1;
        row.setAttribute("data-hoard-arrived", "");
        activeRow = row;
      }
      const kept = (done) => isWaiting((name, args) => name === "trip_preparation_set" && args.task === item.id && args.done === done);
      const check = node("input", "", { type: "checkbox", checked: kept(true) || (item.done && !kept(false)) });
      check.setAttribute("aria-label", item.title);
      const edit = node("form");
      const name = node("input", "", { value: item.title, required: true });
      name.setAttribute("aria-label", item.title);
      const due = node("input", "", { type: "date", value: item.due || "" });
      due.setAttribute("aria-label", words.due + " · " + item.title);
      const save = node("button", words.save, { type: "submit" });
      const remove = node("button", words.remove, { type: "button" });
      edit.append(name, due, save);
      row.append(check, edit, remove);
      check.onchange = () => void change({ task: item.id, done: check.checked });
      edit.onsubmit = (event) => {
        event.preventDefault();
        void change({ task: item.id, title: name.value, due: due.value });
      };
      remove.onclick = () => void change({ task: item.id, remove: true });
      const linked = item.agenda?.receipt?.result?.uri;
      if (item.due) {
        const agenda = node("button", linked ? words.agendaUpdate : words.agenda, { type: "button" });
        agenda.setAttribute("aria-label", agenda.textContent + " · " + item.title);
        agenda.onclick = () => void publish(item, undefined, agenda);
        row.append(agenda);
      }
      if (item.cancelled) row.append(node("span", words.agendaCancelled));
      if (linked) row.append(node("span", linked, { className: "preparation-agenda-link" }));
      return row;
    }));
    if (opened && !arrived) {
      arrived = true;
      if (requestedTask && !activeRow) status.textContent += " · " + words.missing;
      const target = activeRow || title;
      requestAnimationFrame(() => {
        if (version !== renderVersion || !target.isConnected) return;
        target.focus({ preventScroll: true });
        target.scrollIntoView({ block: "nearest" });
      });
    }
    if (data.items.some((item) => item.agenda?.receipt?.result?.uri)) {
      if (linkController) {
        linkController.refresh();
      } else {
        familyLinks ??= import("/shipments/api/family/uri-links.js").catch(() => {
          familyLinks = undefined;
          return null;
        });
        void familyLinks.then((module) => {
          if (module && version === renderVersion && !linkController) {
            linkController = module.enhance(section, { lang, endpoint: "/shipments/api/family/open", describe: false });
          }
        });
      }
    }
  }

  let pending = false;
  async function change(values) {
    if (pending) return;
    pending = true;
    const controls = [...section.querySelectorAll("input, button, select")].filter((element) => !element.disabled);
    controls.forEach((element) => { element.disabled = true; });
    try {
      const path = values.source ? "/api/trip-preparations/copy" : "/api/trip-preparations";
      const body = { trip, ...values };
      const data = values.task && "done" in values ? await send("trip_preparation_set", path, body) : await request(path, "POST", body);
      if (data.queued) {
        status.textContent = words.queued;
        return;
      }
      if (version === renderVersion) {
        if (values.source) reuseStatus.textContent = words.copied(data.copied);
        else if (!values.task) form.reset();
        show(data);
      }
    } catch {
      status.textContent = words.failed;
      retry.hidden = false;
    } finally {
      controls.forEach((element) => { element.disabled = false; });
      pending = false;
    }
  }

  async function load() {
    retry.hidden = true;
    try {
      const data = await request("/api/trips/" + match[1] + "/preparations");
      if (version === renderVersion) show(data);
    } catch {
      status.textContent = words.failed;
      retry.hidden = false;
    }
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    void change({ title: entry.value, due: deadline.value });
  };
  retry.onclick = () => void load();
  sent = () => void load();
  await load();
}

if (bar && location.pathname === "/shipments/") {
  window.addEventListener("hashchange", render);
  document.addEventListener("hermes-outbox-sent", () => sent());
  new MutationObserver(render).observe(document.documentElement, { attributeFilter: ["lang"] });
  void render();
}
