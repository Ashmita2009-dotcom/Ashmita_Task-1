import webbrowser
import requests
import logging
import urllib.parse
from typing import Tuple
from app.database.db_manager import db

logger = logging.getLogger("aurora.search")

class SearchManager:
    """Manages system web browser triggers and Wikipedia API scraping."""

    def google_search(self, query: str) -> str:
        """Launches the user's default web browser with a Google search query.
        
        Returns:
            str: Spoken confirmation message.
        """
        if not query:
            return "What would you like me to search for on Google?"
            
        encoded_query = urllib.parse.quote_plus(query)
        url = f"https://www.google.com/search?q={encoded_query}"
        
        db.add_log("INFO", "search", f"Google Search launched for: '{query}'")
        
        try:
            webbrowser.open(url)
            return f"Opening Google search for '{query}' in your browser."
        except Exception as e:
            logger.error(f"Failed to open web browser: {e}")
            return f"I couldn't open your web browser, but you can search for '{query}'."

    def wikipedia_search(self, topic: str) -> Tuple[bool, str]:
        """Queries the Wikipedia API to retrieve a brief text summary and open the page.
        
        Returns:
            Tuple[bool, str]: (Success, Spoken summary text / status message)
        """
        if not topic:
            return False, "What topic would you like me to look up on Wikipedia?"
            
        db.add_log("INFO", "search", f"Wikipedia Search triggered for: '{topic}'")
        
        # 1. Search for matching page titles
        search_url = "https://en.wikipedia.org/w/api.php"
        search_headers = {"User-Agent": "AuroraVoiceAssistant/1.0 (contact: vinojmuthu@example.com)"}
        search_params = {
            "action": "query",
            "list": "search",
            "srsearch": topic,
            "format": "json",
            "utf8": 1
        }
        
        try:
            search_response = requests.get(search_url, params=search_params, headers=search_headers, timeout=5)
            search_response.raise_for_status()
            search_results = search_response.json().get("query", {}).get("search", [])
            
            if not search_results:
                return False, f"I couldn't find any Wikipedia pages matching '{topic}'."
            
            # Use the best matching page title
            best_match_title = search_results[0]["title"]
            
            # 2. Retrieve intro summary of best match
            summary_params = {
                "action": "query",
                "prop": "extracts",
                "exintro": True,
                "explaintext": True,
                "exsentences": 3,  # limit to 3 sentences for short spoken reply
                "titles": best_match_title,
                "format": "json",
                "redirects": 1
            }
            
            summary_response = requests.get(search_url, params=summary_params, headers=search_headers, timeout=5)
            summary_response.raise_for_status()
            
            pages = summary_response.json().get("query", {}).get("pages", {})
            page_id = list(pages.keys())[0]
            
            if page_id == "-1":
                return False, f"I found a page named '{best_match_title}', but couldn't load its summary."
            
            summary_text = pages[page_id].get("extract", "").strip()
            
            if not summary_text:
                return False, f"The article '{best_match_title}' has no intro summary."
                
            # 3. Open the Wikipedia page in browser
            encoded_title = urllib.parse.quote(best_match_title)
            page_url = f"https://en.wikipedia.org/wiki/{encoded_title}"
            webbrowser.open(page_url)
            
            db.add_log("INFO", "search", f"Wikipedia summary retrieved for '{best_match_title}'")
            return True, f"According to Wikipedia: {summary_text}"

        except requests.exceptions.RequestException as e:
            logger.error(f"Wikipedia request error: {e}")
            # Fallback: just open the search page in the browser
            try:
                webbrowser.open(f"https://en.wikipedia.org/wiki/Special:Search?search={urllib.parse.quote(topic)}")
                return True, f"I couldn't reach the Wikipedia API, but I've opened the Wikipedia search page for '{topic}' in your browser."
            except:
                return False, "I couldn't connect to Wikipedia or open your browser. Please check your internet connection."
        except Exception as e:
            logger.error(f"Wikipedia search error: {e}")
            return False, "I encountered an error while searching Wikipedia."

# Global Search Manager Instance
search_manager = SearchManager()
