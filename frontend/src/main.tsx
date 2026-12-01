import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import { installChunkRecovery } from "./lib/chunkRecovery";
import { installTabShapes } from "./lib/tabShapes";

// If a deploy rotated the hashed chunk files while this tab was
// open, Vite's failed-preload event reloads us once into the fresh
// build instead of leaving a blank page (see lib/chunkRecovery).
installChunkRecovery();

// One-piece folder tabs: sizes each tabbed box's tab to its title
// (theme/themes/railsteel-tabs.css).
installTabShapes();

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
