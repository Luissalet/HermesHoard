import { rootLanguage } from "./module-actions.js";

const list = document.querySelector('#modules');
const error = document.querySelector('#error');
const summary = document.querySelector('#summary');
const stopAll = document.querySelector('#stop-all');
const lang = rootLanguage();
const english = lang === "en";
document.documentElement.lang = lang;
const labels = english ? {
  open: "Open", active: "On", inactive: "Off", stopping: "Stopping…", starting: "Starting…",
  allOff: "All modules are off", count: (active, total) => `${active} of ${total} modules on`,
  data: "Data location", load: "Could not load the modules. Reload the page to try again.",
} : {
  open: "Abrir", active: "Activada", inactive: "Desactivada", stopping: "Deteniendo…", starting: "Activando…",
  allOff: "Todo desactivado", count: (active, total) => `${active} de ${total} funciones activas`,
  data: "Ubicación de los datos", load: "No se han podido cargar los módulos. Recarga la página para volver a intentarlo.",
};
const englishModules = {
  products: ["Products and offers", "Stock, prices, pre-orders, second-hand items, radar, news and offers by email."],
  shipments: ["Shipments and trips", "Tracking mail, carriers, arrivals, delivery issues and trip planning."],
};
if (english) {
  document.querySelector("#functions-title").textContent = "Functions";
  list.setAttribute("aria-label", "Independent functions");
  stopAll.textContent = "Turn all off";
  summary.textContent = "Connecting…";
  document.querySelector("#functions-note").textContent = "Turning a function off stops its engine. Its data and settings are kept.";
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, init = {}) {
  const response = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' } });
  const body = await response.json();
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : body.error || 'No se pudo guardar el cambio.');
  return body;
}

function showError(message) { error.textContent = message; error.hidden = !message; }

function render(data) {
  const active = data.modules.filter(m => m.enabled).length;
  summary.textContent = active ? labels.count(active, data.modules.length) : labels.allOff;
  stopAll.disabled = active === 0;
  list.replaceChildren();
  for (const module of data.modules) {
    const [name, description] = (english && englishModules[module.id]) || [module.name, module.description];
    const row = element('article', '', 'module'); row.id = module.id;
    const content = element('div');
    const heading = element('h2', name); heading.append(element('span', module.origin, 'origin'));
    content.append(heading, element('p', description));
    const details = element('details'); details.append(element('summary', labels.data), element('code', module.data_dir)); content.append(details);
    if (module.error) content.append(element('p', module.error, 'module-error'));
    const controls = element('div', '', 'controls');
    const open = element('a', labels.open, 'h-btn'); open.href = `/${module.id}/`; open.setAttribute('aria-label', `${labels.open} ${name}`);
    open.setAttribute('aria-disabled', String(!module.enabled)); if (!module.enabled) open.tabIndex = -1;
    const toggle = element('input', '', 'h-int'); toggle.type = 'checkbox'; toggle.setAttribute('role', 'switch'); toggle.checked = module.enabled; toggle.setAttribute('aria-label', name);
    const label = element('span', module.enabled ? labels.active : labels.inactive);
    toggle.onclick = async () => {
      toggle.disabled = true; label.textContent = module.enabled ? labels.stopping : labels.starting; showError('');
      try { await request(`/api/modules/${module.id}`, { method: 'PUT', body: JSON.stringify({ enabled: !module.enabled }) }); }
      catch (e) { showError(e.message); }
      finally {
        await refresh();
        document.dispatchEvent(new Event('hermes-modules-changed'));
        document.querySelector(`#${module.id} .h-int`)?.focus();
      }
    };
    controls.append(label, toggle, open); row.append(content, controls); list.append(row);
  }
  list.setAttribute('aria-busy', 'false');
}

async function refresh() {
  try { render(await request('/api/modules')); }
  catch { showError(labels.load); }
}
stopAll.onclick = async () => {
  stopAll.disabled = true; showError('');
  try {
    render(await request('/api/modules/stop-all', { method: 'POST', body: '{}' }));
    document.dispatchEvent(new Event('hermes-modules-changed'));
  }
  catch (e) { showError(e.message); await refresh(); }
};
await refresh();
