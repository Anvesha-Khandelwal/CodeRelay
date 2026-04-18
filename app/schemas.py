from typing import Optional, Literal
from pydantic import BaseModel

RoleType = Literal["victim", "responder"]
EmergencyType = Literal["medical", "fire", "water", "other"]
EmergencyStatus = Literal["pending", "accepted", "assigned", "on_the_way", "resolved"]

class LoginIn(BaseModel):
    name: str
    role: RoleType

class UserOut(BaseModel):
    id: int
    name: str
    role: str

    class Config:
        from_attributes = True

class EmergencyCreate(BaseModel):
    victim_id: int
    type: EmergencyType
    note: Optional[str] = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    share_live_location: bool = False

class EmergencyStatusUpdate(BaseModel):
    responder_id: int
    status: EmergencyStatus
    note: Optional[str] = ""

class SupportUnitCreate(BaseModel):
    name: str
    unit_type: str

class AlertOut(BaseModel):
    id: int
    emergency_id: Optional[int]
    alert_type: str
    message: str
    target_role: str

    class Config:
        from_attributes = True