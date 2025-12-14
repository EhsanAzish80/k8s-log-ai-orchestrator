"""FastAPI application entrypoint."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import health, query

app = FastAPI(
    title="K8s Log AI Orchestrator",
    description="Natural language interface for Kubernetes log analysis",
    version="0.1.0",
)

# CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(health.router, tags=["health"])
app.include_router(query.router, prefix="/query", tags=["query"])


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "service": "k8s-log-ai-orchestrator",
        "status": "running",
        "docs": "/docs",
    }
