import asyncio
import logging
import threading
from datetime import datetime, timedelta
from typing import Dict, Any, List, Callable, Optional
from app.database.db_manager import db
from app.assistant.tts import tts

logger = logging.getLogger("aurora.reminder")

class ReminderManager:
    """Schedules, triggers, and persists reminders using background timers."""

    def __init__(self):
        self.timers: Dict[int, threading.Timer] = {}
        self.websocket_broadcast_callback: Optional[Callable[[Dict[str, Any]], None]] = None

    def set_websocket_callback(self, callback: Callable[[Dict[str, Any]], None]):
        """Sets callback to notify UI via websocket when a reminder triggers."""
        self.websocket_broadcast_callback = callback
        # Load and reschedule pending reminders from database on startup
        self._load_pending_reminders()

    def _load_pending_reminders(self):
        """Finds any pending reminders in the database and schedules them."""
        try:
            pending = db.get_pending_reminders()
            now = datetime.now()
            
            for r in pending:
                reminder_id = r["id"]
                text = r["text"]
                trigger_time = datetime.fromisoformat(r["trigger_time"])
                
                if trigger_time <= now:
                    # Reminder was missed while assistant was closed.
                    # Fire it immediately with a note.
                    logger.info(f"Firing missed reminder ID {reminder_id} immediately.")
                    self._fire_reminder(reminder_id, text, missed=True)
                else:
                    # Schedule it
                    seconds_left = (trigger_time - now).total_seconds()
                    logger.info(f"Rescheduling reminder ID {reminder_id} in {seconds_left:.1f}s.")
                    self._schedule_timer(reminder_id, text, seconds_left)
                    
        except Exception as e:
            logger.error(f"Error loading pending reminders: {e}")

    def create_reminder(self, text: str, seconds: int) -> int:
        """Creates a new reminder, persists it in DB, and sets up a background timer."""
        trigger_time = datetime.now() + timedelta(seconds=seconds)
        
        # Save to database
        reminder_id = db.add_reminder(text, trigger_time)
        
        # Schedule the timer
        self._schedule_timer(reminder_id, text, seconds)
        return reminder_id

    def _schedule_timer(self, reminder_id: int, text: str, seconds: float):
        """Creates and starts a threading.Timer."""
        timer = threading.Timer(seconds, self._fire_reminder, args=(reminder_id, text))
        timer.daemon = True
        self.timers[reminder_id] = timer
        timer.start()

    def cancel_reminder(self, reminder_id: int):
        """Cancels a scheduled reminder."""
        if reminder_id in self.timers:
            self.timers[reminder_id].cancel()
            del self.timers[reminder_id]
            db.update_reminder_status(reminder_id, "canceled")
            db.add_log("INFO", "reminder", f"Canceled reminder ID {reminder_id}")

    def _fire_reminder(self, reminder_id: int, text: str, missed: bool = False):
        """Triggered when timer expires. Speaks reminder and alerts UI."""
        logger.info(f"Firing reminder ID {reminder_id}: {text}")
        
        # Update database status
        db.update_reminder_status(reminder_id, "completed")
        
        # Remove active timer reference
        if reminder_id in self.timers:
            del self.timers[reminder_id]

        # 1. Voice alert via TTS
        msg = f"Excuse me. This is your reminder to: {text}."
        if missed:
            msg = f"Excuse me. You have a missed reminder: {text}."
        
        tts.speak(msg)
        
        # 2. UI/Websocket alert
        if self.websocket_broadcast_callback:
            try:
                # Trigger callback (non-blocking)
                self.websocket_broadcast_callback({
                    "event": "reminder_trigger",
                    "data": {
                        "id": reminder_id,
                        "text": text,
                        "missed": missed,
                        "timestamp": datetime.now().isoformat()
                    }
                })
            except Exception as e:
                logger.error(f"Failed to broadcast reminder to UI: {e}")

# Global Reminder Manager Instance
reminder_manager = ReminderManager()
