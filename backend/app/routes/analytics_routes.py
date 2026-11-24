from datetime import date as dt_date
from typing import cast
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..analytics import calcular_analitica_mensual, simular_compra
from ..database import get_db
from ..models import Deuda, MetaEconomica, Transaccion, Usuario
from .wallet_routes import get_current_user

router = APIRouter(prefix="/api/analytics", tags=["Analítica y Simulador"])


class SimularCompraRequest(BaseModel):
    monto_compra: float = Field(..., gt=0)
    anio: int = Field(default=2026, ge=2020, le=2100)
    mes: int = Field(default=11, ge=1, le=12)


@router.get("/monthly")
def obtener_analitica(
    anio: int = Query(default=2026, ge=2020, le=2100),
    mes: int = Query(default=11, ge=1, le=12),
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    transacciones = db.query(Transaccion).filter(Transaccion.usuario_id == usuario_id).all()
    metas = db.query(MetaEconomica).filter(MetaEconomica.usuario_id == usuario_id).all()
    deudas = db.query(Deuda).filter(Deuda.usuario_id == usuario_id).all()

    return calcular_analitica_mensual(
        usuario=usuario,
        transacciones=transacciones,
        metas=metas,
        deudas=deudas,
        anio=anio,
        mes=mes,
        hoy=dt_date.today(),
    )


@router.post("/simulate-purchase")
def ejecutar_simulacion(
    payload: SimularCompraRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    transacciones = db.query(Transaccion).filter(Transaccion.usuario_id == usuario_id).all()
    metas = db.query(MetaEconomica).filter(MetaEconomica.usuario_id == usuario_id).all()
    deudas = db.query(Deuda).filter(Deuda.usuario_id == usuario_id).all()

    resumen = calcular_analitica_mensual(
        usuario=usuario,
        transacciones=transacciones,
        metas=metas,
        deudas=deudas,
        anio=payload.anio,
        mes=payload.mes,
        hoy=dt_date.today(),
    )

    return simular_compra(
        monto_compra=payload.monto_compra,
        disponible_mes=float(resumen["disponible_mes"]),
        total_faltante_metas=float(resumen["resumen_metas_y_deudas"]["faltante_total_metas_verde"]),
        total_deuda_pendiente=float(resumen["resumen_metas_y_deudas"]["saldo_pendiente_deudas"]),
    )