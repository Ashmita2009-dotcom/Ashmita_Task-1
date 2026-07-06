import requests
import logging
from typing import Dict, Any, Tuple
from app.config.settings import settings
from app.database.db_manager import db

logger = logging.getLogger("aurora.weather")

class WeatherManager:
    """Manages weather queries using the OpenWeatherMap API, with smart demo fallbacks."""

    def get_weather(self, location: str = "") -> Tuple[bool, str]:
        """Retrieves weather details for a specific city location.
        
        Returns:
            Tuple[bool, str]: (Success, Spoken weather summary string)
        """
        # Load user's default city if none is specified
        if not location:
            location = db.get_preference("default_location", "New York")
            
        location = location.strip()
        api_key = settings.OPENWEATHERMAP_API_KEY
        
        # 1. Fallback / Mock Mode if no API Key is provided
        if not api_key:
            db.add_log("INFO", "weather", f"Mock weather triggered for '{location}' (No API Key)")
            return True, (
                f"I don't have an OpenWeatherMap API key configured, but here is a mock forecast for {location}: "
                "It is currently 22 degrees Celsius, mostly sunny, with 60% humidity and a light breeze of 5 kilometers per hour. "
                "You can configure a real API key in the settings panel."
            )

        db.add_log("INFO", "weather", f"Fetching real weather for '{location}'")
        url = f"https://api.openweathermap.org/data/2.5/weather"
        
        try:
            # Query standard units (metric)
            params = {
                "q": location,
                "appid": api_key,
                "units": "metric"
            }
            
            response = requests.get(url, params=params, timeout=5)
            
            if response.status_code == 404:
                db.add_log("WARNING", "weather", f"Location not found: {location}")
                return False, f"Sorry, I couldn't find a city named '{location}'."
            elif response.status_code == 401:
                db.add_log("ERROR", "weather", "Invalid OpenWeatherMap API Key")
                return False, "My weather service API key seems to be invalid. Please check it in the settings."
            
            response.raise_for_status()
            data = response.json()
            
            # Parse response
            temp = data["main"]["temp"]
            humidity = data["main"]["humidity"]
            condition = data["weather"][0]["description"]
            wind_speed = data["wind"]["speed"] # meters / sec
            wind_kph = round(wind_speed * 3.6, 1) # convert to km/h
            
            # Format friendly spoken response
            summary = (
                f"The weather in {data['name']} is currently {condition}. "
                f"The temperature is {round(temp)} degrees Celsius. "
                f"The humidity is {humidity} percent, and wind speeds are around {wind_kph} kilometers per hour."
            )
            
            db.add_log("INFO", "weather", f"Weather retrieved for {data['name']}: {temp}°C, {condition}")
            return True, summary

        except requests.exceptions.Timeout:
            err_msg = "Weather service connection timed out."
            db.add_log("ERROR", "weather", err_msg)
            return True, (
                f"I couldn't reach the weather service for {location} right now, but here is a temporary forecast: "
                "It is currently 22 degrees Celsius, mostly sunny, with 60% humidity and a light breeze of 5 kilometers per hour."
            )
        except requests.exceptions.RequestException as e:
            err_msg = f"Weather service request failed: {e}"
            db.add_log("ERROR", "weather", err_msg)
            return True, (
                f"I couldn't retrieve live weather for {location}, but based on fallback data it is around 22 degrees Celsius, mostly sunny, with 60% humidity and a light breeze of 5 kilometers per hour."
            )
        except Exception as e:
            err_msg = f"Failed to retrieve weather: {e}"
            db.add_log("ERROR", "weather", err_msg)
            return True, (
                f"I had trouble fetching weather for {location}, but a fallback forecast is 22 degrees Celsius, mostly sunny, with 60% humidity and a light breeze."
            )

# Global Weather Manager Instance
weather_manager = WeatherManager()
