from app.schemas import IncidentCreate
from app.seed.data import DEMO_INCIDENTS
from app.services.incidents import create_incident

PM_SUCCESS = dict(actual_root_cause_key="db_connection_pool_exhaustion",
                  actual_root_cause="Database connection pool exhaustion",
                  actual_resolution="Increased pool size within approved limits", action_key="increase_db_pool",
                  success=True, recovery_time_minutes=12, feedback="confirmed", submitted_by="alice.sre")


def make_incident(db, scenario="payment_api_degradation", **overrides):
    data = {**DEMO_INCIDENTS[scenario], **overrides}
    inc = create_incident(db, IncidentCreate(**data))
    db.flush()
    return inc


def recs_by_id(report_recs):
    return {r["recommendation_id"]: r for r in report_recs}
