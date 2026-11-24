from datetime import datetime
from typing import Optional, cast
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ..auth import (
    create_access_token,
    generate_reset_token,
    generate_voice_token,
    hash_password,
    verify_password,
)
from ..database import get_db
from ..models import Cuenta, TokenRecuperacion, Usuario

router = APIRouter(prefix="/api/auth", tags=["Autenticación"])


class RegistroRequest(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    edad: Optional[int] = Field(default=None, ge=13, le=110)
    ocupacion: str = Field(default="General", max_length=80)
    aspiracion_principal: str = Field(default="", max_length=500)
    ingreso_mensual_base: float = Field(default=0.0, ge=0)
    saldo_efectivo: float = Field(default=0.0, ge=0)
    saldo_nequi: float = Field(default=0.0, ge=0)
    saldo_daviplata: float = Field(default=0.0, ge=0)
    saldo_banco: float = Field(default=0.0, ge=0)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RecuperarRequest(BaseModel):
    email: EmailStr


class RestablecerRequest(BaseModel):
    token: str = Field(..., min_length=6)
    nueva_password: str = Field(..., min_length=8, max_length=128)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def registrar_usuario(payload: RegistroRequest, db: Session = Depends(get_db)):
    email_normalizado = payload.email.strip().lower()
    existente = db.query(Usuario).filter(Usuario.email == email_normalizado).first()
    if existente:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ya existe una cuenta registrada con este correo.",
        )

    nuevo_usuario = Usuario(
        nombre=payload.nombre.strip(),
        email=email_normalizado,
        password_hash=hash_password(payload.password),
        edad=payload.edad,
        ocupacion=payload.ocupacion.strip() or "General",
        aspiracion_principal=payload.aspiracion_principal.strip(),
        ingreso_mensual_base=float(payload.ingreso_mensual_base),
        voice_api_token=generate_voice_token(),
        activo=True,
    )
    db.add(nuevo_usuario)
    db.flush()

    nuevo_id = int(cast(int, nuevo_usuario.id))

    cuentas_iniciales = [
        Cuenta(
            usuario_id=nuevo_id,
            nombre="Efectivo",
            tipo_cuenta="EFECTIVO",
            saldo_actual=float(payload.saldo_efectivo),
        ),
        Cuenta(
            usuario_id=nuevo_id,
            nombre="Nequi",
            tipo_cuenta="BILLETERA_DIGITAL",
            saldo_actual=float(payload.saldo_nequi),
        ),
        Cuenta(
            usuario_id=nuevo_id,
            nombre="Daviplata",
            tipo_cuenta="BILLETERA_DIGITAL",
            saldo_actual=float(payload.saldo_daviplata),
        ),
        Cuenta(
            usuario_id=nuevo_id,
            nombre="Tarjeta / Banco",
            tipo_cuenta="TARJETA_BANCO",
            saldo_actual=float(payload.saldo_banco),
        ),
    ]
    db.add_all(cuentas_iniciales)
    db.commit()
    db.refresh(nuevo_usuario)

    token = create_access_token(nuevo_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": {
            "id": nuevo_usuario.id,
            "nombre": nuevo_usuario.nombre,
            "email": nuevo_usuario.email,
            "edad": nuevo_usuario.edad,
            "ocupacion": nuevo_usuario.ocupacion,
            "voice_api_token": nuevo_usuario.voice_api_token,
        },
    }


@router.post("/login")
def iniciar_sesion(payload: LoginRequest, db: Session = Depends(get_db)):
    email_normalizado = payload.email.strip().lower()
    usuario = db.query(Usuario).filter(Usuario.email == email_normalizado).first()
    if (
        not usuario
        or not bool(usuario.activo)
        or not verify_password(payload.password, str(usuario.password_hash))
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
        )

    usuario_id = int(cast(int, usuario.id))
    token = create_access_token(usuario_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "usuario": {
            "id": usuario.id,
            "nombre": usuario.nombre,
            "email": usuario.email,
            "edad": usuario.edad,
            "ocupacion": usuario.ocupacion,
            "voice_api_token": usuario.voice_api_token,
        },
    }


@router.post("/forgot-password")
def solicitar_recuperacion(payload: RecuperarRequest, db: Session = Depends(get_db)):
    email_normalizado = payload.email.strip().lower()
    usuario = db.query(Usuario).filter(Usuario.email == email_normalizado).first()

    if not usuario:
        return {"mensaje": "Si el correo existe, se ha generado un código de recuperación."}

    usuario_id = int(cast(int, usuario.id))
    token_str, expira_en = generate_reset_token()
    registro_token = TokenRecuperacion(
        usuario_id=usuario_id,
        codigo_o_token=token_str,
        expira_en=expira_en,
        usado=False,
    )
    db.add(registro_token)
    db.commit()

    return {
        "mensaje": "Código de recuperación generado (válido por 20 minutos).",
        "reset_token": token_str,
        "expira_en": expira_en.isoformat(),
    }


@router.post("/reset-password")
def restablecer_password(payload: RestablecerRequest, db: Session = Depends(get_db)):
    registro = (
        db.query(TokenRecuperacion)
        .filter(
            TokenRecuperacion.codigo_o_token == payload.token.strip(),
            TokenRecuperacion.usado == False,  # noqa: E712
        )
        .first()
    )
    expira_en = cast(Optional[datetime], registro.expira_en) if registro else None
    if not registro or expira_en is None or datetime.utcnow() > expira_en:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El token de recuperación es inválido o ya expiró.",
        )

    usuario_id = int(cast(int, registro.usuario_id))
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")

    setattr(usuario, "password_hash", hash_password(payload.nueva_password))
    setattr(registro, "usado", True)
    db.commit()

    return {"mensaje": "Contraseña actualizada correctamente."}