export function rootLanguage() {
  try {
    const stored = localStorage.getItem("hermes-lang") || localStorage.getItem("phileas-lang") || localStorage.getItem("tantalus-lang");
    if (stored === "en") return "en";
  } catch { /* The shell defaults to Spanish. */ }
  return "es";
}

export function node(tag, value = "", attributes = {}) {
  const element = Object.assign(document.createElement(tag), attributes);
  element.textContent = value;
  return element;
}

export async function request(path, method = "GET", data) {
  const response = await fetch(path, method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "failure");
  return result;
}
