import requests
import logging
import urllib.parse
from typing import Dict, Any, Tuple, List, Optional
from app.config.settings import settings
from app.database.db_manager import db
from app.assistant.search import search_manager

logger = logging.getLogger("aurora.knowledge")

# Default Local Q&A entries
LOCAL_QA = [
    {
        "question": "what is your name",
        "answer": "I am Aurora, your premium voice AI assistant. You can wake me by saying Hey Aurora."
    },
    {
        "question": "who are you",
        "answer": "I am Aurora, your premium voice AI assistant. You can wake me by saying Hey Aurora."
    },
    {
        "question": "who is aurora",
        "answer": "I am Aurora, your premium voice AI assistant. You can wake me by saying Hey Aurora."
    },
    {
        "question": "who created you",
        "answer": "I was created by a senior AI engineering team as a premium desktop assistant, combining python backend logic with a glassmorphic user interface."
    },
    {
        "question": "what can you do",
        "answer": "I can set reminders, check the weather, send SMTP emails, search Google and Wikipedia, run custom commands, and answer general questions."
    },
    {
        "question": "what is your design",
        "answer": "My design is inspired by Arc Browser, ChatGPT Desktop, and Apple macOS, utilizing glassmorphism, smooth animations, and a centered dashboard."
    },
    {
        "question": "hello aurora",
        "answer": "Hello! Nice to see you. How can I help today?"
    }
]

class KnowledgeManager:
    """Orchestrates queries through Local Q&A, DuckDuckGo, and LLM fallbacks."""

    def __init__(self, intent_classifier=None):
        self.intent_classifier = intent_classifier
        self.faiss_index = None
        self.kb_answers = []
        self._init_local_kb()

    def _init_local_kb(self):
        """Prepares local knowledge indexes. Uses FAISS if available, else standard lists."""
        try:
            # We map QA questions
            self.kb_answers = LOCAL_QA
            
            # Check if FAISS and sentence_transformers are available to embed local QA
            import faiss
            from sentence_transformers import SentenceTransformer
            
            if self.intent_classifier and self.intent_classifier.is_semantic_loaded:
                model = self.intent_classifier.model
                questions = [qa["question"] for qa in self.kb_answers]
                embeddings = model.encode(questions)
                
                # Create FAISS Index
                dimension = embeddings.shape[1]
                self.faiss_index = faiss.IndexFlatL2(dimension)
                self.faiss_index.add(embeddings.astype("float32"))
                logger.info("Local knowledge base indexed with FAISS.")
        except Exception as e:
            logger.warning(f"Failed to initialize FAISS knowledge index: {e}. Falling back to list matching.")
            self.faiss_index = None

    def query(self, query: str, chat_history: List[Dict[str, Any]] = None) -> str:
        """Processes the query by searching local KB, DuckDuckGo, and LLM in sequence."""
        query_str = query.strip().lower()
        if not query_str:
            return "How can I help you today?"

        db.add_log("INFO", "knowledge", f"Answering query: '{query}'")

        # 1. Query Local KB
        local_answer = self._query_local_kb(query_str)
        if local_answer:
            db.add_log("INFO", "knowledge", "Answered from Local KB.")
            return local_answer

        # 2. Query DuckDuckGo Instant Answers
        ddg_answer = self._query_duckduckgo(query)
        if ddg_answer:
            db.add_log("INFO", "knowledge", "Answered from DuckDuckGo.")
            return ddg_answer

        # 3. Fallback to LLM if configured
        if settings.AI_PROVIDER != "none":
            llm_answer = self._query_llm(query, chat_history)
            if llm_answer:
                db.add_log("INFO", "knowledge", "Answered from LLM Fallback.")
                return llm_answer

        # 4. Final Fallback: Google search trigger
        db.add_log("INFO", "knowledge", "No direct answer found. Triggering Google search fallback.")
        search_manager.google_search(query)
        return f"I couldn't find a direct answer, so I've opened a Google search for '{query}' in your browser."

    def _query_local_kb(self, query: str) -> Optional[str]:
        """Tries to answer from local QA list using exact or token matching."""
        if not self.kb_answers:
            return None

        # Clean query punctuation
        q_clean = query.strip().lower().replace("?", "").replace(".", "").replace("!", "").strip()
        
        # 1. Exact matches (ignoring punctuation)
        for qa in self.kb_answers:
            qa_clean = qa["question"].strip().lower().replace("?", "").replace(".", "").replace("!", "").strip()
            if q_clean == qa_clean:
                return qa["answer"]
                
        # 2. Rule-based identity query routing
        if any(w in q_clean for w in ["who are you", "what is your name", "whats your name", "who is aurora"]):
            return next((qa["answer"] for qa in self.kb_answers if "name" in qa["question"] or "who are you" in qa["question"]), None)
            
        if any(w in q_clean for w in ["who created you", "who made you", "who is your creator"]):
            return next((qa["answer"] for qa in self.kb_answers if "created" in qa["question"]), None)
            
        if any(w in q_clean for w in ["what can you do", "what are your capabilities", "your features"]):
            return next((qa["answer"] for qa in self.kb_answers if "do" in qa["question"]), None)

        if any(w in q_clean for w in ["what is your design", "how were you designed"]):
            return next((qa["answer"] for qa in self.kb_answers if "design" in qa["question"]), None)
            
        return None

    def _query_duckduckgo(self, query: str) -> Optional[str]:
        """Queries the DuckDuckGo Instant Answer API."""
        encoded_query = urllib.parse.quote_plus(query)
        url = f"https://api.duckduckgo.com/?q={encoded_query}&format=json&no_html=1&skip_disambig=1"
        
        try:
            response = requests.get(url, timeout=4)
            response.raise_for_status()
            data = response.json()
            
            # Extract Abstract text
            abstract = data.get("AbstractText", "")
            if abstract:
                return abstract
                
            # Fallback to Answer (for calculator / instant definitions)
            answer = data.get("Answer", "")
            if answer:
                return answer
        except Exception as e:
            logger.warning(f"DuckDuckGo search error: {e}")
            
        return None

    def _query_llm(self, query: str, chat_history: List[Dict[str, Any]] = None) -> Optional[str]:
        """Calls the configured LLM API (Gemini, Ollama, or OpenAI-compatible endpoint)."""
        provider = settings.AI_PROVIDER
        api_url = settings.AI_API_URL
        api_key = settings.AI_API_KEY
        model = settings.AI_MODEL

        # Auto-detect if key is a Gemini API Key (starts with "AIzaSy" or "AQ")
        if api_key and (api_key.startswith("AIza") or api_key.startswith("AQ")):
            provider = "gemini"

        # --- Google Gemini Integration ---
        if provider == "gemini":
            if not api_key:
                logger.warning("Gemini API Key is missing. Bypassing LLM query.")
                return None
                
            contents = []
            if chat_history:
                for turn in chat_history[-6:]:
                    contents.append({
                        "role": "user" if turn["role"] == "user" else "model",
                        "parts": [{"text": turn["message"]}]
                    })
            contents.append({
                "role": "user",
                "parts": [{"text": query}]
            })
            
            payload = {
                "contents": contents,
                "systemInstruction": {
                    "parts": [{"text": (
                        "You are Aurora AI, a premium, helpful, and concise Voice AI Assistant. "
                        "Keep your responses friendly, conversation-oriented, and relatively brief (2-4 sentences) "
                        "since your output will be read aloud to the user."
                    )}]
                },
                "generationConfig": {
                    "temperature": 0.7,
                    "maxOutputTokens": 150
                }
            }
            
            try:
                gemini_model = model or "gemini-1.5-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={api_key}"
                response = requests.post(url, json=payload, timeout=12)
                response.raise_for_status()
                data = response.json()
                
                reply = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                return reply
            except Exception as e:
                logger.error(f"Gemini API error: {e}")
                return None

        # --- Ollama / OpenAI Integration ---
        # Set default local uvicorn/ollama URLs if blank
        if provider == "ollama" and not api_url:
            api_url = "http://localhost:11434/v1"
        elif provider == "openai" and not api_url:
            api_url = "https://api.openai.com/v1"

        if not api_url:
            logger.warning("LLM API URL is missing. Bypassing LLM query.")
            return None

        # Build messages payload (System + History + User query)
        messages = [
            {
                "role": "system",
                "content": (
                    "You are Aurora AI, a premium, helpful, and concise Voice AI Assistant. "
                    "Keep your responses friendly, conversation-oriented, and relatively brief (2-4 sentences) "
                    "since your output will be read aloud to the user."
                )
            }
        ]

        # Add history if provided
        if chat_history:
            for turn in chat_history[-6:]:  # limit to last 3 turns
                messages.append({
                    "role": "user" if turn["role"] == "user" else "assistant",
                    "content": turn["message"]
                })

        # Add current query
        messages.append({
            "role": "user",
            "content": query
        })

        headers = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload = {
            "model": model or ("llama3" if provider == "ollama" else "gpt-3.5-turbo"),
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 150
        }

        try:
            endpoint = f"{api_url.rstrip('/')}/chat/completions"
            response = requests.post(endpoint, json=payload, headers=headers, timeout=12)
            response.raise_for_status()
            
            completion = response.json()
            reply = completion["choices"][0]["message"]["content"].strip()
            return reply
        except Exception as e:
            logger.error(f"LLM Fallback error: {e}")
            return None

# Global Knowledge Manager Instance
# Will be initialized in main after intents classifier loads.
knowledge_manager = KnowledgeManager()
