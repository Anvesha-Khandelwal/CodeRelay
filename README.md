# Emergency Response MVP

## Run

1. Create PostgreSQL database: `emergency_mvp`
2. Copy `.env.example` to `.env`
3. Install deps:
   ```bash
   pip install -r requirements.txt
   ```
4. Start:
   ```bash
   uvicorn app.main:app --reload
   ```
5. Open:
   `http://127.0.0.1:8000`

## Notes

- Login is intentionally simple: name + role only.
- WebSocket path:
  `/ws/{role}/{user_id}`
- Mapbox token is required for maps.
- Overdue alerts are checked every 30 seconds.