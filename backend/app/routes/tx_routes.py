from datetime import date as dt_date
from typing import Any, Optional, cast
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Cuenta, GastoFijoMes, Transaccion, Usuario
from .wallet_routes import get_current_user

router = APIRouter(prefix="/api/tx", tags=["Transacciones y Voz"])

ESTADOS_PAGO_VALIDOS = {"COBRADO", "PROGRAMADO", "LIQUIDADO", "PENDIENTE"}


def _num(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _normalizar_estado(estado: Optional[str], default: str = "COBRADO") -> str:
    limpio = (estado or default).strip().upper()
    if limpio not in ESTADOS_PAGO_VALIDOS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Estado de pago inválido: {estado}.",
        )
    return limpio


def _serializar_tx(t: Transaccion) -> dict[str, Any]:
    fecha_tx = cast(Optional[dt_date], t.fecha)
    tipo_tx = str(cast(Any, t.tipo_movimiento) or "").upper()
    estado_default = "COBRADO" if tipo_tx == "INGRESO" else "LIQUIDADO"
    estado_actual = getattr(t, "estado_pago", None) or estado_default
    return {
        "id": t.id,
        "cuenta_id": t.cuenta_id,
        "tipo_movimiento": t.tipo_movimiento,
        "clasificacion": t.clasificacion,
        "categoria": t.categoria,
        "descripcion": t.descripcion,
        "monto": _num(t.monto),
        "fecha": fecha_tx.isoformat() if fecha_tx else None,
        "estado_pago": estado_actual,
    }


def _aplicar_movimiento_a_cuenta(
    db: Session,
    usuario_id: int,
    cuenta_id: Optional[int],
    tipo_movimiento: str,
    clasificacion: str,
    categoria: str,
    descripcion: str,
    monto: float,
    fecha_mov: dt_date,
    origen_registro: str = "MANUAL",
    estado_pago: Optional[str] = None,
) -> Transaccion:
    tipo_limpio = tipo_movimiento.strip().upper()
    clasificacion_limpia = clasificacion.strip().upper()
    monto_limpio = round(float(monto), 2)

    estado_default = "COBRADO" if tipo_limpio == "INGRESO" else "LIQUIDADO"
    estado_limpio = _normalizar_estado(estado_pago, default=estado_default)

    afecta_saldo = not (tipo_limpio == "INGRESO" and estado_limpio == "PROGRAMADO")

    cuenta: Optional[Cuenta] = None
    if cuenta_id is not None:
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
    elif afecta_saldo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Debes seleccionar una cuenta activa.",
        )

    if afecta_saldo and cuenta is not None:
        saldo_actual = _num(cuenta.saldo_actual)
        if tipo_limpio == "GASTO":
            if saldo_actual < monto_limpio:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Saldo insuficiente en {cuenta.nombre}.",
                )
            setattr(cuenta, "saldo_actual", round(saldo_actual - monto_limpio, 2))
        elif tipo_limpio == "INGRESO":
            setattr(cuenta, "saldo_actual", round(saldo_actual + monto_limpio, 2))
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Tipo de movimiento inválido.",
            )

    tx = Transaccion(
        usuario_id=usuario_id,
        cuenta_id=int(cast(Any, cuenta.id)) if cuenta is not None else None,
        tipo_movimiento=tipo_limpio,
        clasificacion=clasificacion_limpia,
        categoria=categoria.strip() or "General",
        descripcion=descripcion.strip() or categoria.strip() or "Movimiento",
        monto=monto_limpio,
        fecha=fecha_mov,
        origen_registro=origen_registro,
        estado_pago=estado_limpio,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    return tx


class TransaccionCreateRequest(BaseModel):
    cuenta_id: Optional[int] = None
    tipo_movimiento: str = Field(..., pattern="^(INGRESO|GASTO)$")
    clasificacion: str = Field(default="CASUAL", pattern="^(FIJO|CASUAL)$")
    categoria: str = Field(default="General", min_length=1, max_length=80)
    descripcion: str = Field(default="", max_length=250)
    monto: float = Field(..., gt=0)
    fecha: Optional[dt_date] = None
    estado_pago: Optional[str] = Field(default=None)


class EstadoTransaccionUpdateRequest(BaseModel):
    estado_pago: str
    cuenta_id: Optional[int] = None


class VozMovimientoRequest(BaseModel):
    voice_api_token: str = Field(..., min_length=8)
    tipo_movimiento: str = Field(default="GASTO", pattern="^(INGRESO|GASTO)$")
    clasificacion: str = Field(default="CASUAL", pattern="^(FIJO|CASUAL)$")
    categoria: str = Field(default="Voz", max_length=80)
    descripcion: str = Field(default="Registro por voz", max_length=250)
    monto: float = Field(..., gt=0)
    nombre_cuenta: Optional[str] = Field(default=None, max_length=80)


@router.get("")
def listar_transacciones(
    anio: Optional[int] = Query(default=None),
    mes: Optional[int] = Query(default=None, ge=1, le=12),
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(Any, usuario.id))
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
        resultado.append(_serializar_tx(t))

    return {"transacciones": resultado}


@router.post("", status_code=status.HTTP_201_CREATED)
def crear_transaccion(
    payload: TransaccionCreateRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(Any, usuario.id))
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
        estado_pago=payload.estado_pago,
    )
    return _serializar_tx(tx)


@router.patch("/{tx_id}/estado")
def actualizar_estado_transaccion(
    tx_id: int,
    payload: EstadoTransaccionUpdateRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(Any, usuario.id))
    tx = (
        db.query(Transaccion)
        .filter(Transaccion.id == tx_id, Transaccion.usuario_id == usuario_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transacción no encontrada.")

    nuevo_estado = _normalizar_estado(payload.estado_pago)
    tipo_tx = str(cast(Any, tx.tipo_movimiento) or "").upper()
    estado_default = "COBRADO" if tipo_tx == "INGRESO" else "LIQUIDADO"
    estado_anterior = _normalizar_estado(getattr(tx, "estado_pago", None) or estado_default)

    if estado_anterior == nuevo_estado and payload.cuenta_id is None:
        return {
            "id": tx.id,
            "cuenta_id": tx.cuenta_id,
            "estado_pago": tx.estado_pago,
        }

    monto_tx = _num(tx.monto)
    cuenta_id_actual = cast(Any, tx.cuenta_id)
    cuenta_objetivo_id = payload.cuenta_id if payload.cuenta_id is not None else cuenta_id_actual

    if tipo_tx == "INGRESO":
        if estado_anterior == "COBRADO" and nuevo_estado == "PROGRAMADO":
            if cuenta_id_actual is not None:
                cuenta_orig = (
                    db.query(Cuenta)
                    .filter(Cuenta.id == cuenta_id_actual, Cuenta.usuario_id == usuario_id)
                    .first()
                )
                if cuenta_orig:
                    saldo_restante = round(_num(cuenta_orig.saldo_actual) - monto_tx, 2)
                    if saldo_restante < 0:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail="No se puede pasar a PROGRAMADO porque el saldo de la cuenta quedaría negativo.",
                        )
                    setattr(cuenta_orig, "saldo_actual", saldo_restante)

        elif estado_anterior != "COBRADO" and nuevo_estado == "COBRADO":
            if cuenta_objetivo_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Selecciona la cuenta destino para confirmar el cobro.",
                )
            cuenta_dest = (
                db.query(Cuenta)
                .filter(
                    Cuenta.id == cuenta_objetivo_id,
                    Cuenta.usuario_id == usuario_id,
                    Cuenta.activa == True,  # noqa: E712
                )
                .first()
            )
            if not cuenta_dest:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="La cuenta destino no existe o está inactiva.",
                )
            setattr(
                cuenta_dest,
                "saldo_actual",
                round(_num(cuenta_dest.saldo_actual) + monto_tx, 2),
            )
            setattr(tx, "cuenta_id", int(cast(Any, cuenta_dest.id)))

    setattr(tx, "estado_pago", nuevo_estado)
    db.commit()
    db.refresh(tx)

    return {
        "id": tx.id,
        "cuenta_id": tx.cuenta_id,
        "estado_pago": tx.estado_pago,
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

    usuario_id = int(cast(Any, usuario.id))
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
        cuenta_id=int(cast(Any, cuenta.id)),
        tipo_movimiento=payload.tipo_movimiento,
        clasificacion=payload.clasificacion,
        categoria=payload.categoria,
        descripcion=payload.descripcion,
        monto=payload.monto,
        fecha_mov=dt_date.today(),
        origen_registro="SIRI_VOZ",
        estado_pago="COBRADO" if payload.tipo_movimiento.strip().upper() == "INGRESO" else "LIQUIDADO",
    )
    return {
        "mensaje": "Movimiento registrado por voz.",
        "id": tx.id,
        "cuenta": cuenta.nombre,
        "monto": _num(tx.monto),
        "estado_pago": tx.estado_pago,
    }


@router.delete("/{tx_id}")
def eliminar_transaccion(
    tx_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(Any, usuario.id))
    tx = (
        db.query(Transaccion)
        .filter(Transaccion.id == tx_id, Transaccion.usuario_id == usuario_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transacción no encontrada.")

    tipo_tx = str(cast(Any, tx.tipo_movimiento) or "").upper()
    estado_actual = str(getattr(tx, "estado_pago", "") or "").upper()
    cuenta_id = cast(Any, tx.cuenta_id)

    if cuenta_id is not None:
        cuenta = (
            db.query(Cuenta)
            .filter(Cuenta.id == cuenta_id, Cuenta.usuario_id == usuario_id)
            .first()
        )
        if cuenta:
            monto = _num(tx.monto, 0.0)
            saldo_actual = _num(cuenta.saldo_actual, 0.0)
            if tipo_tx == "INGRESO" and estado_actual != "PROGRAMADO":
                setattr(cuenta, "saldo_actual", round(saldo_actual - monto, 2))
            elif tipo_tx == "GASTO":
                setattr(cuenta, "saldo_actual", round(saldo_actual + monto, 2))

    db.query(GastoFijoMes).filter(
        GastoFijoMes.usuario_id == usuario_id,
        GastoFijoMes.transaccion_id == tx_id,
    ).update({GastoFijoMes.transaccion_id: None}, synchronize_session=False)

    db.delete(tx)
    db.commit()
    return {"ok": True, "deleted_id": tx_id}