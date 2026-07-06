import os
from pathlib import Path
from dotenv import load_dotenv

# Load env variables from root directory
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=ENV_PATH)

class Settings:
    """Application configuration and environment manager."""
    
    def __init__(self):
        # Base paths
        self.BASE_DIR = Path(__file__).resolve().parents[2]
        self.LOG_DIR = self.BASE_DIR / "logs"
        self.LOG_DIR.mkdir(exist_ok=True)
        
        # Audio settings
        wake_words_str = os.getenv("WAKE_WORDS", "hey aurora,hello aurora")
        self.WAKE_WORDS = [word.strip().lower() for word in wake_words_str.split(",") if word.strip()]
        self.DEFAULT_VOICE_SPEED = int(os.getenv("DEFAULT_VOICE_SPEED", "175"))
        self.DEFAULT_VOICE_VOLUME = float(os.getenv("DEFAULT_VOICE_VOLUME", "1.0"))
        
        # Operational mode
        self.OFFLINE_MODE = os.getenv("OFFLINE_MODE", "true").lower() in ("true", "1", "yes")
        
        # Database settings
        self.FIREBASE_CREDENTIALS_PATH = os.getenv("FIREBASE_CREDENTIALS_PATH", "")
        self.DB_PATH = str(self.BASE_DIR / "aurora_assistant.db")
        
        # API Keys
        self.OPENWEATHERMAP_API_KEY = os.getenv("OPENWEATHERMAP_API_KEY", "")
        
        # SMTP configuration
        self.SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
        self.SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
        self.SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
        self.SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
        
        # AI Fallback / LLM Settings
        self.AI_PROVIDER = os.getenv("AI_PROVIDER", "none").lower()
        self.AI_API_URL = os.getenv("AI_API_URL", "")
        self.AI_API_KEY = os.getenv("AI_API_KEY", "")
        self.AI_MODEL = os.getenv("AI_MODEL", "")

    def reload(self):
        """Reload configuration from file."""
        load_dotenv(dotenv_path=ENV_PATH, override=True)
        self.__init__()

# Global settings instance
settings = Settings()
