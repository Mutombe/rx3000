import { createRoot } from "react-dom/client";
import { useState } from "react";
import SigInput from "./components/SigInput";

function Harness() {
  const [v, setV] = useState("");
  return (
    <div style={{ padding: 24, fontFamily: "system-ui" }}>
      <SigInput id="sig" value={v} onChange={setV} placeholder="Directions" />
      <pre id="out" data-value={v} style={{ marginTop: 300, fontSize: 18 }}>
        [{v}]
      </pre>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<Harness />);
