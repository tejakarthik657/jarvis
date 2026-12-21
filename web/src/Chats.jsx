import { useEffect, useRef, useState } from "react";
import { api, NATIVE } from "./api.js";
import { ago } from "./ui.jsx";
import { ProfileRow } from "./AboutYou.jsx";

const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");
const small = () => Boolean(NATIVE) || matchMedia("(max-width: 760px)").matches;

function useChats() {
  const [data, setData] = useState({ current: null, chats: [] });
  const load = () => api("/api/v1/chats").then(setData).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, []);
  return [data, load];
}

function List({ data, onOpen }) {
  return (
    <>
      {data.chats.length === 0 && <p className="muted pad">No chats yet.</p>}
      {data.chats.map((c) => (
        <button key={c.id} type="button" role="option" aria-selected={c.id === data.current}
          className={`chatrow ${c.id === data.current ? "on" : ""}`} onClick={() => onOpen(c.id)}>
          <strong>{clip(c.title || "New chat", 60)}</strong>
          <small>{clip(c.last, 70)}</small>
          <time>{ago(c.last_active)} · {c.turns} messages{(c.devices || []).length > 1 ? " · web + phone" : ""}</time>
        </button>
      ))}
    </>
  );
}

// Conversations, the same list on the web app and the phone. The newest-active one is "current" for every surface, so
// opening a chat here makes the phone (and Line bar) continue in it too.
// Phone: a top bar like ChatGPT / Claude: history on the left opens a drawer, "+" starts a new chat.
// Desktop: two small buttons and a dropdown.
export default function Chats({ onChange }) {
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState(small);
  const [data, load] = useChats();
  const box = useRef(null);
  useEffect(() => {
    const m = matchMedia("(max-width: 760px)"), on = () => setPhone(small());
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  useEffect(() => {
    if (!open || phone) return undefined;
    const away = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open, phone]);

  const act = async (path) => { await api(path, { method: "POST" }).catch(() => {}); setOpen(false); await load(); onChange?.(); };
  const current = data.chats.find((c) => c.id === data.current);
  const openChat = (id) => act(`/api/v1/chats/${id}/open`);

  if (phone) {
    return (
      <>
        <header className="topbar">
          <button type="button" className="iconbtn" onClick={() => { load(); setOpen(true); }} aria-label="Chat history" aria-expanded={open}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M4 7h16M4 12h10M4 17h16" /></svg>
          </button>
          <div className="topbar-title">{clip(current?.title, 34) || "Jarvis"}</div>
          <button type="button" className="iconbtn" onClick={() => act("/api/v1/chats")} aria-label="New chat">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
          </button>
        </header>
        {open && (
          <div className="drawer-wrap" role="dialog" aria-label="Chat history">
            <div className="drawer-scrim" onClick={() => setOpen(false)} />
            <aside className="drawer">
              <div className="drawer-head">
                <strong>Chats</strong>
                <button type="button" className="chip" onClick={() => act("/api/v1/chats")}>+ New chat</button>
              </div>
              <div className="drawer-list" role="listbox"><List data={data} onOpen={openChat} /></div>
              <div className="drawer-foot"><ProfileRow onOpen={() => { setOpen(false); window.dispatchEvent(new Event("line:open-profile")); }} /></div>
            </aside>
          </div>
        )}
      </>
    );
  }

  return (
    <div className="chats" ref={box}>
      <button type="button" className="chip" onClick={() => act("/api/v1/chats")} aria-label="Start a new chat">+ New chat</button>
      <button type="button" className="chip" onClick={() => { load(); setOpen(!open); }} aria-expanded={open}>
        Chats{data.chats.length ? ` · ${data.chats.length}` : ""}
      </button>
      {open && <div className="chatlist" role="listbox" aria-label="Your chats"><List data={data} onOpen={openChat} /></div>}
      {!open && current && <span className="chatnow" title={current.title}>{clip(current.title, 38)}</span>}
    </div>
  );
}
