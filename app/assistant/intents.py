import re
import nltk
import logging
import threading
import numpy as np
from typing import Dict, Any, Tuple, Optional
from app.database.db_manager import db

logger = logging.getLogger("aurora.intents")

# Predefined intent categories
INTENT_GREETING = "greeting"
INTENT_TIME = "time"
INTENT_DATE = "date"
INTENT_WEATHER = "weather"
INTENT_EMAIL = "email"
INTENT_REMINDER = "reminder"
INTENT_GOOGLE = "search_google"
INTENT_WIKI = "search_wiki"
INTENT_HELP = "help"
INTENT_KNOWLEDGE = "knowledge"

INTENT_TEMPLATES = {
    INTENT_GREETING: [
        "hello", "hi", "good morning", "hey there", "how are you", "yo", 
        "good evening", "good afternoon", "hi there", "hello aurora"
    ],
    INTENT_TIME: [
        "what time is it", "tell me the time", "current time", "what's the time", 
        "do you have the time", "clock", "tell time"
    ],
    INTENT_DATE: [
        "what is today's date", "tell me the date", "what day is it today", 
        "what is the date", "today's date", "current date"
    ],
    INTENT_WEATHER: [
        "how's the weather", "is it raining", "what is the temperature outside", 
        "I'm freezing outside", "it's hot today", "weather forecast", "weather update", 
        "what is the climate like", "do I need an umbrella", "weather in London"
    ],
    INTENT_EMAIL: [
        "send an email", "email subject Hello", "write an email", 
        "send mail", "compose an email", "email to John"
    ],
    INTENT_REMINDER: [
        "remind me to call John", "set a reminder", "alert me", "timer for", 
        "remember to clean the room", "remind me in 15 minutes"
    ],
    INTENT_GOOGLE: [
        "search google for", "google search", "search for", 
        "look up on google", "google it"
    ],
    INTENT_WIKI: [
        "search wikipedia for", "who is on wikipedia", "wikipedia search", 
        "lookup on wikipedia", "wikipedia"
    ],
    INTENT_HELP: [
        "what can you do", "help", "show commands", "capabilities", "help me"
    ],
    INTENT_KNOWLEDGE: [
        "why is the sky blue", "capital of France", "how does photosynthesis work", 
        "tell me about space", "what is the distance to the moon"
    ]
}

class IntentClassifier:
    """Classifies user queries into intents and extracts relevant entities."""

    def __init__(self):
        self.model = None
        self.template_embeddings = {}
        self.is_semantic_loaded = False
        
        # Download NLTK datasets required for fallback processing
        threading.Thread(target=self._setup_nltk, daemon=True).start()
        # Asynchronously load SentenceTransformers
        threading.Thread(target=self._load_semantic_model, daemon=True).start()

    def _setup_nltk(self):
        """Pre-downloads NLTK resources cleanly."""
        try:
            nltk.download("punkt", quiet=True)
            nltk.download("stopwords", quiet=True)
        except Exception as e:
            logger.error(f"NLTK setup failed: {e}")

    def _load_semantic_model(self):
        """Asynchronously downloads/loads the SentenceTransformer model."""
        try:
            from sentence_transformers import SentenceTransformer
            logger.info("Loading SentenceTransformer ('all-MiniLM-L6-v2')...")
            self.model = SentenceTransformer("all-MiniLM-L6-v2")
            
            # Pre-compute template embeddings
            for intent, templates in INTENT_TEMPLATES.items():
                self.template_embeddings[intent] = self.model.encode(templates)
                
            self.is_semantic_loaded = True
            logger.info("SentenceTransformer model loaded. Semantic intent classification activated.")
        except Exception as e:
            logger.warning(f"Could not load SentenceTransformer: {e}. Falling back to token overlap classification.")
            self.is_semantic_loaded = False

    def classify(self, text: str) -> Tuple[str, float]:
        """Classifies input text and returns the best matching intent and confidence score."""
        query = text.strip().lower()
        if not query:
            return INTENT_HELP, 1.0

        # 1. Exact match on custom commands (highest priority)
        custom_command = db.get_custom_command(query)
        if custom_command:
            return "custom_command", 1.0

        # 2. Semantic vector matching if loaded
        if self.is_semantic_loaded and self.model:
            try:
                query_emb = self.model.encode([query])[0]
                best_intent = INTENT_KNOWLEDGE
                max_score = 0.0

                for intent, embeddings in self.template_embeddings.items():
                    # Cosine similarity: (A . B) / (||A|| ||B||)
                    dot_product = np.dot(embeddings, query_emb)
                    norms = np.linalg.norm(embeddings, axis=1) * np.linalg.norm(query_emb)
                    similarities = dot_product / norms
                    score = float(np.max(similarities))
                    
                    if score > max_score:
                        max_score = score
                        best_intent = intent
                
                # Apply confidence threshold
                if max_score > 0.45:
                    return best_intent, max_score
            except Exception as e:
                logger.error(f"Semantic classification error: {e}")

        # 3. Fallback token-overlap classification
        return self._fallback_classify(query)

    def _fallback_classify(self, query: str) -> Tuple[str, float]:
        """Performs token-overlap classification as a backup."""
        # Clean query tokens
        tokens = set(re.findall(r"\w+", query))
        best_intent = INTENT_KNOWLEDGE
        max_score = 0.0

        for intent, templates in INTENT_TEMPLATES.items():
            for template in templates:
                template_tokens = set(re.findall(r"\w+", template))
                intersection = tokens.intersection(template_tokens)
                if not template_tokens:
                    continue
                # Jaccard index
                score = len(intersection) / len(tokens.union(template_tokens))
                
                # Boost specific word matches
                if intent == INTENT_WEATHER and any(w in tokens for w in ["weather", "temperature", "freezing", "hot", "rain", "rainy", "umbrella", "sunny", "snow", "storm", "cloudy", "windy", "forecast"]):
                    score += 0.25
                elif intent == INTENT_REMINDER and any(w in tokens for w in ["remind", "reminder", "timer", "alert"]):
                    score += 0.25
                elif intent == INTENT_EMAIL and any(w in tokens for w in ["email", "mail", "send"]):
                    score += 0.25
                elif intent == INTENT_TIME and any(w in tokens for w in ["time", "clock"]):
                    score += 0.25
                elif intent == INTENT_DATE and any(w in tokens for w in ["date", "day", "today"]):
                    score += 0.25

                if score > max_score:
                    max_score = score
                    best_intent = intent

        # Threshold check
        if max_score > 0.15:
            return best_intent, min(1.0, max_score)
            
        return INTENT_KNOWLEDGE, 0.3  # Fallback to KB query

    # --- Entity Extractors ---
    
    def extract_reminder_entities(self, text: str) -> Dict[str, Any]:
        """Extracts timer duration (in seconds) and text from reminder query.
        
        Example: "remind me in 15 minutes to call John"
        -> {"seconds": 900, "text": "call John"}
        """
        # Look for numbers and time units
        # Supported units: seconds, minutes, hours
        pattern = re.compile(
            r"(?:in|after)\s+(\d+)\s*(second|seconds|sec|secs|minute|minutes|min|mins|hour|hours|hr|hrs)", 
            re.IGNORECASE
        )
        match = pattern.search(text)
        
        seconds = 0
        if match:
            value = int(match.group(1))
            unit = match.group(2).lower()
            
            if "sec" in unit:
                seconds = value
            elif "min" in unit:
                seconds = value * 60
            elif "hour" in unit or "hr" in unit:
                seconds = value * 3600
        
        # Extract reminder message
        # Strip the trigger prefix (e.g. "remind me to...", "remind me in 15 mins to...")
        clean_text = text
        
        # Remove "remind me in X minutes to"
        clean_text = re.sub(r"remind\s+me\s+(?:in|after)\s+\d+\s*\w+\s+to\s+", "", clean_text, flags=re.IGNORECASE)
        # Remove "remind me to"
        clean_text = re.sub(r"remind\s+me\s+to\s+", "", clean_text, flags=re.IGNORECASE)
        # Remove "set a reminder to"
        clean_text = re.sub(r"set\s+a\s+reminder\s+to\s+", "", clean_text, flags=re.IGNORECASE)
        # Remove "remind me about"
        clean_text = re.sub(r"remind\s+me\s+about\s+", "", clean_text, flags=re.IGNORECASE)
        
        # If no time match but text has e.g. "timer for 10 mins"
        if not seconds:
            timer_match = re.search(r"timer\s+for\s+(\d+)\s*(second|seconds|sec|secs|minute|minutes|min|mins|hour|hours|hr|hrs)", text, re.IGNORECASE)
            if timer_match:
                value = int(timer_match.group(1))
                unit = timer_match.group(2).lower()
                if "sec" in unit: seconds = value
                elif "min" in unit: seconds = value * 60
                elif "hour" in unit or "hr" in unit: seconds = value * 3600
                clean_text = re.sub(r"timer\s+for\s+\d+\s*\w+", "", clean_text, flags=re.IGNORECASE).strip()

        # Clean trailing/leading spaces
        clean_text = clean_text.strip()
        
        return {
            "seconds": seconds or 60, # Fallback to 1 minute
            "text": clean_text or "Reminder Alert"
        }

    def extract_weather_location(self, text: str) -> Optional[str]:
        """Extracts location for weather queries.
        
        Example: "what is the weather in New York" -> "New York"
        """
        match = re.search(r"(?:in|at|for)\s+([a-zA-Z\s,]+)$", text, re.IGNORECASE)
        if match:
            # Filter out generic stop words
            loc = match.group(1).strip()
            if loc.lower() not in ["london", "new york", "tokyo", "paris"] and len(loc.split()) > 3:
                return None
            return loc
        return None

    def extract_search_query(self, text: str, intent: str) -> str:
        """Extracts the core query string from search requests."""
        query = text
        if intent == INTENT_GOOGLE:
            # Strip "search google for", "google search", "search for"
            query = re.sub(r"^google\s+search\s+for\s+", "", query, flags=re.IGNORECASE)
            query = re.sub(r"^search\s+google\s+for\s+", "", query, flags=re.IGNORECASE)
            query = re.sub(r"^search\s+for\s+", "", query, flags=re.IGNORECASE)
            query = re.sub(r"^google\s+", "", query, flags=re.IGNORECASE)
        elif intent == INTENT_WIKI:
            query = re.sub(r"^wikipedia\s+search\s+for\s+", "", query, flags=re.IGNORECASE)
            query = re.sub(r"^search\s+wikipedia\s+for\s+", "", query, flags=re.IGNORECASE)
            query = re.sub(r"^wikipedia\s+", "", query, flags=re.IGNORECASE)
            query = re.sub(r"\s+on\s+wikipedia$", "", query, flags=re.IGNORECASE)
        return query.strip()

    def extract_email_entities(self, text: str) -> Dict[str, str]:
        """Extracts recipient name, subject, and body from email request."""
        # Simple extraction helper
        recipient = ""
        subject = "Aurora AI Notification"
        body = ""
        
        # Recipient search "to [Name]"
        recip_match = re.search(r"to\s+([a-zA-Z0-9\._\-]+@[a-zA-Z0-9\._\-]+\.[a-zA-Z]{2,}|[a-zA-Z]+)", text, re.IGNORECASE)
        if recip_match:
            recipient = recip_match.group(1).strip()
            
        # Subject search "subject [Text]"
        sub_match = re.search(r"subject\s+([^about|body]+)", text, re.IGNORECASE)
        if sub_match:
            subject = sub_match.group(1).strip()
            
        # Body search "body/message [Text]"
        body_match = re.search(r"(?:body|message|saying)\s+(.*)$", text, re.IGNORECASE)
        if body_match:
            body = body_match.group(1).strip()
            
        return {
            "recipient": recipient,
            "subject": subject,
            "body": body
        }

# Global Intent Classifier Instance
intent_classifier = IntentClassifier()
