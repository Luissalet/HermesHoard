import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { installCopilot } from "./copilot-context.js";
import "./index.css";

// The assistant panel (added by the family launcher) asks for the open object and the unsaved fields.
installCopilot(window);

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
