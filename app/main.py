import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from .db import Base, engine, get_db, SessionLocal
from .models import User, Emergency, SupportUnit, Alert
from .schemas import LoginIn, EmergencyCreate, EmergencyStatusUpdate, SupportUnitCreate
from .seed import seed_support_units
from .services import create_alert, log_status, check_low_units, overdue_emergencies
from .websocket_manager import manager

MAPBOX_ACCESS_TOKEN = os.getenv("MAPBOX_ACCESS_TOKEN", "")

async def overdue_loop():
    while True:
        db = SessionLocal()
        try:
            alerts = overdue_emergencies(db)
            for alert in alerts:
                await manager.send_to_role("responder", {
                    "event": "alert",
                    "data": {
                        "id": alert.id,
                        "type": alert.alert_type,
                        "message": alert.message,
                        "emergency_id": alert.emergency_id
                    }
                })
        finally:
            db.close()
        await asyncio.sleep(30)

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_support_units(db)
    finally:
        db.close()
    task = asyncio.create_task(overdue_loop())
    yield
    task.cancel()

app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def root():
    return FileResponse("static/index.html")

@app.get("/api/config")
def get_config():
    return {"mapboxToken": MAPBOX_ACCESS_TOKEN}

@app.post("/api/login")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.name == payload.name, User.role == payload.role).first()
    if not user:
        user = User(name=payload.name, role=payload.role)
        db.add(user)
        db.commit()
        db.refresh(user)
    return {"id": user.id, "name": user.name, "role": user.role}

@app.post("/api/emergencies")
async def create_emergency(payload: EmergencyCreate, db: Session = Depends(get_db)):
    emergency = Emergency(**payload.model_dump(), status="pending")
    db.add(emergency)
    db.commit()
    db.refresh(emergency)

    create_alert(
        db,
        "new_emergency",
        f"New {emergency.type} emergency reported",
        "responder",
        emergency.id
    )
    log_status(db, emergency.id, "pending", emergency.victim_id, emergency.note or "")

    await manager.send_to_role("responder", {
        "event": "new_emergency",
        "data": {
            "id": emergency.id,
            "type": emergency.type,
            "note": emergency.note,
            "status": emergency.status,
            "latitude": emergency.latitude,
            "longitude": emergency.longitude
        }
    })

    return emergency.__dict__

@app.get("/api/emergencies")
def list_emergencies(role: str, user_id: int, db: Session = Depends(get_db)):
    if role == "victim":
        rows = db.query(Emergency).filter(Emergency.victim_id == user_id).order_by(Emergency.id.desc()).all()
    else:
        rows = db.query(Emergency).order_by(Emergency.id.desc()).all()
    return rows

@app.patch("/api/emergencies/{emergency_id}/status")
async def update_status(emergency_id: int, payload: EmergencyStatusUpdate, db: Session = Depends(get_db)):
    emergency = db.query(Emergency).filter(Emergency.id == emergency_id).first()
    if not emergency:
        raise HTTPException(status_code=404, detail="Emergency not found")

    emergency.status = payload.status
    if payload.status in ["accepted", "assigned", "on_the_way", "resolved"]:
        emergency.assigned_responder_id = payload.responder_id
    db.commit()
    db.refresh(emergency)

    log_status(db, emergency.id, payload.status, payload.responder_id, payload.note or "")
    create_alert(
        db,
        "status_update",
        f"Emergency #{emergency.id} updated to {payload.status}",
        "victim",
        emergency.id
    )

    await manager.send_to_user("victim", emergency.victim_id, {
        "event": "status_update",
        "data": {"emergency_id": emergency.id, "status": emergency.status}
    })
    await manager.send_to_role("responder", {
        "event": "queue_update",
        "data": {"emergency_id": emergency.id, "status": emergency.status}
    })

    return emergency.__dict__

@app.get("/api/support-units")
def list_support_units(db: Session = Depends(get_db)):
    return db.query(SupportUnit).order_by(SupportUnit.id.desc()).all()

@app.post("/api/support-units")
async def add_support_unit(payload: SupportUnitCreate, db: Session = Depends(get_db)):
    unit = SupportUnit(name=payload.name, unit_type=payload.unit_type, is_available=True)
    db.add(unit)
    db.commit()
    db.refresh(unit)

    low_alert = check_low_units(db)
    if low_alert:
        await manager.send_to_role("responder", {
            "event": "low_units",
            "data": {"message": low_alert.message}
        })

    return unit.__dict__

@app.get("/api/alerts")
def list_alerts(role: str, db: Session = Depends(get_db)):
    return db.query(Alert).filter((Alert.target_role == role) | (Alert.target_role == "all")).order_by(Alert.id.desc()).all()

@app.websocket("/ws/{role}/{user_id}")
async def websocket_endpoint(websocket: WebSocket, role: str, user_id: int):
    await manager.connect(role, user_id, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            if data.get("event") == "location_update":
                await manager.send_to_role("responder", {
                    "event": "location_update",
                    "data": data.get("data", {})
                })
    except WebSocketDisconnect:
        manager.disconnect(role, user_id, websocket)