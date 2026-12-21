import { useEffect, useState } from "react";
import { api, DEVICE } from "./api.js";

// Where actions happen, for every surface: "Act on PC | Phone". Ask from the phone with PC chosen and it opens on the PC,
// and the other way round. "Both" is hybrid: each part of a request goes to the device the user names ("PC lo ..., phone lo ...").
// Until the user picks, requests follow the device they ask from.
export default function Target() {
  const [state, setState] = useState({ target: "", online: {} });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const load = () => api("/api/v1/target").then(setState).catch(() => {});
    load();
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, []);
  const effective = state.target || DEVICE;
  const pick = async (target) => {
    if (busy || target === effective) return;
    setBusy(true);
    try { setState(await api("/api/v1/target", { method: "PUT", body: JSON.stringify({ target }) })); } catch { /* keep the old choice */ }
    setBusy(false);
  };
  const Option = ({ id, label }) => (
    <button type="button" role="radio" aria-checked={effective === id} className={effective === id ? "on" : ""} onClick={() => pick(id)} disabled={busy}>
      <i className={`dot ${(id === "hybrid" ? state.online?.desktop && state.online?.phone : state.online?.[id]) ? "up" : ""}`} aria-hidden /> {label}
    </button>
  );
  return (
    <div className="target" role="radiogroup" aria-label="Where should Jarvis act">
      <span className="target-label">Act on</span>
      <Option id="desktop" label="PC" />
      <Option id="phone" label="Phone" />
      <Option id="hybrid" label="Both" />
    </div>
  );
}
