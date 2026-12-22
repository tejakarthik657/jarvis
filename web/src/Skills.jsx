import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import { Card, Empty } from "./ui.jsx";

// You > Learned skills: hot-loaded custom Python skills built & approved in isolated skills_venv.
export default function Skills() {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    try { setData(await api("/api/v1/skills")); } catch { /* ignore */ }
  }, []);
  useEffect(() => { load(); }, [load]);

  const act = async (name, path, method = "POST", body = null) => {
    setBusy(name); setNote("");
    try {
      const r = await api(path, { method, body: body ? JSON.stringify(body) : undefined });
      if (r.ok === false) setNote(r.error || "Action failed.");
      else if (path.endsWith("/test")) setNote(r.ok ? `✓ ${name} smoke test passed.` : `✗ ${r.error}`);
      await load();
    } catch (e) { setNote(String(e.message || e)); }
    setBusy("");
  };

  if (!data) return null;
  const skills = data.skills || [];

  return (
    <Card title="Learned skills" aside={<small className="muted">{data.ollama_coder ? "Ollama coder backup: ready" : "Isolated skills_venv"}</small>}>
      <p className="muted provnote">Custom Python abilities Jarvis builds when approved. Packages install in an isolated folder and never touch Jarvis&apos;s core environment.</p>
      {note && <p className="muted" role="status">{note}</p>}
      {skills.length === 0 ? (
        <Empty hint="Ask Jarvis to build a new helper skill (e.g., PDF converter, QR generator) — it will ask your Yes first.">No custom skills learned yet.</Empty>
      ) : (
        skills.map((s) => (
          <div className="row" key={s.name}>
            <div>
              <strong>{s.name}</strong>{" "}
              <span className={"keypill" + (s.last_test_ok ? " on" : " bad")}>{s.last_test_ok ? "✓ tested" : "✗ check"}</span>
              <small>{s.description}{s.packages?.length ? ` · pkgs: ${s.packages.join(", ")}` : ""}</small>
            </div>
            <div className="actions">
              <button className="chip" disabled={busy === s.name} onClick={() => act(s.name, `/api/v1/skills/${s.name}/test`)}>Test</button>
              <button className="chip" disabled={busy === s.name} onClick={() => act(s.name, `/api/v1/skills/${s.name}/toggle`, "POST", { enabled: !s.enabled })}>{s.enabled ? "Disable" : "Enable"}</button>
              <button className="link" disabled={busy === s.name} onClick={() => act(s.name, `/api/v1/skills/${s.name}`, "DELETE")}>Delete</button>
            </div>
          </div>
        ))
      )}
    </Card>
  );
}
