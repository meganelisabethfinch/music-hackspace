import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import CompleteApp from "./CompleteApp";
import { readPageData } from "./data";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <CompleteApp data={readPageData()} />
  </StrictMode>,
);
