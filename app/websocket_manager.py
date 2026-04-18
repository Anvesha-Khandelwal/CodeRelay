from collections import defaultdict
from fastapi import WebSocket

class ConnectionManager:
    def __init__(self):
        self.connections = defaultdict(list)

    async def connect(self, role: str, user_id: int, websocket: WebSocket):
        await websocket.accept()
        self.connections[(role, user_id)].append(websocket)
        self.connections[(role, 0)].append(websocket)

    def disconnect(self, role: str, user_id: int, websocket: WebSocket):
        for key in [(role, user_id), (role, 0)]:
            if websocket in self.connections[key]:
                self.connections[key].remove(websocket)

    async def send_to_user(self, role: str, user_id: int, message: dict):
        for ws in list(self.connections.get((role, user_id), [])):
            await ws.send_json(message)

    async def send_to_role(self, role: str, message: dict):
        for ws in list(self.connections.get((role, 0), [])):
            await ws.send_json(message)

manager = ConnectionManager()