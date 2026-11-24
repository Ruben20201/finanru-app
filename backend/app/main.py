from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import Base, engine
from .routes import analytics_routes, auth_routes, tx_routes, wallet_routes

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="FinanRu API",
    description="API de finanzas personales multiusuario con analítica, billetera y voz.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["Salud"])
def health_check():
    return {"status": "ok", "app": "FinanRu"}


app.include_router(auth_routes.router)
app.include_router(wallet_routes.router)
app.include_router(tx_routes.router)
app.include_router(analytics_routes.router)