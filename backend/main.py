from fastapi import FastAPI, Depends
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
from access_service import authorize_domain


app = FastAPI(title="IPMCS API")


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

app.include_router(auth_router)
