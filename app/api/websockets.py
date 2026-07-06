import json
import logging
from fastapi import WebSocket, WebSocketDisconnect
from typing import List, Dict, Any, Callable, Optional

logger = logging.getLogger("aurora.websocket")

class ConnectionManager:
    """Manages active WebSockets and handles message broadcasting."""

    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self.command_processor: Optional[Callable[[str], None]] = None
        self.active_listen_trigger: Optional[Callable[[], None]] = None
        self.stop_speak_trigger: Optional[Callable[[], None]] = None

    def register_triggers(
        self,
        command_processor: Callable[[str], None],
        active_listen_trigger: Callable[[], None],
        stop_speak_trigger: Callable[[], None]
    ):
        """Registers system trigger handlers called by client requests."""
        self.command_processor = command_processor
        self.active_listen_trigger = active_listen_trigger
        self.stop_speak_trigger = stop_speak_trigger

    async def connect(self, websocket: WebSocket):
        """Accepts a new WebSocket connection."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info("New WebSocket client connected.")
        
        # Send initial idle state
        await self.send_personal_message({
            "event": "state_change",
            "state": "idle"
        }, websocket)

    def disconnect(self, websocket: WebSocket):
        """Disconnects a WebSocket client."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            logger.info("WebSocket client disconnected.")

    async def send_personal_message(self, message: Dict[str, Any], websocket: WebSocket):
        """Sends a JSON message to a single WebSocket client."""
        try:
            await websocket.send_json(message)
        except Exception as e:
            logger.error(f"Error sending message to client: {e}")

    async def broadcast(self, message: Dict[str, Any]):
        """Broadcasts a JSON message to all connected clients."""
        if not self.active_connections:
            return
            
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)
                
        for connection in disconnected:
            self.disconnect(connection)

    # --- Sync Bridge for non-async modules (TTS thread / speech threads) ---
    def broadcast_sync(self, message: Dict[str, Any]):
        """Helper to broadcast from synchronous threads safely.
        
        Uses the running async loop or schedules via asyncio.run_coroutine_threadsafe.
        """
        import asyncio
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.run_coroutine_threadsafe(self.broadcast(message), loop)
            else:
                asyncio.run(self.broadcast(message))
        except Exception as e:
            # Fallback for threads that don't have a bound running loop
            try:
                from app.main import app_loop
                if app_loop and app_loop.is_running():
                    asyncio.run_coroutine_threadsafe(self.broadcast(message), app_loop)
            except Exception as ex:
                logger.error(f"Failed to sync-broadcast: {e} (Fallback failed: {ex})")

# Global WebSockets connection manager
manager = ConnectionManager()

async def websocket_endpoint(websocket: WebSocket):
    """WebSocket route handler."""
    await manager.connect(websocket)
    try:
        while True:
            # Wait for incoming client data
            data = await websocket.receive_text()
            try:
                message = json.loads(data)
                action = message.get("action")
                
                if action == "listen":
                    logger.info("Client clicked microphone: triggering active voice listening.")
                    if manager.active_listen_trigger:
                        manager.active_listen_trigger()
                        
                elif action == "stop_speak":
                    logger.info("Client clicked stop speaking.")
                    if manager.stop_speak_trigger:
                        manager.stop_speak_trigger()
                        
                elif action == "text_command":
                    text = message.get("text", "").strip()
                    logger.info(f"Client sent text command: '{text}'")
                    if text and manager.command_processor:
                        # Process query in a background thread to prevent socket block
                        import threading
                        threading.Thread(target=manager.command_processor, args=(text,), daemon=True).start()
                        
            except json.JSONDecodeError:
                logger.warning(f"Malformed WebSocket message received: {data}")
            except Exception as e:
                logger.error(f"Error handling WebSocket client data: {e}")
                
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket execution error: {e}")
        manager.disconnect(websocket)
