import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./index.css";
import { VOID_COLOR } from "./lib/constants";

// Set shared document variable dynamically to prevent drift
document.documentElement.style.setProperty("--bg-void", VOID_COLOR);

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);

