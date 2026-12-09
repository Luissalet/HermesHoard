const bar = document.querySelector(".fusion-bar");
const text = {
  es: {
    action: "Seguir envío", title: "Seguimiento de la compra", loading: "Cargando la compra…",
    order: "Referencia del pedido (opcional)", tracking: "Número de seguimiento (opcional)",
    save: "Guardar y abrir envío", saving: "Guardando…", back: "Cerrar",
    invalid_tracking: "Revisa el número de seguimiento.", purchase_not_found: "La compra ya no está disponible.",
    shipments_disabled: "Envíos está desactivado.", activate: "Activar Envíos y guardar",
    failure: "No se ha podido completar la operación. Vuelve a intentarlo.",
    target: "Abrir producto de origen", watcher: "Abrir vigilante de origen",
  },
  en: {
    action: "Track shipment", title: "Track this purchase", loading: "Loading purchase…",
    order: "Order reference (optional)", tracking: "Tracking number (optional)",
    save: "Save and open shipment", saving: "Saving…", back: "Close",
    invalid_tracking: "Check the tracking number.", purchase_not_found: "This purchase is no longer available.",
    shipments_disabled: "Shipments is turned off.", activate: "Turn on Shipments and save",
    failure: "The operation could not be completed. Try again.",
    target: "Open original product", watcher: "Open original watcher",
  },
};
const words = () => text[document.documentElement.lang === "en" ? "en" : "es"];

function node(tag, value = "", attributes = {}) {
  const element = Object.assign(document.createElement(tag), attributes);
  element.textContent = value;
  return element;
}

async function request(path, method = "GET", data) {
  const response = await fetch(path, method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "failure");
  return result;
}

function field(name, label) {
  const input = node("input", "", { name, autocomplete: "off" });
  const wrapper = node("label", label);
  wrapper.append(input);
  return wrapper;
}

function openForm(source, action) {
  const copy = words();
  const panel = node("section", "", { className: "fusion-purchase", id: "fusion-purchase" });
  const title = node("h2", copy.title, { id: "fusion-purchase-title" });
  const summary = node("p", copy.loading);
  summary.setAttribute("role", "status");
  const form = node("form", "", { hidden: true });
  const submit = node("button", copy.save, { type: "submit" });
  const enable = node("button", copy.activate, { type: "button", hidden: true });
  const close = node("button", copy.back, { type: "button" });
  panel.setAttribute("aria-labelledby", title.id);
  panel.append(title, summary, form, close);
  form.append(field("order_ref", copy.order), field("tracking_number", copy.tracking), submit, enable);
  close.onclick = () => {
    panel.remove();
    action.setAttribute("aria-expanded", "false");
    action.focus();
  };
  action.setAttribute("aria-expanded", "true");
  bar.after(panel);
  close.focus();

  const save = async (activate) => {
    submit.disabled = true;
    enable.disabled = true;
    summary.textContent = copy.saving;
    try {
      if (activate) await request("/api/modules/shipments", "PUT", { enabled: true });
      const result = await request("/api/purchases/shipment", "POST", { source, ...Object.fromEntries(new FormData(form)) });
      location.assign(result.url);
    } catch (error) {
      summary.textContent = copy[error.message] || copy.failure;
      enable.hidden = error.message !== "shipments_disabled";
      submit.disabled = false;
      enable.disabled = false;
    }
  };
  form.onsubmit = (event) => {
    event.preventDefault();
    void save(false);
  };
  enable.onclick = () => void save(true);

  request("/api/purchases/shipment?source=" + encodeURIComponent(source)).then((record) => {
    if (!panel.isConnected) return;
    summary.textContent = [record.item, record.merchant].filter(Boolean).join(" · ");
    form.hidden = false;
    if (document.activeElement === close) form.elements.order_ref.focus();
  }).catch((error) => { summary.textContent = copy[error.message] || copy.failure; });
}

let view = 0;
async function render() {
  const current = ++view;
  bar.querySelectorAll(".fusion-purchase-link").forEach((el) => el.remove());
  document.getElementById("fusion-purchase")?.remove();
  const match = /^#\/?(target|watchers|envio)\/([^/?]+)(?:\?|$)/.exec(location.hash);
  if (!match) return;
  const [, page, id] = match;
  const copy = words();
  if (page === "envio" && location.pathname === "/shipments/") {
    try {
      const result = await request("/api/purchases/origins/" + id);
      if (current !== view) return;
      for (const source of result.sources) {
        const origin = /^hoard:\/\/hermes\/(target|watcher)\/([^/?]+)$/.exec(source);
        if (!origin) continue;
        const [, kind, originId] = origin;
        const route = kind === "watcher" ? "watchers" : "target";
        bar.append(node("a", copy[kind], {
          className: "fusion-purchase-link", href: "/products/#/" + route + "/" + originId + "?from=family",
        }));
      }
    } catch {
      // The native shipment page owns the error when its record is missing.
    }
  } else if (location.pathname === "/products/") {
    const kind = page === "watchers" ? "watcher" : "target";
    const action = node("button", copy.action, { type: "button", className: "fusion-purchase-link" });
    action.setAttribute("aria-expanded", "false");
    action.onclick = () => {
      const panel = document.getElementById("fusion-purchase");
      if (panel) {
        panel.remove();
        action.setAttribute("aria-expanded", "false");
      } else {
        openForm("hoard://hermes/" + kind + "/" + id, action);
      }
    };
    bar.append(action);
  }
}

if (bar) {
  window.addEventListener("hashchange", render);
  new MutationObserver(render).observe(document.documentElement, { attributeFilter: ["lang"] });
  void render();
}
