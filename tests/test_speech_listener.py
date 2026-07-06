import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.assistant.speech import SpeechManager


def test_start_listening_waits_for_microphone_initialization():
    manager = SpeechManager.__new__(SpeechManager)
    manager.recognizer = type("DummyRecognizer", (), {"listen_in_background": lambda self, mic, callback, phrase_time_limit=10.0: (lambda: None)})()
    manager.microphone = object()
    manager.is_listening = False
    manager.background_listener_stop_fn = None
    manager.state_callback = None
    manager.query_callback = None
    manager.mic_available = False
    manager.lock = threading.Lock()
    manager._init_complete = threading.Event()
    manager._init_error = None

    def complete_init():
        time.sleep(0.1)
        manager.mic_available = True
        manager._init_complete.set()

    threading.Thread(target=complete_init, daemon=True).start()

    manager.start_listening()

    assert manager.is_listening
