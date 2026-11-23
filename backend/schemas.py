from datetime import datetime, date
from pydantic import BaseModel


class EntityOut(BaseModel):
    id: int
    norad_id: int
    name: str
    object_type: str
    country: str | None
    launch_date: date | None
    first_seen: datetime
    last_seen: datetime
    ops_status_code: str | None = None
    satcat_object_type: str | None = None
    decay_date: date | None = None


class LivePositionOut(BaseModel):
    entity_id: int
    norad_id: int
    name: str
    object_type: str
    latitude: float
    longitude: float
    altitude_km: float
    eci_x_km: float
    eci_y_km: float
    eci_z_km: float
    computed_at: datetime
    description: str | None = None


class TleHistoryPointOut(BaseModel):
    epoch: datetime
    inclination_deg: float | None
    eccentricity: float | None
    apogee_km: float | None
    perigee_km: float | None
    mean_motion_rev_per_day: float | None


class AlertOut(BaseModel):
    id: int
    entity_id: int
    related_entity_id: int | None
    rule: str
    trigger_value: float | None
    threshold_value: float | None
    detail: dict
    created_at: datetime
    status: str


class CaseOut(BaseModel):
    id: int
    title: str
    status: str
    created_by: str
    created_at: datetime
    updated_at: datetime
    notes: str | None


class CaseCreate(BaseModel):
    title: str
    notes: str | None = None
    alert_ids: list[int] = []


class CaseUpdate(BaseModel):
    status: str | None = None
    notes: str | None = None
