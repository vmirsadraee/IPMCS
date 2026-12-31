from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from database import Base, engine, get_db  # re-export for dependency overrides

from project_routes import router as project_router
from task_routes import router as task_router
from readiness_routes import router as readiness_router
from execution_routes import router as execution_router
from baseline_routes import router as baseline_router
from resource_routes import router as resource_router
from cost_budget_routes import router as cost_budget_router
from auth_routes import router as auth_router, ALLOWED_ORIGINS
from registration_routes import router as registration_router, require_registration
from google_routes import router as google_router, require_google
from demo_routes import router as demo_router
from access_service import authorize_domain
from user_admin_routes import router as user_admin_router
from report_routes import router as report_router


app = FastAPI(title="IPMCS API")


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request: Request, exc: RequestValidationError):
    # Invalid account payloads can contain passwords even in missing-field errors.
    # Return useful field/type messages but never echo submitted values.
    issues = [{"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
              for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": issues})



@app.middleware("http")
async def no_cache_project_data(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# =========================================
# CORS
# =========================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# =========================================
# Database
# =========================================

Base.metadata.create_all(bind=engine)


# =========================================
# Root
# =========================================

@app.get("/")
def root():
    return {
        "message": "IPMCS Backend is running",
        "status": "ok",
    }


# =========================================
# Health
# =========================================

@app.get("/api/health")
def health():
    return {
        "status": "healthy",
    }


app.include_router(project_router, dependencies=[Depends(authorize_domain)])
app.include_router(task_router, dependencies=[Depends(authorize_domain)])
app.include_router(readiness_router, dependencies=[Depends(authorize_domain)])
app.include_router(execution_router, dependencies=[Depends(authorize_domain)])

app.include_router(baseline_router, dependencies=[Depends(authorize_domain)])
app.include_router(resource_router, dependencies=[Depends(authorize_domain)])
app.include_router(cost_budget_router, dependencies=[Depends(authorize_domain)])
app.include_router(report_router, dependencies=[Depends(authorize_domain)])

@app.get("/api/auth/options")
def auth_options():
    # Public, non-sensitive capability discovery. Configuration validation is
    # shared with the actual enrollment routes; no secrets or user data are returned.
    def configured(check):
        try:
            check()
            return True
        except HTTPException:
            return False
    return {
        "email_registration": configured(require_registration),
        "google_signin": configured(require_google),
    }


app.include_router(auth_router)
app.include_router(registration_router)
app.include_router(google_router)
app.include_router(demo_router)

app.include_router(user_admin_router)
