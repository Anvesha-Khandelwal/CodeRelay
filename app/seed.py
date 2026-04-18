from sqlalchemy.orm import Session
from .models import SupportUnit

def seed_support_units(db: Session):
    if db.query(SupportUnit).count() == 0:
        db.add_all([
            SupportUnit(name="Unit A", unit_type="Ambulance", is_available=True),
            SupportUnit(name="Unit B", unit_type="Fire Truck", is_available=True),
            SupportUnit(name="Unit C", unit_type="Water Rescue", is_available=True),
        ])
        db.commit()