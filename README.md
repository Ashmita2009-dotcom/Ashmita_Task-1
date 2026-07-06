# Aurora AI — Premium Voice Assistant

Aurora AI is a production-quality, minimal, and aesthetic local Voice AI Assistant inspired by ChatGPT Voice Mode, Arc Browser, Apple macOS, and Linear. It utilizes a FastAPI + WebSockets backend combined with a premium, responsive glassmorphic web visualizer dashboard.

---

## Project Architecture

```
app/
├── assistant/
│   ├── speech.py     # Captures audio, ambient noise calibration, wake-word parsing
│   ├── tts.py        # Offline Text-To-Speech worker in dedicated OS thread
│   ├── intents.py    # Semantic sentence parsing & vector classification
│   ├── reminder.py   # Scheduled timers & reminder alerts
│   ├── email.py      # SMTP client for sending outbound emails
│   ├── weather.py    # OpenWeatherMap API coordinator & weather fetcher
│   ├── search.py     # Web browser executor and Wikipedia API crawler
│   └── knowledge.py  # Local QA index, DuckDuckGo parser, LLM fallback client
├── database/
│   └── db_manager.py # Local SQLite storage manager and Firestore sync hooks
├── ui/
│   ├── index.html    # Core dashboard interface
│   ├── styles.css    # Premium glassmorphic stylesheets & keyframe visualizers
│   └── app.js        # Websockets handler, modal loaders, Web Audio synth chime
├── api/
│   ├── routes.py     # REST endpoints (Settings, Custom commands, Reminders)
│   └── websockets.py # WebSocket connections, event broadcaster, manual action route
├── config/
│   └── settings.py   # Environmental variable configuration loader
├── main.py           # Application lifespan manager & server entry point
├── logs/             # System logs directory
requirements.txt      # Dependency configurations
.env                  # Private config credentials
```

---

## Prerequisites & Installation

Aurora AI requires Python 3.12. Follow these setup steps:

### 1. Clone & Setup Virtual Environment
Initialize a fresh virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. PyAudio & PortAudio System Requirements (Critical for macOS)
PyAudio requires the system-level `portaudio` library to communicate with your Mac's microphone.

```bash
# 1. Install PortAudio via Homebrew
brew install portaudio

# 2. Install dependencies (which will build PyAudio targeting portaudio)
pip install -r requirements.txt
```

> [!TIP]
> **Troubleshooting PyAudio on macOS**:
> If you encounter compilation errors while pip installing `pyaudio`, run:
> ```bash
> pip install --global-option='build_ext' --global-option='-I/opt/homebrew/include' --global-option='-L/opt/homebrew/lib' pyaudio
> ```
> Or specify compiler paths directly:
> ```bash
> CFLAGS="-I$(brew --prefix portaudio)/include" LDFLAGS="-L$(brew --prefix portaudio)/lib" pip install pyaudio
> ```

---

## Configuration Setup

Create a `.env` file in the root directory (based on `.env.example`):
```bash
cp .env.example .env
```

### Environmental Config Fields

| Key | Purpose | Default |
|-----|---------|---------|
| `WAKE_WORDS` | Comma-separated list to wake Aurora | `hey aurora, hello aurora` |
| `DEFAULT_VOICE_SPEED` | Speech speed rate for pyttsx3 | `175` |
| `DEFAULT_VOICE_VOLUME` | Audio volume (0.0 to 1.0) | `1.0` |
| `OFFLINE_MODE` | Prevents remote calls, enforces local processing | `true` |
| `OPENWEATHERMAP_API_KEY` | Real weather API Key | *Empty* |
| `SMTP_SERVER` / `SMTP_PORT` | SMTP outgoing email details | `smtp.gmail.com` / `587` |
| `SMTP_EMAIL` / `SMTP_PASSWORD` | Sender email credentials | *Empty* |
| `AI_PROVIDER` | Fallback LLM (`none`, `ollama`, or `openai`) | `none` |

### Firebase Configuration (Optional)
By default, memory, preferences, logs, and custom commands are stored offline in a local `aurora_assistant.db` SQLite database. To sync them to Google Cloud Firestore:
1. Create a Firebase project in the [Firebase Console](https://console.firebase.google.com/).
2. Initialize Firestore Database.
3. Navigate to Project Settings > Service Accounts and click **Generate New Private Key**.
4. Save the service account JSON key on your system and set its absolute path in `.env`:
   ```env
   FIREBASE_CREDENTIALS_PATH=/path/to/your/firebase-adminsdk-key.json
   ```

---

## Running the Assistant

Start the FastAPI backend and web client:
```bash
uvicorn app.main:app --reload
```

Open your browser and navigate to **`http://localhost:8000`**.

---

## Voice Interaction Examples

*   **Greeting**: *"Hello Aurora"*
*   **Check Weather**: *"How is the weather in Paris?"* / *"I'm freezing outside"* (inferred intent)
*   **Time & Date**: *"What's the current time?"* / *"What is today's date?"*
*   **Reminder**: *"Remind me in 5 minutes to drink water"* / *"Set a reminder in 10 seconds to call John"*
*   **Send Email**: *"Send an email to user@example.com saying Hello world"*
*   **Search**: *"Search Google for machine learning agents"* / *"Lookup quantum mechanics on Wikipedia"*
*   **Knowledge**: *"Why is the sky blue?"*

---

## Privacy Policy

Aurora AI is designed as a **privacy-first local assistant**.
*   **Microphone & Audio Processing**: All voice wake-word triggers and speech recognition recordings are processed entirely on your local machine. No voice recordings are transmitted to or stored in any cloud service.
*   **Text Transcription**: Audio transcripts are converted to text locally on the host CPU. If you enable `LLM Fallback` (`AI_PROVIDER=openai`), transcripts will be transmitted securely to OpenAI API endpoints only if a local intent is not matched.
*   **Data Storage**: Logs, reminders, configurations, and chat logs are stored inside a local file (`aurora_assistant.db`). Under Firestore synchronization mode, data is mirrored securely to your private Google Firebase instances.
*   **Data Deletion**: To wipe all saved data, delete the local `aurora_assistant.db` file.
