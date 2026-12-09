from fastapi import APIRouter, HTTPException, Request
from app.services.guardian_live import inspect

router=APIRouter(prefix="/reports",tags=["guardian-live"])

@router.get("/current-health")
def current_health(request:Request):
    if request.headers.get("x-forwarded-proto")!="https":
        raise HTTPException(403,"Private HTTPS required")
    try:
        return inspect()
    except Exception:
        raise HTTPException(503,"Live replication inspection unavailable; check monitoring database connectivity and privileges")

@router.get("/intelligent-metrics")
def intelligent_metrics(request: Request):
    if getattr(request.state, "actor_role", None) != "admin" or request.headers.get("x-forwarded-proto") != "https":
        raise HTTPException(403, "Private administrator access required")
    from app.core.database import SessionLocal
    from app.services.intelligent_history import history
    try:
        with SessionLocal() as db:
            return history(db)
    except Exception:
        raise HTTPException(503, "Intelligent metrics unavailable")

@router.get("/intelligent-trends")
def intelligent_trends(request:Request, channel:str):
    if getattr(request.state,"actor_role",None)!="admin" or request.headers.get("x-forwarded-proto")!="https":
        raise HTTPException(403,"Private administrator access required")
    if len(channel)>64:
        raise HTTPException(422,"Invalid channel")
    from app.core.database import SessionLocal
    from app.services.intelligent_trends import series
    try:
        with SessionLocal() as db:
            return {"channel":channel,"points":series(db,channel)}
    except Exception:
        raise HTTPException(503,"Historical series unavailable")
