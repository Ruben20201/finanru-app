from datetime import date, datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(120), nullable=False)
    email = Column(String(180), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    eslogan = Column(String(180), default="")

    # Perfil y demografía
    edad = Column(Integer, nullable=True)
    ocupacion = Column(String(80), default="General")
    aspiracion_principal = Column(Text, default="")
    ingreso_mensual_base = Column(Float, default=0.0)
    umbral_estado_verde_pct = Column(Float, default=15.0)

    # Token personal para atajos de voz (Siri en iPhone / futuro Android)
    voice_api_token = Column(String(120), unique=True, index=True, nullable=False)
    activo = Column(Boolean, default=True)
    creado_en = Column(DateTime(timezone=True), default=_utcnow)

    cuentas = relationship(
        "Cuenta", back_populates="usuario", cascade="all, delete-orphan"
    )
    transacciones = relationship(
        "Transaccion", back_populates="usuario", cascade="all, delete-orphan"
    )
    metas = relationship(
        "MetaEconomica", back_populates="usuario", cascade="all, delete-orphan"
    )
    deudas = relationship(
        "Deuda", back_populates="usuario", cascade="all, delete-orphan"
    )
    tokens_recuperacion = relationship(
        "TokenRecuperacion", back_populates="usuario", cascade="all, delete-orphan"
    )


class TokenRecuperacion(Base):
    __tablename__ = "tokens_recuperacion"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    codigo_o_token = Column(String(120), unique=True, index=True, nullable=False)
    expira_en = Column(DateTime(timezone=True), nullable=False)
    usado = Column(Boolean, default=False)
    creado_en = Column(DateTime(timezone=True), default=_utcnow)

    usuario = relationship("Usuario", back_populates="tokens_recuperacion")


class Cuenta(Base):
    """Dinero disponible: Efectivo, Nequi, Daviplata, Tarjetas/Bancos."""

    __tablename__ = "cuentas"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    nombre = Column(String(100), nullable=False)
    tipo_cuenta = Column(String(40), nullable=False)  # EFECTIVO | BILLETERA_DIGITAL | TARJETA_BANCO
    saldo_actual = Column(Float, default=0.0, nullable=False)
    activa = Column(Boolean, default=True)

    usuario = relationship("Usuario", back_populates="cuentas")
    transacciones = relationship("Transaccion", back_populates="cuenta")


class Transaccion(Base):
    """Ingresos (declarando origen) y Gastos (declarando medio de pago)."""

    __tablename__ = "transacciones"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    cuenta_id = Column(Integer, ForeignKey("cuentas.id"), nullable=True)

    fecha = Column(Date, default=date.today, index=True, nullable=False)
    tipo_movimiento = Column(String(20), nullable=False)  # INGRESO | GASTO
    clasificacion = Column(String(30), nullable=False)  # FIJO | CASUAL | INGRESO | ABONO_DEUDA | APORTE_META
    categoria = Column(String(80), default="General")
    origen_o_medio_pago = Column(String(80), default="EFECTIVO")
    descripcion = Column(String(220), nullable=False)
    monto = Column(Float, nullable=False)
    origen_registro = Column(String(30), default="MANUAL")  # MANUAL | FACTURA_OCR | SIRI_VOZ | ANDROID_VOZ
    creado_en = Column(DateTime(timezone=True), default=_utcnow)

    usuario = relationship("Usuario", back_populates="transacciones")
    cuenta = relationship("Cuenta", back_populates="transacciones")


class MetaEconomica(Base):
    """Bloque verde positivo: metas y sueños económicos."""

    __tablename__ = "metas_economicas"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    nombre = Column(String(140), nullable=False)
    categoria = Column(String(80), default="Ahorro")
    plazo_estimado = Column(String(80), default="6 meses")
    monto_objetivo = Column(Float, nullable=False)
    monto_ahorrado = Column(Float, default=0.0, nullable=False)
    estado = Column(String(25), default="ACTIVA")

    usuario = relationship("Usuario", back_populates="metas")


class Deuda(Base):
    """Deudas existentes: acreedor, tipo de deuda, plazo y cuánto falta por pagar."""

    __tablename__ = "deudas"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    acreedor = Column(String(140), nullable=False)
    tipo_deuda = Column(String(80), nullable=False)  # CREDITO_VEHICULO | TARJETA | PRESTAMO | CUOTAS | FAMILIAR
    plazo_meses = Column(Integer, default=12)
    monto_total = Column(Float, nullable=False)
    saldo_pendiente = Column(Float, nullable=False)
    cuota_mensual = Column(Float, default=0.0)
    estado = Column(String(25), default="ACTIVA")

    usuario = relationship("Usuario", back_populates="deudas")