from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Alert, Emergency, StatusLog, SupportUnit

def create_alert(db: Session, alert_type: str, message: str, target_role: str, emergency_id=None):
    alert = Alert(
        emergency_id=emergency_id,
        alert_type=alert_type,
        message=message,
        target_role=target_role,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert

def log_status(db: Session, emergency_id: int, status: str, changed_by_user_id: int, note: str = ""):
    row = StatusLog(
        emergency_id=emergency_id,
        status=status,
        changed_by_user_id=changed_by_user_id,
        note=note,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row

def check_low_units(db: Session):
    available = db.query(SupportUnit).filter(SupportUnit.is_available == True).count()
    if available < 3:
        return create_alert(
            db,
            "low_units",
            f"Warning: only {available} support units available",
            "responder",
        )
    return None

def overdue_emergencies(db: Session):
    threshold = datetime.now(timezone.utc) - timedelta(minutes=5)
    emergencies = db.query(Emergency).filter(
        Emergency.status == "pending",
        Emergency.created_at < threshold
    ).all()
    created = []
    for e in emergencies:
        already = db.query(Alert).filter(
            Alert.emergency_id == e.id,
            Alert.alert_type == "overdue"
        ).first()
        if not already:
            created.append(
                create_alert(db, "overdue", f"Emergency #{e.id} is overdue", "responder", e.id)
            )
    return created