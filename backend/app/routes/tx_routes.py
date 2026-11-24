from datetime import date as dt_date
from typing import Any, Optional, cast
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Cuenta, Transaccion, Usuario
from .wallet_routes import get_current_user

router = APIRouter(prefix="/api/tx", tags=["Transacciones y Voz"])


def _num(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


class TransaccionCreateRequest(BaseModel):
    cuenta_id: int
    tipo_movimiento: str = Field(..., pattern="^(INGRESO|GASTO)$")
    clasificacion: str = Field(default="CASUAL", pattern="^(FIJO|CASUAL)$")
    categoria: str = Field(default="General", min_length=1, max_length=80)
    descripcion: str = Field(default="", max_length=250)
    monto: float = Field(..., gt=0)
    fecha: Optional[dt_date] = None


class VozMovimientoRequest(BaseModel):
    voice_api_token: str = Field(..., min_length=8)
    tipo_movimiento: str = Field(default="GASTO", pattern="^(INGRESO|GASTO)$")
    clasificacion: str = Field(default="CASUAL", pattern="^(FIJO|CASUAL)$")
    categoria: str = Field(default="Voz", max_length=80)
    descripcion: str = Field(default="Registro por voz", max_length=250)
    monto: float = Field(..., gt=0)
    nombre_cuenta: Optional[str] = Field(default=None, max_length=80)


def _aplicar_movimiento_a_cuenta(
    db: Session,
    usuario_id: int,
    cuenta_id: int,
    tipo_movimiento: str,
    clasificacion: str,
    categoria: str,
    descripcion: str,
    monto: float,
    fecha_mov: dt_date,
    origen_registro: str = "MANUAL",
) -> Transaccion:
    cuenta = (
        db.query(Cuenta)
        .filter(
            Cuenta.id == cuenta_id,
            Cuenta.usuario_id == usuario_id,
            Cuenta.activa == True,  # noqa: E712
        )
        .first()
    )
    if not cuenta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="La cuenta seleccionada no existe, está inactiva o no pertenece a este usuario.",
        )

    tipo_limpio = tipo_movimiento.strip().upper()
    clasificacion_limpia = clasificacion.strip().upper()
    saldo_actual = _num(cuenta.saldo_actual)
    monto_limpio = round(float(monto), 2)

    if tipo_limpio == "GASTO":
        if saldo_actual < monto_limpio:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Saldo insuficiente en {cuenta.nombre}.",
            )
        nuevo_saldo = round(saldo_actual - monto_limpio, 2)
    elif tipo_limpio == "INGRESO":
        nuevo_saldo = round(saldo_actual + monto_limpio, 2)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tipo de movimiento inválido.",
        )

    setattr(cuenta, "saldo_actual", nuevo_saldo)

    tx = Transaccion(
        usuario_id=usuario_id,
        cuenta_id=int(cast(int, cuenta.id)),
        tipo_movimiento=tipo_limpio,
        clasificacion=clasificacion_limpia,
        categoria=categoria.strip() or "General",
        descripcion=descripcion.strip() or categoria.strip() or "Movimiento",
        monto=monto_limpio,
        fecha=fecha_mov,
        origen_registro=origen_registro,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


@router.get("")
def listar_transacciones(
    anio: Optional[int] = Query(default=None),
    mes: Optional[int] = Query(default=None, ge=1, le=12),
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    movimientos = (
        db.query(Transaccion)
        .filter(Transaccion.usuario_id == usuario_id)
        .order_by(Transaccion.fecha.desc(), Transaccion.id.desc())
        .all()
    )

    resultado = []
    for t in movimientos:
        fecha_tx = cast(Optional[dt_date], t.fecha)
        if anio is not None and (fecha_tx is None or fecha_tx.year != anio):
            continue
        if mes is not None and (fecha_tx is None or fecha_tx.month != mes):
            continue
        resultado.append(
            {
                "id": t.id,
                "cuenta_id": t.cuenta_id,
                "tipo_movimiento": t.tipo_movimiento,
                "clasificacion": t.clasificacion,
                "categoria": t.categoria,
                "descripcion": t.descripcion,
                "monto": _num(t.monto),
                "fecha": fecha_tx.isoformat() if fecha_tx else None,
            }
        )
    return {"transacciones": resultado}


@router.post("", status_code=status.HTTP_201_CREATED)
def crear_transaccion(
    payload: TransaccionCreateRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    tx = _aplicar_movimiento_a_cuenta(
        db=db,
        usuario_id=usuario_id,
        cuenta_id=payload.cuenta_id,
        tipo_movimiento=payload.tipo_movimiento,
        clasificacion=payload.clasificacion,
        categoria=payload.categoria,
        descripcion=payload.descripcion,
        monto=payload.monto,
        fecha_mov=payload.fecha or dt_date.today(),
        origen_registro="MANUAL",
    )
    return {
        "id": tx.id,
        "cuenta_id": tx.cuenta_id,
        "tipo_movimiento": tx.tipo_movimiento,
        "clasificacion": tx.clasificacion,
        "categoria": tx.categoria,
        "descripcion": tx.descripcion,
        "monto": _num(tx.monto),
        "fecha": str(tx.fecha),
    }


@router.post("/voice", status_code=status.HTTP_201_CREATED)
def registrar_por_voz(payload: VozMovimientoRequest, db: Session = Depends(get_db)):
    usuario = (
        db.query(Usuario)
        .filter(
            Usuario.voice_api_token == payload.voice_api_token.strip(),
            Usuario.activo == True,  # noqa: E712
        )
        .first()
    )
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de voz inválido.",
        )

    usuario_id = int(cast(int, usuario.id))
    query_cuenta = db.query(Cuenta).filter(
        Cuenta.usuario_id == usuario_id,
        Cuenta.activa == True,  # noqa: E712
    )
    if payload.nombre_cuenta:
        cuenta = query_cuenta.filter(
            Cuenta.nombre.ilike(f"%{payload.nombre_cuenta.strip()}%")
        ).first()
    else:
        cuenta = query_cuenta.order_by(Cuenta.id.asc()).first()

    if not cuenta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No se encontró una cuenta activa disponible para registrar el movimiento.",
        )

    tx = _aplicar_movimiento_a_cuenta(
        db=db,
        usuario_id=usuario_id,
        cuenta_id=int(cast(int, cuenta.id)),
        tipo_movimiento=payload.tipo_movimiento,
        clasificacion=payload.clasificacion,
        categoria=payload.categoria,
        descripcion=payload.descripcion,
        monto=payload.monto,
        fecha_mov=dt_date.today(),
        origen_registro="SIRI_VOZ",
    )
    return {
        "mensaje": "Movimiento registrado por voz.",
        "id": tx.id,
        "cuenta": cuenta.nombre,
        "monto": _num(tx.monto),
    }


@router.delete("/{tx_id}")
def eliminar_transaccion(
    tx_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    tx = (
        db.query(Transaccion)
        .filter(Transaccion.id == tx_id, Transaccion.usuario_id == usuario_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transacción no encontrada.")

    cuenta = (
        db.query(Cuenta)
        .filter(Cuenta.id == tx.cuenta_id, Cuenta.usuario_id == usuario_id)
        .first()
    )
    if cuenta:
        saldo_actual = _num(cuenta.saldo_actual)
        monto_tx = _num(tx.monto)
        if str(tx.tipo_movimiento).upper() == "GASTO":
            setattr(cuenta, "saldo_actual", round(saldo_actual + monto_tx, 2))
        else:
            nuevo_saldo = round(saldo_actual - monto_tx, 2)
            if nuevo_saldo < 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No se puede eliminar el ingreso porque el saldo de la cuenta quedaría negativo.",
                )
            setattr(cuenta, "saldo_actual", nuevo_saldo)

    db.delete(tx)
    db.commit()
    return {"mensaje": "Transacción eliminada y saldo revertido."}