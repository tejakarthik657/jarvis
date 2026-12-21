# Jarvis: say it, your PC does it

<p align="center"><a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="MIT License"></a> <img src="https://img.shields.io/badge/platform-Windows%2010%2F11%20%2B%20Android-blue.svg" alt="Windows and Android"> <img src="https://img.shields.io/badge/LLM-Groq%20%7C%20OpenAI--compatible-orange.svg" alt="Groq and OpenAI-compatible"></p>

**Jarvis is a voice-first, Skydive-style personal agent for your Windows PC and Android phone.** Say *"Hey Jarvis, open YouTube, GitHub and Maps, and open the calculator"* and the windows open and arrange themselves in quarters in about two seconds. It runs on your own machine, works with the apps you are already signed in to, and asks before it sends or pays for anything.

> **Attribution:** Jarvis is built on top of the open-source [Line](https://github.com/PHANTOMTONYT/line) project (MIT License, Copyright © 2026 Suggala Sai Preetham) and customized/extended here with Jarvis branding, `"Hey Jarvis"` wake word, and **Groq** as the default LLM provider. The original MIT license is preserved in [LICENSE](LICENSE).

## Quick Start (Windows 10/11, Python 3.11+)

```bat
git clone https://github.com/tejakarthik657/jarvis.git
cd jarvis
install.bat
```

It creates the Python environments, copies `.env.example` to `.env`, builds the web app (if Node.js is installed), adds a **Jarvis** shortcut on your Desktop, and starts Jarvis.

You can also run the backend and web app manually:

```bat
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy ..\.env.example ..\.env
.venv\Scripts\python -m app.main
```

In a second terminal (optional, for the full web UI at `http://localhost:8080/app2/`):

```bat
cd web
npm install
npm run build
```

## Configure Groq API Key (Default LLM)

Jarvis is preconfigured to use **Groq** (OpenAI-compatible) via `LLM_PROVIDERS=compat,openai,bedrock`:

- **Option 1 — Inside the app (recommended):** Open **You → API keys** (`http://localhost:8080/app2/#you`). **Groq** is selected by default: paste your key from [console.groq.com/keys](https://console.groq.com/keys), pick your models (`llama-3.3-70b-versatile` / `llama-3.1-8b-instant`), and click **Save & test**. Keys are stored locally in `backend/data/keys.json` (gitignored).
- **Option 2 — Via `.env`:** Copy `.env.example` to `.env` and fill in `COMPAT_API_KEY`. Never commit `.env`.

| Key | Purpose | Where to get it |
|---|---|---|
| `COMPAT_API_KEY` (Groq) | Open-ended requests, tool calling, agent team, memory questions | [console.groq.com/keys](https://console.groq.com/keys) |
| `SARVAM_API_KEY` *(optional)* | Voice STT/TTS in Telugu, Hindi, and English | [dashboard.sarvam.ai](https://dashboard.sarvam.ai) |
| `TAVILY_API_KEY` *(optional)* | Web and news search with sources | [app.tavily.com](https://app.tavily.com) |
| `OPENAI_API_KEY` *(optional)* | Fallback LLM / push-to-talk voice | [platform.openai.com](https://platform.openai.com/api-keys) |

With **no keys**, rule-based desktop commands (opening apps, tiling windows, calculator) still work instantly.

## What to Say

| Say | What happens |
|---|---|
| *Hey Jarvis, open YouTube, GitHub and Maps* | three windows open and tile into quarters |
| *open the calculator and search 30 plus 44* | the calculator opens and types it: **74** |
| *open 4 browsers, top left YouTube, top right GitHub, bottom left ChatGPT, bottom right Instagram* | four windows in exact quarters, each with its page |
| *move YouTube to the top right* | that window moves there (swapping if occupied) |
| *open Premiere Pro* / *open CapCut* / *open camera* | opens the installed app |
| *search pizza on Maps* / *play lo-fi on YouTube* | opens the results |
| *open Zomato on my phone* | routes the command to your paired Android phone |

## Privacy & Safety

- Runs locally on your own devices — no cloud VM logins required.
- Sending messages, emails, or payments always waits for your explicit **Yes** (enforced in code).
- Secrets stay in `.env` or `backend/data/keys.json` (both gitignored) and are never committed.

## License

MIT License — see [LICENSE](LICENSE). Originally based on [PHANTOMTONYT/line](https://github.com/PHANTOMTONYT/line).
