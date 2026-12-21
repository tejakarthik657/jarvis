# Remote HTTPS Access (Phone ↔ Laptop Anywhere, Free)

By default, Jarvis connects over your local Wi-Fi (`http://<laptop-ip>:8080`). That works great on the same network, **except**:
1. Mobile **browsers** block microphone access over plain `http://` IP addresses.
2. Outside your home Wi-Fi (4G/5G), your phone can't reach your laptop.

Both options below are **$0/month** and fix both issues.

## Option A — Tailscale *(Recommended, private)*
Your phone and laptop join a private encrypted mesh — **no open router ports, not exposed to the public internet.**

1. Run in PowerShell:
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\setup_remote.ps1 -Mode tailscale
   ```
   This installs Tailscale (via `winget`), signs in, turns on private HTTPS (`tailscale serve --bg 8080`), and writes your `PUBLIC_BASE_URL=https://<laptop>.<tailnet>.ts.net` into `.env`.
2. Install **Tailscale** from the Google Play Store on your Android phone and sign in with the **same** account.
3. Restart Jarvis backend — the pairing QR at `http://localhost:8080/` now automatically uses your private HTTPS URL (`jarvis://pair?server=https://...`).

## Option B — Cloudflare Tunnel *(Temporary public HTTPS link)*
1. First set a strong random `APP_TOKEN=<secret>` in `.env` so nobody else can control your PC.
2. Run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\setup_remote.ps1 -Mode cloudflare
   ```
3. Copy the printed `https://*.trycloudflare.com` URL into `PUBLIC_BASE_URL` in `.env` (or open `https://<tunnel>/app2/?token=<APP_TOKEN>` directly).
