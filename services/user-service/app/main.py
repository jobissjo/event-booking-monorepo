from fastapi import FastAPI
from app.routes.user import router as user_router
from app.core.exceptions import AppException, app_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings

app = FastAPI(title=settings.PROJECT_NAME)

if settings.ENVIRONMENT == "development":
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.add_exception_handler(AppException, app_exception_handler)

app.include_router(user_router, prefix="/api/users", tags=["Users"])

@app.get("/health")
async def health_check():
    return {"status": "ok"}