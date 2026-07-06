from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from app.database.db_manager import db
from app.config.settings import settings

router = APIRouter(prefix="/api")

# --- Pydantic Schemas ---
class SettingsPayload(BaseModel):
    voice_speed: int = Field(..., ge=50, le=300)
    voice_volume: float = Field(..., ge=0.0, le=1.0)
    voice_id: Optional[str] = None
    default_location: str
    smtp_server: str
    smtp_port: int
    smtp_email: str
    smtp_password: Optional[str] = None
    openweathermap_api_key: Optional[str] = None
    ai_provider: str
    ai_api_url: Optional[str] = None
    ai_api_key: Optional[str] = None
    ai_model: Optional[str] = None

class CustomCommandPayload(BaseModel):
    trigger_phrase: str
    action_type: str  # 'open_url', 'play_music', 'system_volume', 'brightness'
    action_value: str

class TextCommandPayload(BaseModel):
    text: str

# --- Settings API ---
@router.get("/settings")
async def get_app_settings():
    """Retrieves all current settings and preferences."""
    # Read voices list from TTS engine safely
    from app.assistant.tts import tts
    available_voices = tts.get_voices()
    
    return {
        "voice_speed": db.get_preference("voice_speed", settings.DEFAULT_VOICE_SPEED),
        "voice_volume": db.get_preference("voice_volume", settings.DEFAULT_VOICE_VOLUME),
        "voice_id": db.get_preference("voice_id", ""),
        "default_location": db.get_preference("default_location", "New York"),
        "smtp_server": settings.SMTP_SERVER,
        "smtp_port": settings.SMTP_PORT,
        "smtp_email": settings.SMTP_EMAIL,
        "openweathermap_api_key": settings.OPENWEATHERMAP_API_KEY,
        "ai_provider": settings.AI_PROVIDER,
        "ai_api_url": settings.AI_API_URL,
        "ai_model": settings.AI_MODEL,
        "ai_api_key": settings.AI_API_KEY,
        "available_voices": available_voices
    }

@router.post("/settings")
async def update_app_settings(data: SettingsPayload):
    """Updates settings and updates config variables dynamically."""
    try:
        db.save_preference("voice_speed", data.voice_speed)
        db.save_preference("voice_volume", data.voice_volume)
        db.save_preference("voice_id", data.voice_id or "")
        db.save_preference("default_location", data.default_location)
        
        # Write back to local .env and update memory configuration
        import os
        from pathlib import Path
        env_path = Path(__file__).resolve().parents[2] / ".env"
        
        # Simple env file updating mechanism
        lines = []
        if env_path.exists():
            with open(env_path, "r") as f:
                lines = f.readlines()
        
        # Helper to set value
        def set_env_line(key: str, val: str):
            for i, line in enumerate(lines):
                if line.startswith(f"{key}="):
                    lines[i] = f"{key}={val}\n"
                    return
            lines.append(f"{key}={val}\n")
            
        set_env_line("DEFAULT_VOICE_SPEED", str(data.voice_speed))
        set_env_line("DEFAULT_VOICE_VOLUME", str(data.voice_volume))
        set_env_line("OPENWEATHERMAP_API_KEY", data.openweathermap_api_key or "")
        set_env_line("SMTP_SERVER", data.smtp_server)
        set_env_line("SMTP_PORT", str(data.smtp_port))
        set_env_line("SMTP_EMAIL", data.smtp_email)
        if data.smtp_password is not None:
            set_env_line("SMTP_PASSWORD", data.smtp_password)
        set_env_line("AI_PROVIDER", data.ai_provider)
        set_env_line("AI_API_URL", data.ai_api_url or "")
        if data.ai_api_key is not None:
            set_env_line("AI_API_KEY", data.ai_api_key)
        set_env_line("AI_MODEL", data.ai_model or "")
        
        with open(env_path, "w") as f:
            f.writelines(lines)
            
        # Trigger config settings reload
        settings.reload()
        db.add_log("INFO", "settings", "Application settings updated and reloaded.")
        
        return {"status": "success", "message": "Settings updated successfully."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update settings: {e}")

# --- Custom Commands API ---
@router.get("/commands", response_model=List[Dict[str, Any]])
async def get_custom_commands():
    """Fetches all custom commands."""
    return db.get_all_custom_commands()

@router.post("/commands")
async def add_custom_command(cmd: CustomCommandPayload):
    """Creates or updates a custom phrase action trigger."""
    success = db.save_custom_command(cmd.trigger_phrase, cmd.action_type, cmd.action_value)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to save custom command.")
    return {"status": "success", "message": "Command saved successfully."}

@router.delete("/commands/{phrase}")
async def delete_custom_command(phrase: str):
    """Deletes a custom command by trigger phrase."""
    success = db.delete_custom_command(phrase)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to delete command.")
    return {"status": "success", "message": "Command deleted successfully."}

# --- Reminders API ---
@router.get("/reminders")
async def get_reminders():
    """Gets list of pending reminders."""
    return db.get_pending_reminders()

@router.delete("/reminders/{reminder_id}")
async def cancel_active_reminder(reminder_id: int):
    """Cancels a scheduled reminder by its ID."""
    from app.assistant.reminder import reminder_manager
    reminder_manager.cancel_reminder(reminder_id)
    return {"status": "success", "message": f"Reminder {reminder_id} canceled successfully."}

# --- Conversation & History API ---
@router.get("/history")
async def get_chat_history(limit: int = Query(50, ge=1, le=100)):
    """Retrieves conversation thread."""
    return db.get_conversation_history(limit)

@router.get("/logs")
async def get_system_logs(limit: int = Query(50, ge=1, le=200)):
    """Retrieves the latest execution logs from sqlite database."""
    import sqlite3
    logs = []
    try:
        with sqlite3.connect(settings.DB_PATH) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM logs ORDER BY id DESC LIMIT ?", (limit,))
            for row in cursor.fetchall():
                logs.append(dict(row))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read logs: {e}")
    return logs
