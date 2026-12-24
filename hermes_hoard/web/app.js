import { rootLanguage } from "./module-actions.js";
import { waiting } from "./outbox.js";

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
  allOff: "Todo desactivado · ningún motor en segundo plano", count: (active, total) => `${active} de ${total} funciones activas`,
  data: "Ubicación de los datos", load: "No se han podido cargar los módulos. Recarga la página para volver a intentarlo.",
};
const englishModules = {
  products: ["Products and offers", "Stock, prices, pre-orders, second-hand items, radar, news and offers by email."],
  shipments: ["Shipments and trips", "Tracking mail, carriers, arrivals, delivery issues and trip planning."],
};
if (english) {
  document.querySelector(".title-row h1").textContent = "Functions";
  document.querySelector(".title-row p").textContent = "Turn on the functions you want to use.";
  document.querySelector(".sidebar .current").lastChild.textContent = "Functions";
  document.querySelector(".sidebar nav").setAttribute("aria-label", "Sections");
  document.querySelector(".wordmark").setAttribute("aria-label", "Home");
  list.setAttribute("aria-label", "Independent functions");
  stopAll.textContent = "Turn all off";
  summary.textContent = "Connecting…";
  document.querySelector("footer h2").textContent = "Your data";
  const [behaviour, discovery] = document.querySelectorAll("footer p");
  behaviour.textContent = "Turning off a function stops its engine and keeps its data and settings. All functions start off on first use.";
  discovery.textContent = "Functions remember your choice. Opening the tool catalog keeps them in their current state.";
}
const icons = {screen:'M3 4h18v13H3zM8 21h8M12 17v4',clipboard:'M9 5H5v16h14V5h-4M9 3h6v4H9z',activity:'M3 12h4l3-8 4 16 3-8h4',audio:'M9 4a3 3 0 0 1 6 0v8a3 3 0 0 1-6 0zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3',services:'M3 3h18v7H3zM3 14h18v7H3zM7 7h1M7 18h1',disk:'M5 3h14l3 14v4H2v-4zM2 17h20M6 20h1M17 20h1',products:'M4 7h16l1 14H3zM8 7V5a4 4 0 0 1 8 0v2',shipments:'M3 6h12v12H3zM15 10h4l3 4v4h-7M5 20h2M17 20h2'};

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, init = {}) {
  const response = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' } });
  const body = await response.json();
  showNetwork(Number(response.headers.get('X-Hermes-Kept')) || 0);
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : body.error || 'No se pudo guardar el cambio.');
  return body;
}

const network = document.querySelector('#network');
let kept = 0, lost = [];
// Without a network: since when what is shown was kept, what waits to go out, and what was refused once it came back.
function showNetwork(since = kept) {
  kept = since;
  const count = waiting(), when = kept && new Intl.DateTimeFormat(english ? 'en-GB' : 'es-ES', { weekday: 'short', hour: '2-digit', minute: '2-digit' }).format(kept);
  network.textContent = [
    kept && (english ? `No network. As it was ${when}.` : `Sin red. Así estaba ${when}.`),
    count && (english ? (count === 1 ? '1 change waiting to be sent.' : `${count} changes waiting to be sent.`) : (count === 1 ? '1 cambio por enviar.' : `${count} cambios por enviar.`)),
    lost.length && (english ? 'Could not be saved: ' : 'No se ha podido guardar: ') + lost.map((x) => x.why.replace('module_disabled', english ? 'the function is off' : 'la función está apagada').replace(/\.$/, '')).join(', ') + '.',
  ].filter(Boolean).join(' ');
  network.hidden = !network.textContent;
}

function showError(message) { error.textContent = message; error.hidden = !message; }

function render(data) {
  document.querySelector('#brand').textContent = data.name;
  document.title = data.name;
  const active = data.modules.filter(m => m.enabled).length;
  summary.textContent = active ? labels.count(active, data.modules.length) : labels.allOff;
  summary.parentElement.classList.toggle('active', active > 0);
  stopAll.disabled = active === 0;
  list.replaceChildren();
  const nav = document.querySelector('#module-nav'); nav.replaceChildren();
  for (const module of data.modules) {
    const [name, description] = (english && englishModules[module.id]) || [module.name, module.description];
    const navLink = element('a', '', 'nav-link'); navLink.href = '#' + module.id;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path'); path.setAttribute('d', icons[module.id]); svg.append(path);
    navLink.append(svg, document.createTextNode(name)); nav.append(navLink);
    const row = element('article', '', 'module'); row.id = module.id;
    const content = element('div');
    const heading = element('h2', name); heading.append(element('span', module.origin, 'origin'));
    content.append(heading, element('p', description));
    const details = element('details'); details.append(element('summary', labels.data), element('code', module.data_dir)); content.append(details);
    if (module.error) content.append(element('p', module.error, 'module-error'));
    const controls = element('div', '', 'controls');
    const open = element('a', labels.open, 'open'); open.href = `/${module.id}/`; open.setAttribute('aria-label', `${labels.open} ${name}`);
    open.setAttribute('aria-disabled', String(!module.enabled)); if (!module.enabled) open.tabIndex = -1;
    const toggle = element('button', '', 'switch'); toggle.type = 'button'; toggle.setAttribute('role', 'switch'); toggle.setAttribute('aria-checked', String(module.enabled)); toggle.setAttribute('aria-label', name);
    const label = element('span', module.enabled ? labels.active : labels.inactive);
    const track = element('span', '', 'switch-track'); track.setAttribute('aria-hidden', 'true'); track.append(element('span', '', 'switch-thumb'));
    toggle.append(label, track);
    toggle.onclick = async () => {
      toggle.disabled = true; label.textContent = module.enabled ? labels.stopping : labels.starting; showError('');
      try { await request(`/api/modules/${module.id}`, { method: 'PUT', body: JSON.stringify({ enabled: !module.enabled }) }); }
      catch (e) { showError(e.message); }
      finally {
        await refresh();
        document.dispatchEvent(new Event('hermes-modules-changed'));
        document.querySelector(`#${module.id} button`)?.focus();
      }
    };
    controls.append(open, toggle); row.append(content, controls); list.append(row);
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

document.addEventListener('hermes-outbox', () => showNetwork());
document.addEventListener('hermes-outbox-refused', ({ detail }) => { lost = [...lost, ...detail.refused]; showNetwork(); });
for (const name of ['online', 'offline']) addEventListener(name, async () => { await refresh(); document.dispatchEvent(new Event('hermes-modules-changed')); });
if ('serviceWorker' in navigator && (location.protocol === 'https:' || ['localhost', '127.0.0.1'].includes(location.hostname))) navigator.serviceWorker.register('/sw.js').catch(() => {});
