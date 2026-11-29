from datetime import date
from typing import Any, Optional, cast
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import (
    Cuenta,
    Deuda,
    GastoFijoMes,
    GastoFijoPlantilla,
    MetaEconomica,
    Transaccion,
    Usuario,
)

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


class ActualizarSaldoCuentaRequest(BaseModel):
    saldo_actual: float = Field(..., ge=0)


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


class MetaAbonoRequest(BaseModel):
    monto: float = Field(..., gt=0)


class DeudaCreateRequest(BaseModel):
    acreedor: str = Field(..., min_length=2, max_length=140)
    tipo_deuda: str = Field(..., min_length=2, max_length=80)
    plazo_meses: int = Field(default=12, ge=1, le=360)
    monto_total: float = Field(..., gt=0)
    saldo_pendiente: float = Field(..., ge=0)
    cuota_mensual: float = Field(default=0.0, ge=0)


class DeudaAbonoRequest(BaseModel):
    monto: float = Field(..., gt=0)


class GastoFijoPlantillaCreateRequest(BaseModel):
    descripcion: str = Field(..., min_length=2, max_length=140)
    categoria: str = Field(default="Hogar y Servicios", max_length=80)
    clasificacion: str = Field(default="FIJO", pattern="^(FIJO|CASUAL)$")
    monto_base: float = Field(..., gt=0)
    cuenta_defecto_id: Optional[int] = None
    deuda_id: Optional[int] = None
    meta_id: Optional[int] = None


class CargarMesGastosFijosRequest(BaseModel):
    anio_mes: str = Field(..., min_length=7, max_length=7, pattern=r"^\d{4}-\d{2}$")


class LiquidarGastoMesRequest(BaseModel):
    cuenta_id: int
    monto: Optional[float] = Field(default=None, gt=0)
    fecha_liquidacion: Optional[date] = None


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


@router.patch("/accounts/{cuenta_id}/balance")
def actualizar_saldo_cuenta(
    cuenta_id: int,
    payload: ActualizarSaldoCuentaRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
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
        raise HTTPException(status_code=404, detail="Cuenta no encontrada.")

    nuevo_saldo = round(float(payload.saldo_actual), 2)
    setattr(cuenta, "saldo_actual", nuevo_saldo)
    db.commit()
    db.refresh(cuenta)
    return {
        "id": cuenta.id,
        "nombre": cuenta.nombre,
        "saldo_actual": _num(cuenta.saldo_actual),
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
    return {
        "id": meta.id,
        "nombre": meta.nombre,
        "categoria": meta.categoria,
        "plazo_estimado": meta.plazo_estimado,
        "monto_objetivo": _num(meta.monto_objetivo),
        "monto_ahorrado": _num(meta.monto_ahorrado),
        "estado": meta.estado,
    }


@router.post("/goals/{meta_id}/deposit")
def abonar_meta(
    meta_id: int,
    payload: MetaAbonoRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    meta = (
        db.query(MetaEconomica)
        .filter(MetaEconomica.id == meta_id, MetaEconomica.usuario_id == usuario_id)
        .first()
    )
    if not meta:
        raise HTTPException(status_code=404, detail="Meta no encontrada.")

    nuevo_ahorrado = round(_num(meta.monto_ahorrado) + float(payload.monto), 2)
    setattr(meta, "monto_ahorrado", nuevo_ahorrado)
    if nuevo_ahorrado >= _num(meta.monto_objetivo):
        setattr(meta, "estado", "COMPLETADA")
    db.commit()
    db.refresh(meta)
    return {
        "id": meta.id,
        "monto_ahorrado": _num(meta.monto_ahorrado),
        "estado": meta.estado,
    }


@router.delete("/goals/{meta_id}")
def eliminar_meta(
    meta_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    meta = (
        db.query(MetaEconomica)
        .filter(MetaEconomica.id == meta_id, MetaEconomica.usuario_id == usuario_id)
        .first()
    )
    if not meta:
        raise HTTPException(status_code=404, detail="Meta no encontrada.")

    db.query(GastoFijoPlantilla).filter(
        GastoFijoPlantilla.usuario_id == usuario_id,
        GastoFijoPlantilla.meta_id == meta_id,
    ).update({GastoFijoPlantilla.meta_id: None}, synchronize_session=False)

    db.query(GastoFijoMes).filter(
        GastoFijoMes.usuario_id == usuario_id,
        GastoFijoMes.meta_id == meta_id,
    ).update({GastoFijoMes.meta_id: None}, synchronize_session=False)

    db.delete(meta)
    db.commit()
    return {"mensaje": "Meta eliminada."}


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
        "tipo_deuda": deuda.tipo_deuda,
        "plazo_meses": deuda.plazo_meses,
        "monto_total": _num(deuda.monto_total),
        "saldo_pendiente": _num(deuda.saldo_pendiente),
        "cuota_mensual": _num(deuda.cuota_mensual),
        "estado": deuda.estado,
    }


@router.post("/debts/{deuda_id}/pay")
def abonar_deuda(
    deuda_id: int,
    payload: DeudaAbonoRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    deuda = (
        db.query(Deuda)
        .filter(Deuda.id == deuda_id, Deuda.usuario_id == usuario_id)
        .first()
    )
    if not deuda:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")

    nuevo_saldo = max(0.0, round(_num(deuda.saldo_pendiente) - float(payload.monto), 2))
    setattr(deuda, "saldo_pendiente", nuevo_saldo)
    setattr(deuda, "estado", "PAGADA" if nuevo_saldo == 0 else "ACTIVA")
    db.commit()
    db.refresh(deuda)
    return {
        "id": deuda.id,
        "saldo_pendiente": _num(deuda.saldo_pendiente),
        "estado": deuda.estado,
    }


@router.delete("/debts/{deuda_id}")
def eliminar_deuda(
    deuda_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    deuda = (
        db.query(Deuda)
        .filter(Deuda.id == deuda_id, Deuda.usuario_id == usuario_id)
        .first()
    )
    if not deuda:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")

    db.query(GastoFijoPlantilla).filter(
        GastoFijoPlantilla.usuario_id == usuario_id,
        GastoFijoPlantilla.deuda_id == deuda_id,
    ).update({GastoFijoPlantilla.deuda_id: None}, synchronize_session=False)

    db.query(GastoFijoMes).filter(
        GastoFijoMes.usuario_id == usuario_id,
        GastoFijoMes.deuda_id == deuda_id,
    ).update({GastoFijoMes.deuda_id: None}, synchronize_session=False)

    db.delete(deuda)
    db.commit()
    return {"mensaje": "Deuda eliminada."}


@router.get("/fixed-templates")
def listar_plantilla_fijos(
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    items = (
        db.query(GastoFijoPlantilla)
        .filter(
            GastoFijoPlantilla.usuario_id == usuario_id,
            GastoFijoPlantilla.activa == True,  # noqa: E712
        )
        .order_by(GastoFijoPlantilla.id.asc())
        .all()
    )
    return {
        "plantillas": [
            {
                "id": p.id,
                "descripcion": p.descripcion,
                "categoria": p.categoria,
                "clasificacion": p.clasificacion,
                "monto_base": _num(p.monto_base),
                "cuenta_defecto_id": p.cuenta_defecto_id,
                "deuda_id": p.deuda_id,
                "meta_id": p.meta_id,
            }
            for p in items
        ]
    }


@router.post("/fixed-templates", status_code=status.HTTP_201_CREATED)
def crear_plantilla_fijo(
    payload: GastoFijoPlantillaCreateRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    plantilla = GastoFijoPlantilla(
        usuario_id=usuario_id,
        descripcion=payload.descripcion.strip(),
        categoria=payload.categoria.strip() or "Hogar y Servicios",
        clasificacion=payload.clasificacion,
        monto_base=round(float(payload.monto_base), 2),
        cuenta_defecto_id=payload.cuenta_defecto_id,
        deuda_id=payload.deuda_id,
        meta_id=payload.meta_id,
        activa=True,
    )
    db.add(plantilla)
    db.commit()
    db.refresh(plantilla)
    return {
        "id": plantilla.id,
        "descripcion": plantilla.descripcion,
        "categoria": plantilla.categoria,
        "clasificacion": plantilla.clasificacion,
        "monto_base": _num(plantilla.monto_base),
        "cuenta_defecto_id": plantilla.cuenta_defecto_id,
        "deuda_id": plantilla.deuda_id,
        "meta_id": plantilla.meta_id,
    }


@router.delete("/fixed-templates/{plantilla_id}")
def eliminar_plantilla_fijo(
    plantilla_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    plantilla = (
        db.query(GastoFijoPlantilla)
        .filter(
            GastoFijoPlantilla.id == plantilla_id,
            GastoFijoPlantilla.usuario_id == usuario_id,
        )
        .first()
    )
    if not plantilla:
        raise HTTPException(status_code=404, detail="Plantilla no encontrada.")

    setattr(plantilla, "activa", False)
    db.commit()
    return {"mensaje": "Plantilla eliminada."}


@router.get("/monthly-expenses")
def listar_gastos_mes(
    anio_mes: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    registros = (
        db.query(GastoFijoMes)
        .filter(
            GastoFijoMes.usuario_id == usuario_id,
            GastoFijoMes.anio_mes == anio_mes,
        )
        .order_by(GastoFijoMes.id.asc())
        .all()
    )
    return {
        "anio_mes": anio_mes,
        "gastos_mes": [
            {
                "id": r.id,
                "plantilla_id": r.plantilla_id,
                "anio_mes": r.anio_mes,
                "descripcion": r.descripcion,
                "categoria": r.categoria,
                "clasificacion": r.clasificacion,
                "monto": _num(r.monto),
                "liquidado": bool(r.liquidado),
                "fecha_liquidacion": r.fecha_liquidacion.isoformat()
                if r.fecha_liquidacion is not None
                else None,
                "cuenta_id": r.cuenta_id,
                "deuda_id": r.deuda_id,
                "meta_id": r.meta_id,
                "transaccion_id": r.transaccion_id,
            }
            for r in registros
        ],
    }


@router.post("/monthly-expenses/load-templates")
def cargar_gastos_fijos_en_mes(
    payload: CargarMesGastosFijosRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    plantillas = (
        db.query(GastoFijoPlantilla)
        .filter(
            GastoFijoPlantilla.usuario_id == usuario_id,
            GastoFijoPlantilla.activa == True,  # noqa: E712
        )
        .order_by(GastoFijoPlantilla.id.asc())
        .all()
    )
    existentes = (
        db.query(GastoFijoMes)
        .filter(
            GastoFijoMes.usuario_id == usuario_id,
            GastoFijoMes.anio_mes == payload.anio_mes,
        )
        .all()
    )
    ids_plantilla_cargados = {
        r.plantilla_id for r in existentes if r.plantilla_id is not None
    }
    desc_cargadas = {
        str(r.descripcion).strip().lower() for r in existentes if r.plantilla_id is None
    }

    creados = 0
    for p in plantillas:
        p_id = int(cast(int, p.id))
        desc_norm = str(p.descripcion).strip().lower()
        if p_id in ids_plantilla_cargados or desc_norm in desc_cargadas:
            continue
        nuevo = GastoFijoMes(
            usuario_id=usuario_id,
            plantilla_id=p_id,
            anio_mes=payload.anio_mes,
            descripcion=p.descripcion,
            categoria=p.categoria,
            clasificacion=p.clasificacion,
            monto=round(_num(p.monto_base), 2),
            liquidado=False,
            cuenta_id=p.cuenta_defecto_id,
            deuda_id=p.deuda_id,
            meta_id=p.meta_id,
        )
        db.add(nuevo)
        creados += 1

    db.commit()
    return {"anio_mes": payload.anio_mes, "creados": creados}


@router.post("/monthly-expenses/{gasto_mes_id}/liquidate")
def liquidar_gasto_mes(
    gasto_mes_id: int,
    payload: LiquidarGastoMesRequest,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    registro = (
        db.query(GastoFijoMes)
        .filter(
            GastoFijoMes.id == gasto_mes_id,
            GastoFijoMes.usuario_id == usuario_id,
        )
        .first()
    )
    if not registro:
        raise HTTPException(status_code=404, detail="Gasto del mes no encontrado.")
    if bool(registro.liquidado):
        raise HTTPException(status_code=400, detail="Este gasto ya está liquidado.")

    cuenta = (
        db.query(Cuenta)
        .filter(
            Cuenta.id == payload.cuenta_id,
            Cuenta.usuario_id == usuario_id,
            Cuenta.activa == True,  # noqa: E712
        )
        .first()
    )
    if not cuenta:
        raise HTTPException(
            status_code=404, detail="La cuenta seleccionada no existe o está inactiva."
        )

    monto_pago = round(
        float(payload.monto) if payload.monto is not None else _num(registro.monto), 2
    )
    saldo_cuenta = _num(cuenta.saldo_actual)
    if saldo_cuenta < monto_pago:
        raise HTTPException(
            status_code=400, detail="Saldo insuficiente en la cuenta seleccionada."
        )

    fecha_pago = payload.fecha_liquidacion or date.today()
    nuevo_saldo_cuenta = round(saldo_cuenta - monto_pago, 2)
    setattr(cuenta, "saldo_actual", nuevo_saldo_cuenta)

    tx = Transaccion(
        usuario_id=usuario_id,
        cuenta_id=int(cast(int, cuenta.id)),
        tipo_movimiento="GASTO",
        clasificacion=str(registro.clasificacion or "FIJO"),
        categoria=str(registro.categoria or "Hogar y Servicios"),
        descripcion=str(registro.descripcion),
        monto=monto_pago,
        fecha=fecha_pago,
        estado_pago="LIQUIDADO",
    )
    db.add(tx)
    db.flush()

    if registro.deuda_id is not None:
        deuda = (
            db.query(Deuda)
            .filter(
                Deuda.id == int(cast(int, registro.deuda_id)),
                Deuda.usuario_id == usuario_id,
            )
            .first()
        )
        if deuda:
            nuevo_saldo_deuda = max(0.0, round(_num(deuda.saldo_pendiente) - monto_pago, 2))
            setattr(deuda, "saldo_pendiente", nuevo_saldo_deuda)
            setattr(deuda, "estado", "PAGADA" if nuevo_saldo_deuda == 0 else "ACTIVA")

    if registro.meta_id is not None:
        meta = (
            db.query(MetaEconomica)
            .filter(
                MetaEconomica.id == int(cast(int, registro.meta_id)),
                MetaEconomica.usuario_id == usuario_id,
            )
            .first()
        )
        if meta:
            nuevo_ahorrado = round(_num(meta.monto_ahorrado) + monto_pago, 2)
            setattr(meta, "monto_ahorrado", nuevo_ahorrado)
            if nuevo_ahorrado >= _num(meta.monto_objetivo):
                setattr(meta, "estado", "COMPLETADA")

    setattr(registro, "monto", monto_pago)
    setattr(registro, "liquidado", True)
    setattr(registro, "fecha_liquidacion", fecha_pago)
    setattr(registro, "cuenta_id", int(cast(int, cuenta.id)))
    setattr(registro, "transaccion_id", int(cast(int, tx.id)))

    db.commit()
    db.refresh(registro)
    return {
        "mensaje": "Gasto liquidado y saldos actualizados.",
        "gasto_mes_id": registro.id,
        "transaccion_id": tx.id,
        "saldo_cuenta_actual": nuevo_saldo_cuenta,
    }


@router.delete("/monthly-expenses/{gasto_mes_id}")
def eliminar_gasto_mes(
    gasto_mes_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    usuario_id = int(cast(int, usuario.id))
    registro = (
        db.query(GastoFijoMes)
        .filter(
            GastoFijoMes.id == gasto_mes_id,
            GastoFijoMes.usuario_id == usuario_id,
        )
        .first()
    )
    if not registro:
        raise HTTPException(status_code=404, detail="Gasto del mes no encontrado.")

    if bool(registro.liquidado):
        monto_devolver = _num(registro.monto)
        if registro.cuenta_id is not None and monto_devolver > 0:
            cuenta = (
                db.query(Cuenta)
                .filter(
                    Cuenta.id == int(cast(int, registro.cuenta_id)),
                    Cuenta.usuario_id == usuario_id,
                )
                .first()
            )
            if cuenta:
                setattr(
                    cuenta,
                    "saldo_actual",
                    round(_num(cuenta.saldo_actual) + monto_devolver, 2),
                )

        if registro.transaccion_id is not None:
            tx = (
                db.query(Transaccion)
                .filter(
                    Transaccion.id == int(cast(int, registro.transaccion_id)),
                    Transaccion.usuario_id == usuario_id,
                )
                .first()
            )
            if tx:
                db.delete(tx)

    db.delete(registro)
    db.commit()
    return {"mensaje": "Gasto del mes eliminado."}