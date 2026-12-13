import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import "./rep.css";
import Rep from "./Rep";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Rep />
  </StrictMode>,
);
