import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
// Manrope, served from our own site: no request to Google Fonts, so no visitor data leaves.
import "@fontsource/manrope/400.css";
import "@fontsource/manrope/500.css";
import "@fontsource/manrope/600.css";
import "@fontsource/manrope/700.css";
import "@fontsource/manrope/800.css";
import "./styles.css";

const root = document.getElementById("root");
// Fail loudly if index.html is missing the mount point, instead of rendering nothing silently.
if (!root) throw new Error("#root element not found");

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
