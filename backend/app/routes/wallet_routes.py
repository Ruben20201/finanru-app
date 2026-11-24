from typing import Any, Optional, cast
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Cuenta, Deuda, MetaEconomica, Usuario

router = APIRouter(prefix="/api/wallet", tags=["Billetera, Metas y Deudas"])
security = HTTPBearer(auto_error=False)


def _num(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
) -> Usuario:
    if (
        not credentials
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación faltante o inválido.",
        )
    token = credentials.credentials.strip()
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        sub = payload.get("sub")
        if sub is None:
            raise HTTPException(status_code=401, detail="Token sin sujeto válido.")
        user_id = int(sub)
    except (JWTError, ValueError):
        raise HTTPException(status_code=401, detail="Token inválido o expirado.")

    usuario = (
        db.query(Usuario)
        .filter(Usuario.id == user_id, Usuario.activo == True)  # noqa: E712
        .first()
    )
    if not usuario:
        raise HTTPException(status_code=401, detail="Usuario no encontrado o inactivo.")
    return usuario


class TransferenciaInternaRequest(BaseModel):
    cuenta_origen_id: int
    cuenta_destino_id: int
    monto: float = Field(..., gt=0)


class MetaCreateRequest(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=140)
    categoria: str = Field(default="Ahorro", max_length=80)
    plazo_estimado: str = Field(default="6 meses", max_length=80)
    monto_objetivo: float = Field(..., gt=0)
    monto_ahorrado: float = Field(default=0.0, ge=0)


class DeudaCreateRequest(BaseModel):
    acreedor: str = Field(..., min_length=2, max_length=140)
    tipo_deuda: str = Field(..., min_length=2, max_length=80)
    plazo_meses: int = Field(default=12, ge=1, le=360)
    monto_total: float = Field(..., gt=0)
    saldo_pendiente: float = Field(..., ge=0)
    cuota_mensual: float = Field(default=0.0, ge=0)


@router.get("/summary")
def obtener_resumen_billetera(
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    cuentas = (
        db.query(Cuenta)
        .filter(Cuenta.usuario_id == usuario_id, Cuenta.activa == True)  # noqa: E712
        .all()
    )
    metas = db.query(MetaEconomica).filter(MetaEconomica.usuario_id == usuario_id).all()
    deudas = db.query(Deuda).filter(Deuda.usuario_id == usuario_id).all()

    total_disponible = round(sum(_num(c.saldo_actual) for c in cuentas), 2)
    return {
        "total_disponible": total_disponible,
        "cuentas": [
            {
                "id": c.id,
                "nombre": c.nombre,
                "tipo_cuenta": c.tipo_cuenta,
                "saldo_actual": _num(c.saldo_actual),
            }
            for c in cuentas
        ],
        "metas": [
            {
                "id": m.id,
                "nombre": m.nombre,
                "categoria": m.categoria,
                "plazo_estimado": m.plazo_estimado,
                "monto_objetivo": _num(m.monto_objetivo),
                "monto_ahorrado": _num(m.monto_ahorrado),
                "estado": m.estado,
            }
            for m in metas
        ],
        "deudas": [
            {
                "id": d.id,
                "acreedor": d.acreedor,
                "tipo_deuda": d.tipo_deuda,
                "plazo_meses": d.plazo_meses,
                "monto_total": _num(d.monto_total),
                "saldo_pendiente": _num(d.saldo_pendiente),
                "cuota_mensual": _num(d.cuota_mensual),
                "estado": d.estado,
            }
            for d in deudas
        ],
    }


@router.post("/transfer")
def transferir_entre_cuentas(
    payload: TransferenciaInternaRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.cuenta_origen_id == payload.cuenta_destino_id:
        raise HTTPException(
            status_code=400, detail="La cuenta origen y destino deben ser distintas."
        )

    usuario_id = int(cast(int, usuario.id))
    origen = (
        db.query(Cuenta)
        .filter(
            Cuenta.id == payload.cuenta_origen_id,
            Cuenta.usuario_id == usuario_id,
            Cuenta.activa == True,  # noqa: E712
        )
        .first()
    )
    destino = (
        db.query(Cuenta)
        .filter(
            Cuenta.id == payload.cuenta_destino_id,
            Cuenta.usuario_id == usuario_id,
            Cuenta.activa == True,  # noqa: E712
        )
        .first()
    )
    if not origen or not destino:
        raise HTTPException(
            status_code=404, detail="Una de las cuentas no existe o está inactiva."
        )

    saldo_origen = _num(origen.saldo_actual)
    monto_limpio = round(float(payload.monto), 2)
    if saldo_origen < monto_limpio:
        raise HTTPException(
            status_code=400, detail="Saldo insuficiente en la cuenta de origen."
        )

    nuevo_saldo_origen = round(saldo_origen - monto_limpio, 2)
    nuevo_saldo_destino = round(_num(destino.saldo_actual) + monto_limpio, 2)
    setattr(origen, "saldo_actual", nuevo_saldo_origen)
    setattr(destino, "saldo_actual", nuevo_saldo_destino)
    db.commit()

    return {
        "mensaje": "Transferencia interna realizada.",
        "origen": {
            "id": origen.id,
            "nombre": origen.nombre,
            "saldo_actual": nuevo_saldo_origen,
        },
        "destino": {
            "id": destino.id,
            "nombre": destino.nombre,
            "saldo_actual": nuevo_saldo_destino,
        },
    }


@router.post("/goals", status_code=status.HTTP_201_CREATED)
def crear_meta(
    payload: MetaCreateRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    meta = MetaEconomica(
        usuario_id=usuario_id,
        nombre=payload.nombre.strip(),
        categoria=payload.categoria.strip() or "Ahorro",
        plazo_estimado=payload.plazo_estimado.strip() or "6 meses",
        monto_objetivo=round(float(payload.monto_objetivo), 2),
        monto_ahorrado=round(float(payload.monto_ahorrado), 2),
        estado="ACTIVA",
    )
    db.add(meta)
    db.commit()
    db.refresh(meta)
    return {"id": meta.id, "nombre": meta.nombre, "monto_objetivo": meta.monto_objetivo}


@router.post("/debts", status_code=status.HTTP_201_CREATED)
def crear_deuda(
    payload: DeudaCreateRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.saldo_pendiente > payload.monto_total:
        raise HTTPException(
            status_code=400,
            detail="El saldo pendiente no puede ser mayor que el monto total.",
        )

    usuario_id = int(cast(int, usuario.id))
    saldo_limpio = round(float(payload.saldo_pendiente), 2)
    deuda = Deuda(
        usuario_id=usuario_id,
        acreedor=payload.acreedor.strip(),
        tipo_deuda=payload.tipo_deuda.strip(),
        plazo_meses=int(payload.plazo_meses),
        monto_total=round(float(payload.monto_total), 2),
        saldo_pendiente=saldo_limpio,
        cuota_mensual=round(float(payload.cuota_mensual), 2),
        estado="ACTIVA" if saldo_limpio > 0 else "PAGADA",
    )
    db.add(deuda)
    db.commit()
    db.refresh(deuda)
    return {
        "id": deuda.id,
        "acreedor": deuda.acreedor,
        "saldo_pendiente": deuda.saldo_pendiente,
    }