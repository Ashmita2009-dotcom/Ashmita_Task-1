import queue
import threading
import logging
from typing import Callable, Optional
from app.config.settings import settings
from app.database.db_manager import db

logger = logging.getLogger("aurora.tts")

class TTSManager:
    """Manages Text-To-Speech synthesis in a non-blocking background thread."""

    def __init__(self):
        self.speech_queue: queue.Queue = queue.Queue()
        self.state_callback: Optional[Callable[[str], None]] = None
        self.is_running = True
        self.engine = None
        self._current_text = ""
        
        # Start TTS background loop
        self.thread = threading.Thread(target=self._tts_worker, daemon=True)
        self.thread.start()

    def set_state_callback(self, callback: Callable[[str], None]):
        """Sets the callback to invoke when TTS state changes (speaking vs idle)."""
        self.state_callback = callback

    def speak(self, text: str):
        """Queues a text sentence to be spoken out loud."""
        if not text:
            return
        logger.info(f"Queuing TTS text: {text}")
        self.speech_queue.put(text)

    def stop(self):
        """Clears the speech queue and attempts to stop current synthesis."""
        # Empty the queue
        while not self.speech_queue.empty():
            try:
                self.speech_queue.get_nowait()
            except queue.Empty:
                break
        
        # Stop pyttsx3 engine
        if self.engine:
            try:
                self.engine.stop()
            except Exception as e:
                logger.error(f"Failed to stop TTS engine: {e}")
        
        self._current_text = ""
        self._update_state("idle")

    def shutdown(self):
        """Cleans up and terminates the TTS background thread."""
        self.is_running = False
        self.speech_queue.put(None)  # Sentinel to stop thread
        self.thread.join(timeout=1.0)

    def get_voices(self) -> list:
        """Retrieves list of available voices from pyttsx3."""
        if not self.engine:
            self._init_engine()
        
        if not self.engine:
            return []
            
        try:
            voices = self.engine.getProperty("voices")
            return [{"id": voice.id, "name": voice.name, "languages": voice.languages} for voice in voices]
        except Exception as e:
            logger.error(f"Failed to get voices: {e}")
            return []

    def _init_engine(self) -> bool:
        """Initializes the pyttsx3 engine. Returns True if successful."""
        if self.engine:
            return True
            
        try:
            import pyttsx3
            # Initialize with native OS voice drivers
            self.engine = pyttsx3.init()
            return True
        except Exception as e:
            logger.error(f"Failed to initialize pyttsx3: {e}. Running in TTS simulation mode.")
            self.engine = None
            return False

    def _update_state(self, state: str):
        """Updates internal status and invokes the registered callback."""
        if self.state_callback:
            try:
                self.state_callback(state)
            except Exception as e:
                logger.error(f"Error executing state callback: {e}")

    def _tts_worker(self):
        """Worker thread loop that pulls items from queue and speaks them."""
        logger.info("TTS background thread started.")
        
        while self.is_running:
            try:
                text = self.speech_queue.get()
                if text is None:  # Termination sentinel
                    break
                
                self._current_text = text
                db.add_log("INFO", "tts", f"Speaking: {text}")
                
                # Check for pyttsx3 initialization
                initialized = self._init_engine()
                
                if initialized and self.engine:
                    self._update_state("speaking")
                    try:
                        # Configure dynamic speed and volume settings
                        speed = db.get_preference("voice_speed", settings.DEFAULT_VOICE_SPEED)
                        volume = db.get_preference("voice_volume", settings.DEFAULT_VOICE_VOLUME)
                        voice_id = db.get_preference("voice_id", None)
                        
                        self.engine.setProperty("rate", speed)
                        self.engine.setProperty("volume", volume)
                        if voice_id:
                            self.engine.setProperty("voice", voice_id)
                        
                        # Execute speech
                        self.engine.say(text)
                        self.engine.runAndWait()
                    except Exception as e:
                        logger.error(f"Error during pyttsx3 runAndWait: {e}")
                else:
                    # Simulation mode fallback: log output and pause briefly
                    self._update_state("speaking")
                    logger.info(f"[TTS Simulation Mode] Speaking: '{text}'")
                    import time
                    # Estimate reading speed (approx 150 words per minute -> 2.5 words per second)
                    word_count = len(text.split())
                    delay = max(1.0, word_count / 2.5)
                    time.sleep(delay)
                
                self.speech_queue.task_done()
                self._update_state("idle")
                self._current_text = ""
                
            except Exception as e:
                logger.error(f"Error in TTS worker: {e}")
                self._update_state("idle")
                self._current_text = ""

# Global TTS Manager Instance
tts = TTSManager()
