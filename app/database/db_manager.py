import sqlite3
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional
from app.config.settings import settings

logger = logging.getLogger("aurora.database")

class DatabaseManager:
    """Manages SQLite storage and Firestore synchronization for Aurora AI."""

    def __init__(self):
        self.db_path = settings.DB_PATH
        self.firestore_db = None
        self._init_sqlite()
        self._init_firestore()

    def _init_sqlite(self):
        """Initializes the local SQLite database schema."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Logs table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT DEFAULT (datetime('now', 'localtime')),
                        level TEXT,
                        category TEXT,
                        message TEXT
                    )
                """)
                
                # Reminders table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS reminders (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        text TEXT,
                        trigger_time TEXT,
                        status TEXT DEFAULT 'pending'
                    )
                """)
                
                # Custom commands table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS custom_commands (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        trigger_phrase TEXT UNIQUE,
                        action_type TEXT,
                        action_value TEXT
                    )
                """)
                
                # Memory (Key-Value) table for preferences
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS memory (
                        key TEXT PRIMARY KEY,
                        value TEXT
                    )
                """)
                
                # Conversation History table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS conversation_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT DEFAULT (datetime('now', 'localtime')),
                        role TEXT,
                        message TEXT
                    )
                """)
                conn.commit()
        except Exception as e:
            logger.error(f"Error initializing SQLite: {e}")

    def _init_firestore(self):
        """Attempts to initialize Google Cloud Firestore if credentials are provided."""
        if not settings.FIREBASE_CREDENTIALS_PATH:
            return
        
        try:
            import google.oauth2.service_account
            from google.cloud import firestore
            
            # Setup environment variable for Google Credentials
            import os
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = settings.FIREBASE_CREDENTIALS_PATH
            
            self.firestore_db = firestore.Client()
            logger.info("Firebase Firestore initialized successfully.")
        except Exception as e:
            logger.warning(f"Failed to initialize Firestore (falling back entirely to SQLite): {e}")

    # --- Logs ---
    def add_log(self, level: str, category: str, message: str):
        """Appends an execution or system log entry."""
        try:
            timestamp = datetime.now().isoformat()
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO logs (timestamp, level, category, message) VALUES (?, ?, ?, ?)",
                    (timestamp, level, category, message)
                )
                conn.commit()
            
            # Sync to Firestore if available
            if self.firestore_db:
                self.firestore_db.collection("logs").add({
                    "timestamp": timestamp,
                    "level": level,
                    "category": category,
                    "message": message
                })
        except Exception as e:
            logger.error(f"Failed to save log: {e}")

    # --- Reminders ---
    def add_reminder(self, text: str, trigger_time: datetime) -> int:
        """Saves a new pending reminder."""
        time_str = trigger_time.isoformat()
        reminder_id = -1
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO reminders (text, trigger_time, status) VALUES (?, ?, 'pending')",
                    (text, time_str)
                )
                conn.commit()
                reminder_id = cursor.lastrowid
            
            self.add_log("INFO", "reminder", f"Created reminder ID {reminder_id}: {text} at {time_str}")
            
            if self.firestore_db and reminder_id != -1:
                self.firestore_db.collection("reminders").document(str(reminder_id)).set({
                    "text": text,
                    "trigger_time": time_str,
                    "status": "pending"
                })
        except Exception as e:
            logger.error(f"Failed to save reminder: {e}")
        return reminder_id

    def get_pending_reminders(self) -> List[Dict[str, Any]]:
        """Retrieves all pending reminders."""
        reminders = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM reminders WHERE status = 'pending'")
                for row in cursor.fetchall():
                    reminders.append(dict(row))
        except Exception as e:
            logger.error(f"Failed to query reminders: {e}")
        return reminders

    def update_reminder_status(self, reminder_id: int, status: str):
        """Updates the status of a reminder (e.g., completed or canceled)."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE reminders SET status = ? WHERE id = ?", (status, reminder_id))
                conn.commit()
            
            if self.firestore_db:
                self.firestore_db.collection("reminders").document(str(reminder_id)).update({
                    "status": status
                })
        except Exception as e:
            logger.error(f"Failed to update reminder status: {e}")

    # --- Custom Commands ---
    def save_custom_command(self, trigger_phrase: str, action_type: str, action_value: str) -> bool:
        """Saves or updates a custom action command mapping."""
        phrase = trigger_phrase.strip().lower()
        success = False
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO custom_commands (trigger_phrase, action_type, action_value)
                    VALUES (?, ?, ?)
                    ON CONFLICT(trigger_phrase) DO UPDATE SET
                        action_type=excluded.action_type,
                        action_value=excluded.action_value
                    """,
                    (phrase, action_type, action_value)
                )
                conn.commit()
                success = True
            
            self.add_log("INFO", "settings", f"Saved custom command: '{phrase}' -> {action_type} ({action_value})")
            
            if self.firestore_db:
                self.firestore_db.collection("custom_commands").document(phrase).set({
                    "action_type": action_type,
                    "action_value": action_value
                })
        except Exception as e:
            logger.error(f"Failed to save custom command: {e}")
        return success

    def get_custom_command(self, trigger_phrase: str) -> Optional[Dict[str, str]]:
        """Finds custom command match by phrase."""
        phrase = trigger_phrase.strip().lower()
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT action_type, action_value FROM custom_commands WHERE trigger_phrase = ?", (phrase,))
                row = cursor.fetchone()
                if row:
                    return dict(row)
        except Exception as e:
            logger.error(f"Failed to check custom command: {e}")
        return None

    def get_all_custom_commands(self) -> List[Dict[str, Any]]:
        """Retrieves list of all custom commands."""
        commands = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT trigger_phrase, action_type, action_value FROM custom_commands")
                for row in cursor.fetchall():
                    commands.append(dict(row))
        except Exception as e:
            logger.error(f"Failed to fetch custom commands: {e}")
        return commands

    def delete_custom_command(self, trigger_phrase: str) -> bool:
        """Deletes a custom command."""
        phrase = trigger_phrase.strip().lower()
        success = False
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM custom_commands WHERE trigger_phrase = ?", (phrase,))
                conn.commit()
                success = True
            
            if self.firestore_db:
                self.firestore_db.collection("custom_commands").document(phrase).delete()
        except Exception as e:
            logger.error(f"Failed to delete custom command: {e}")
        return success

    # --- User Memory & Preferences ---
    def save_preference(self, key: str, value: Any) -> bool:
        """Saves a preference key-value pair."""
        val_str = json.dumps(value)
        success = False
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO memory (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, val_str)
                )
                conn.commit()
                success = True
            
            if self.firestore_db:
                self.firestore_db.collection("preferences").document(key).set({
                    "value": value
                })
        except Exception as e:
            logger.error(f"Failed to save preference '{key}': {e}")
        return success

    def get_preference(self, key: str, default: Any = None) -> Any:
        """Retrieves a preference key-value pair."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT value FROM memory WHERE key = ?", (key,))
                row = cursor.fetchone()
                if row:
                    return json.loads(row[0])
        except Exception as e:
            logger.error(f"Failed to load preference '{key}': {e}")
        return default

    # --- Conversation History ---
    def add_conversation_message(self, role: str, message: str):
        """Adds a message (user or assistant) to the conversational chat logs."""
        try:
            timestamp = datetime.now().isoformat()
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO conversation_history (timestamp, role, message) VALUES (?, ?, ?)",
                    (timestamp, role, message)
                )
                conn.commit()
            
            if self.firestore_db:
                self.firestore_db.collection("conversation_history").add({
                    "timestamp": timestamp,
                    "role": role,
                    "message": message
                })
        except Exception as e:
            logger.error(f"Failed to store conversation history: {e}")

    def get_conversation_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns the conversation history up to the set limit."""
        history = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT timestamp, role, message FROM conversation_history ORDER BY id DESC LIMIT ?",
                    (limit,)
                )
                for row in cursor.fetchall():
                    history.append(dict(row))
            # Reverse history so it is in chronological order
            history.reverse()
        except Exception as e:
            logger.error(f"Failed to query conversation history: {e}")
        return history

# Global Database Manager Instance
db = DatabaseManager()
