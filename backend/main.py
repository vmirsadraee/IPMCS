from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from database import Base, engine, get_db  # re-export for dependency overrides

from project_routes import router as project_router
from task_routes import router as task_router
from readiness_routes import router as readiness_router
from execution_routes import router as execution_router
from baseline_routes import router as baseline_router
from resource_routes import router as resource_router
from cost_budget_routes import router as cost_budget_router


app = FastAPI(title="IPMCS API")


# =========================================
# CORS
# =========================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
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


app.include_router(project_router)
app.include_router(task_router)
app.include_router(readiness_router)
app.include_router(execution_router)

app.include_router(baseline_router)
app.include_router(resource_router)
app.include_router(cost_budget_router)
