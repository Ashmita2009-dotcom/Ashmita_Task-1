import threading
import logging
from typing import Callable, Optional
from app.config.settings import settings
from app.database.db_manager import db

logger = logging.getLogger("aurora.speech")

class SpeechManager:
    """Manages audio recording, ambient calibration, wake word detection, and transcription."""

    def __init__(self):
        self.recognizer = None
        self.microphone = None
        self.is_listening = False
        self.background_listener_stop_fn: Optional[Callable[[], None]] = None
        
        self.state_callback: Optional[Callable[[str], None]] = None
        self.query_callback: Optional[Callable[[str], None]] = None
        
        self.mic_available = False
        self.lock = threading.Lock()
        self._init_complete = threading.Event()
        self._init_error = None
        self.active_listen_mode = False
        
        # Async setup of mic
        threading.Thread(target=self._init_microphone, daemon=True).start()

    def set_callbacks(self, state_callback: Callable[[str], None], query_callback: Callable[[str], None]):
        """Registers callbacks for assistant state updates and processed queries."""
        self.state_callback = state_callback
        self.query_callback = query_callback

    def _init_microphone(self):
        """Initializes SpeechRecognition engine and verifies microphone hardware."""
        try:
            import speech_recognition as sr
            with self.lock:
                self.recognizer = sr.Recognizer()
                self.recognizer.dynamic_energy_threshold = True
                self.recognizer.pause_threshold = 1.0

                mics = sr.Microphone.list_microphone_names()
                if not mics:
                    logger.warning("No microphone devices detected by SpeechRecognition.")
                    self._init_error = "no_mic"
                    self._update_state("error_no_mic")
                    self._init_complete.set()
                    return

                self.microphone = sr.Microphone()
                self.mic_available = True
                logger.info("Speech recognition microphone initialized.")

                with self.microphone as source:
                    logger.info("Calibrating microphone for ambient noise...")
                    self.recognizer.adjust_for_ambient_noise(source, duration=1.0)
                    logger.info(f"Microphone energy threshold set to: {self.recognizer.energy_threshold}")

        except ImportError:
            self._init_error = "missing_dependency"
            logger.error("SpeechRecognition or PyAudio not installed. Microphone input disabled.")
            self._update_state("error_no_mic")
        except Exception as e:
            self._init_error = str(e)
            logger.error(f"Failed to initialize microphone: {e}")
            self._update_state("error_no_mic")
        finally:
            self._init_complete.set()

    def _update_state(self, state: str):
        """Broadcasts state adjustments to the state callback."""
        if self.state_callback:
            try:
                self.state_callback(state)
            except Exception as e:
                logger.error(f"Error executing state callback in speech manager: {e}")

    def start_listening(self):
        """Starts continuous wake word listening in the background."""
        if not self._init_complete.wait(timeout=5.0):
            logger.warning("Timed out waiting for microphone initialization.")
            self._update_state("error_mic_failed")
            return

        if not self.mic_available:
            logger.warning("Cannot start listening: Microphone not initialized.")
            self._update_state("error_no_mic")
            return

        with self.lock:
            if self.is_listening:
                return
            
            try:
                # Stop existing if any
                if self.background_listener_stop_fn:
                    self.background_listener_stop_fn()
                
                # Setup background listener
                self.background_listener_stop_fn = self.recognizer.listen_in_background(
                    self.microphone, 
                    self._background_audio_callback,
                    phrase_time_limit=10.0
                )
                self.is_listening = True
                self._update_state("idle")
                db.add_log("INFO", "speech", "Continuous background listening started.")
            except Exception as e:
                logger.error(f"Error starting background listening: {e}")
                self._update_state("error_mic_failed")

    def stop_listening(self):
        """Stops background listening."""
        with self.lock:
            if not self.is_listening:
                return
            if self.background_listener_stop_fn:
                self.background_listener_stop_fn()
                self.background_listener_stop_fn = None
            self.is_listening = False
            logger.info("Continuous background listening stopped.")

    def trigger_active_listening(self):
        """Force the assistant to enter active listening mode immediately (bypassing wake word)."""
        if not self.mic_available:
            logger.warning("Microphone not available for manual listening.")
            return

        self.active_listen_mode = True
        # Run active listening in a separate thread so it doesn't block the caller
        threading.Thread(target=self._run_active_listen_loop, daemon=True).start()

    def _run_active_listen_loop(self):
        """Directly listens for a single utterance and processes it."""
        try:
            self.stop_listening()  # Pause continuous listener during active listen
            self._update_state("listening")
            db.add_log("INFO", "speech", "Active listening manually triggered.")
            
            with self.microphone as source:
                try:
                    # Capture single query
                    audio = self.recognizer.listen(source, timeout=5.0, phrase_time_limit=8.0)
                    self._update_state("thinking")
                    self._process_audio(audio)
                except Exception as e:
                    logger.warning(f"Active listening timeout or error: {e}")
                    self._update_state("idle")
        finally:
            self.active_listen_mode = False
            self.start_listening()  # Resume wake-word detection

    def _background_audio_callback(self, recognizer, audio):
        """Callback invoked by SpeechRecognition background thread when utterance is detected."""
        # Process the audio in a new thread to not block the listener
        threading.Thread(target=self._process_audio, args=(audio,), daemon=True).start()

    def _process_audio(self, audio):
        """Transcribes audio and checks for wake words / active queries."""
        try:
            # Transcribe via Google Web Speech (Free, fast, standard)
            text = self.recognizer.recognize_google(audio).strip()
            logger.info(f"Raw voice transcription: '{text}'")
            
            # Check wake word
            lowercase_text = text.lower()
            wake_word_detected = False
            query = ""
            
            # Determine if current state is already waiting for command
            # If so, we bypass the wake word check. But background listener only checks wake word.
            for wake_word in settings.WAKE_WORDS:
                if lowercase_text.startswith(wake_word):
                    wake_word_detected = True
                    # Extract the query after the wake word
                    query = text[len(wake_word):].strip()
                    # Clean punctuation
                    if query.startswith(",") or query.startswith("."):
                        query = query[1:].strip()
                    break
            
            if wake_word_detected:
                db.add_log("INFO", "speech", f"Wake word matched in transcription: '{text}'")
                if query:
                    if self.query_callback:
                        self.query_callback(query)
                else:
                    if self.query_callback:
                        self.query_callback("")
            elif self.active_listen_mode and text:
                db.add_log("INFO", "speech", f"Processing active-listen transcription: '{text}'")
                if self.query_callback:
                    self.query_callback(text)
            
        except Exception as e:
            # Silence transcript errors unless they are critical API failures
            err_str = str(e)
            if "UnknownValueError" in err_str or not err_str:
                # Speech recognition did not understand the audio
                pass
            else:
                logger.error(f"Speech recognition processing error: {e}")

# Global Speech Manager Instance
speech = SpeechManager()
