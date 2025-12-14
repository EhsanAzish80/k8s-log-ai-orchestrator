"""Health check endpoints."""
from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
async def health_check():
    """Basic health check endpoint."""
    return {"status": "healthy"}


@router.get("/health/ready")
async def readiness_check():
    """Readiness probe - check dependencies."""
    # TODO: Check DuckDB, FAISS, S3 connectivity
    return {
        "ready": True,
        "checks": {
            "database": "ok",
            "vector_store": "ok",
            "s3": "ok",
        },
    }
