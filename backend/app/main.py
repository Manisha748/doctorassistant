from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.core.database import Base, engine
from app import models

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)

from app.api.routes.auth_routes import router as auth_router
from app.api.routes.patient_routes import router as patient_router
from app.api.routes.prescription_routes import router as prescription_router
from app.api.routes.chat_routes import router as chat_router  # ADD THIS LINE
from app.api.routes.voice_routes import router as voice_router

app.include_router(voice_router, prefix="/voice", tags=["Voice"])
app.include_router(auth_router, prefix="/auth", tags=["Auth"])
app.include_router(patient_router, prefix="/patients", tags=["Patients"])
app.include_router(prescription_router, prefix="/prescriptions", tags=["Prescriptions"])
app.include_router(chat_router, prefix="/chat", tags=["Chat"])  # ADD THIS LINE

@app.get("/")
def home():
    return {
        "message": "Doctor AI Backend Running"
    }