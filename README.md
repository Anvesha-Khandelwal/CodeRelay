# Emergency Response MVP

## Run

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. In `app/main.py`, replace:
   ```python
   MAPBOX_ACCESS_TOKEN = "YOUR_MAPBOX_ACCESS_TOKEN"
   ```
   with your real Mapbox token.

3. Start the app:
   ```bash
   python -m uvicorn app.main:app --reload
   ```

4. Open:
   ```text
   http://127.0.0.1:8000
   ```

## Notes

- No `.env` file is needed.
- No PostgreSQL is needed.
- SQLite will create a local `emergency.db` file automatically.
- Login is intentionally simple: name + role only.
- WebSocket endpoint:
  `/ws/{role}/{user_id}`
- Maps need a valid Mapbox token.