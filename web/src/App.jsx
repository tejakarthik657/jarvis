import { useEffect, useState } from "react";
import { NATIVE } from "./api.js";
import Talk from "./pages/Talk.jsx";
import Today from "./pages/Today.jsx";
import You from "./pages/You.jsx";
import Activity from "./pages/Activity.jsx";
import Trace from "./pages/Trace.jsx";
import Evals from "./pages/Evals.jsx";
import { ProfileRow, ProfileSheet, Welcome } from "./AboutYou.jsx";

const LINKS = [["Today", "today"], ["You", "you"], ["Activity", "activity"], ["Trace", "trace"], ["Evals", "evals"]];
const DEV_ONLY = new Set(["trace", "evals"]);       // developer pages: shown on the PC, hidden in the phone app / on small screens
const isPhone = () => Boolean(NATIVE) || matchMedia("(max-width: 760px)").matches;
const PAGES = { today: Today, you: You, activity: Activity, trace: Trace, evals: Evals };

export default function App() {
  const [view, setView] = useState(() => {
    const v = location.hash.slice(1) || "talk";
    return isPhone() && DEV_ONLY.has(v) ? "talk" : v;
  });
  const [phone, setPhone] = useState(isPhone);
  const [sheet, setSheet] = useState(false);
  useEffect(() => {
    const open = () => setSheet(true);
    window.addEventListener("line:open-profile", open);
    return () => window.removeEventListener("line:open-profile", open);
  }, []);
  useEffect(() => {
    const m = matchMedia("(max-width: 760px)"), on = () => setPhone(isPhone());
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  const go = (v) => { setView(v); history.replaceState(null, "", v === "talk" ? location.pathname + location.search : `#${v}`); };
  const Page = PAGES[view];

  return (
    <div className="app">
      <nav className="side">
        <div className="brand">Jarvis</div>
        <button className={`nav ${view === "talk" ? "on" : ""}`} onClick={() => go("talk")}>Talk</button>
        {LINKS.filter(([, v]) => !(phone && DEV_ONLY.has(v))).map(([l, v]) => (
          <button key={v} className={`nav ${view === v ? "on" : ""}`} onClick={() => go(v)}>
            {l}
          </button>
        ))}
        <div className="foot">
          <ProfileRow />
        </div>
      </nav>
      <ProfileSheet open={sheet} onClose={() => setSheet(false)} />
      <Welcome />
      {Page && <main className="scroll"><Page /></main>}
      <Talk visible={view === "talk"} />
    </div>
  );
}
