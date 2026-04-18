import asyncio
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

MAPBOX_ACCESS_TOKEN = "YOUR_MAPBOX_ACCESS_TOKEN"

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

    return {
        "id": emergency.id,
        "victim_id": emergency.victim_id,
        "type": emergency.type,
        "note": emergency.note,
        "status": emergency.status,
        "latitude": emergency.latitude,
        "longitude": emergency.longitude,
        "share_live_location": emergency.share_live_location,
    }

@app.get("/api/emergencies")
def list_emergencies(role: str, user_id: int, db: Session = Depends(get_db)):
    if role == "victim":
        rows = db.query(Emergency).filter(Emergency.victim_id == user_id).order_by(Emergency.id.desc()).all()
    else:
        rows = db.query(Emergency).order_by(Emergency.id.desc()).all()

    return [
        {
            "id": e.id,
            "victim_id": e.victim_id,
            "assigned_responder_id": e.assigned_responder_id,
            "type": e.type,
            "note": e.note,
            "status": e.status,
            "latitude": e.latitude,
            "longitude": e.longitude,
            "share_live_location": e.share_live_location,
        }
        for e in rows
    ]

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

    return {
        "id": emergency.id,
        "status": emergency.status,
        "assigned_responder_id": emergency.assigned_responder_id
    }

@app.get("/api/support-units")
def list_support_units(db: Session = Depends(get_db)):
    rows = db.query(SupportUnit).order_by(SupportUnit.id.desc()).all()
    return [
        {
            "id": u.id,
            "name": u.name,
            "unit_type": u.unit_type,
            "is_available": u.is_available
        }
        for u in rows
    ]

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

    return {
        "id": unit.id,
        "name": unit.name,
        "unit_type": unit.unit_type,
        "is_available": unit.is_available
    }

@app.get("/api/alerts")
def list_alerts(role: str, db: Session = Depends(get_db)):
    rows = db.query(Alert).filter((Alert.target_role == role) | (Alert.target_role == "all")).order_by(Alert.id.desc()).all()
    return [
        {
            "id": a.id,
            "emergency_id": a.emergency_id,
            "alert_type": a.alert_type,
            "message": a.message,
            "target_role": a.target_role
        }
        for a in rows
    ]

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