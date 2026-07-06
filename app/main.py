import os
import asyncio
import logging
import platform
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from datetime import datetime

from app.config.settings import settings
from app.database.db_manager import db
from app.assistant.tts import tts
from app.assistant.speech import speech
from app.assistant.intents import intent_classifier, INTENT_GREETING, INTENT_TIME, INTENT_DATE, INTENT_WEATHER, INTENT_EMAIL, INTENT_REMINDER, INTENT_GOOGLE, INTENT_WIKI, INTENT_HELP, INTENT_KNOWLEDGE
from app.assistant.reminder import reminder_manager
from app.assistant.email import email_manager
from app.assistant.weather import weather_manager
from app.assistant.search import search_manager
from app.assistant.knowledge import knowledge_manager
from app.api.routes import router as api_router
from app.api.websockets import websocket_endpoint, manager

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(settings.LOG_DIR / "aurora.log", encoding="utf-8")
    ]
)
logger = logging.getLogger("aurora.main")

# Global reference to running event loop for WS sync bridge
app_loop = None

def set_system_volume(volume: int) -> None:
    """Adjusts system master volume if the host OS supports it."""
    if volume < 0 or volume > 100:
        raise ValueError("Volume must be between 0 and 100.")

    if platform.system() == "Darwin":
        os.system(f"osascript -e 'set volume output volume {volume}'")
    elif platform.system() == "Windows":
        # Windows volume control is not implemented in this app.
        # This branch is present for compatibility so the assistant does not crash on Windows.
        logger.info(f"Windows platform detected. Simulating volume adjustment to {volume}%.")
    else:
        raise NotImplementedError("System volume control is not supported on this platform.")


def process_query_in_thread(query: str):
    """Processes user query, logs it, executes skill, and speaks response."""
    query = query.strip()
    if not query:
        # Prompt user if empty wake word call
        prompt = "Yes? I'm listening."
        db.add_conversation_message("assistant", prompt)
        manager.broadcast_sync({"event": "transcript", "role": "assistant", "text": prompt})
        tts.speak(prompt)
        # Give short buffer for prompt speech to start, then listen
        import time
        time.sleep(1.2)
        speech.trigger_active_listening()
        return

    # 1. Log and Broadcast User input
    db.add_conversation_message("user", query)
    manager.broadcast_sync({"event": "transcript", "role": "user", "text": query})
    manager.broadcast_sync({"event": "state_change", "state": "thinking"})
    
    # Check Local KB first for static assistant identity QA
    local_answer = knowledge_manager._query_local_kb(query.strip().lower())
    if local_answer:
        db.add_conversation_message("assistant", local_answer)
        manager.broadcast_sync({"event": "transcript", "role": "assistant", "text": local_answer})
        tts.speak(local_answer)
        return

    # 2. Determine Intent
    intent, score = intent_classifier.classify(query)
    logger.info(f"Classified query: '{query}' -> intent: '{intent}' (score: {score:.2f})")
    
    response = ""
    try:
        if intent == "custom_command":
            cmd = db.get_custom_command(query)
            action_type = cmd["action_type"]
            action_value = cmd["action_value"]
            
            if action_type == "open_url":
                import webbrowser
                webbrowser.open(action_value)
                response = f"Sure. Opening custom link: {action_value}."
            elif action_type == "play_music":
                import webbrowser
                webbrowser.open(action_value)
                response = f"Playing playlist: {action_value}."
            elif action_type == "system_volume":
                try:
                    vol = int(action_value)
                    set_system_volume(vol)
                    response = f"Volume adjusted to {vol} percent."
                except ValueError:
                    response = "Please provide a numeric volume percentage between 0 and 100."
                except NotImplementedError:
                    response = "System volume adjustment is not supported on this operating system."
                except Exception as e:
                    logger.error(f"Volume adjustment failed: {e}")
                    response = "I couldn't adjust system volume on this device."
            elif action_type == "brightness":

                try:
                    # Log action for brightness
                    response = f"Simulating display brightness change to {action_value} percent."
                except:
                    response = "I couldn't adjust brightness."
            else:
                response = f"Executing custom command for {query}."
                
        elif intent == INTENT_GREETING:
            response = "Hello! Nice to see you. How can I help today?"
            
        elif intent == INTENT_TIME:
            now = datetime.now().astimezone()
            time_str = now.strftime("%I:%M %p").lstrip("0")
            response = f"It's {time_str}."
            
        elif intent == INTENT_DATE:
            now = datetime.now().astimezone()
            date_str = now.strftime("%A, %B %d, %Y")
            response = f"Today is {date_str}."
            
        elif intent == INTENT_WEATHER:
            loc = intent_classifier.extract_weather_location(query)
            success, response = weather_manager.get_weather(loc)
            
        elif intent == INTENT_EMAIL:
            email_info = intent_classifier.extract_email_entities(query)
            recipient = email_info["recipient"]
            subject = email_info["subject"]
            body = email_info["body"]
            
            if not recipient or not body:
                response = "I need an email address and a message body to send an email. For example, say: send email to john@example.com saying hello."
            else:
                success, response = email_manager.send_email(recipient, subject, body)
                
        elif intent == INTENT_REMINDER:
            rem = intent_classifier.extract_reminder_entities(query)
            reminder_manager.create_reminder(rem["text"], rem["seconds"])
            
            # Format time phrase
            sec = rem["seconds"]
            if sec < 60:
                time_phrase = f"{sec} seconds"
            elif sec % 60 == 0:
                time_phrase = f"{sec // 60} minutes"
            else:
                time_phrase = f"{sec / 60:.1f} minutes"
                
            response = f"Sure. I will remind you to {rem['text']} in {time_phrase}."
            
        elif intent == INTENT_GOOGLE:
            sq = intent_classifier.extract_search_query(query, intent)
            response = search_manager.google_search(sq)
            
        elif intent == INTENT_WIKI:
            sq = intent_classifier.extract_search_query(query, intent)
            success, response = search_manager.wikipedia_search(sq)
            
        elif intent == INTENT_HELP:
            response = "I can check the weather, schedule reminders, send SMTP emails, search Wikipedia, open sites, or answer general questions. What can I do for you?"
            
        else: # INTENT_KNOWLEDGE
            history = db.get_conversation_history()
            response = knowledge_manager.query(query, history)
            
    except Exception as e:
        logger.error(f"Error executing skill handler: {e}")
        response = "I encountered an error executing that request. Please try again."

    # 3. Log and Broadcast Assistant response
    db.add_conversation_message("assistant", response)
    manager.broadcast_sync({"event": "transcript", "role": "assistant", "text": response})
    
    # 4. Speak response
    tts.speak(response)

# Callback connectors
def on_speech_state_change(state: str):
    """Sends speech recognition state updates to client."""
    manager.broadcast_sync({"event": "state_change", "state": state})

def on_tts_state_change(state: str):
    """Sends TTS state updates to client."""
    manager.broadcast_sync({"event": "state_change", "state": state})

def on_reminder_fired(event_payload: dict):
    """Sends active reminder alarm events to client."""
    manager.broadcast_sync(event_payload)

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handles lifecycle events of the FastAPI server."""
    global app_loop
    app_loop = asyncio.get_running_loop()
    
    # 1. Setup Intent-Knowledge cross-bindings
    knowledge_manager.intent_classifier = intent_classifier
    knowledge_manager._init_local_kb()
    
    # 2. Register callbacks
    speech.set_callbacks(
        state_callback=on_speech_state_change,
        query_callback=process_query_in_thread
    )
    tts.set_state_callback(on_tts_state_change)
    reminder_manager.set_websocket_callback(on_reminder_fired)
    
    # 3. Register client websocket actions
    manager.register_triggers(
        command_processor=process_query_in_thread,
        active_listen_trigger=speech.trigger_active_listening,
        stop_speak_trigger=tts.stop
    )
    
    # 4. Boot continuous microphone loop
    speech.start_listening()
    db.add_log("INFO", "system", "Aurora AI Core Engine initialized successfully.")
    
    yield
    
    # Clean termination
    speech.stop_listening()
    tts.shutdown()
    db.add_log("INFO", "system", "Aurora AI Core Engine shut down.")

app = FastAPI(
    title="Aurora AI",
    description="Premium Voice AI Assistant API",
    version="1.0.0",
    lifespan=lifespan
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount routes
app.include_router(api_router)

# Mount WebSocket endpoint
app.add_api_websocket_route("/ws", websocket_endpoint)

# Mount UI static folder (CSS, JS, Assets)
ui_path = Path(__file__).resolve().parent / "ui"
if ui_path.exists():
    app.mount("/static", StaticFiles(directory=str(ui_path)), name="static")

@app.get("/")
async def get_index():
    """Serves the main application dashboard."""
    index_file = ui_path / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return HTMLResponse("<h1>Aurora UI not found. Check app/ui/index.html</h1>", status_code=404)
