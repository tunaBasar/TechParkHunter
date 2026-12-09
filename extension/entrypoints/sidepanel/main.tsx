import { createRoot } from "react-dom/client";
import { applyTheme } from "../../src/ui/theme";
import "../../src/ui/panel.css";
import App from "../../src/ui/App";

applyTheme();
createRoot(document.getElementById("root")!).render(<App />);
