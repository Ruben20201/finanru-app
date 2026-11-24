import calendar
from datetime import date
from typing import Any, Dict, List, cast
from .models import Deuda, MetaEconomica, Transaccion, Usuario


def _to_float(valor: Any, default: float = 0.0) -> float:
    if valor is None:
        return default
    try:
        return float(valor)
    except (TypeError, ValueError):
        return default


def calcular_analitica_mensual(
    usuario: Usuario,
    transacciones: List[Transaccion],
    metas: List[MetaEconomica],
    deudas: List[Deuda],
    anio: int,
    mes: int,
    hoy: date | None = None,
) -> Dict[str, Any]:
    fecha_hoy: date = hoy if hoy is not None else date.today()

    tx_mes: List[Transaccion] = []
    for t in transacciones:
        fecha_tx = cast(date | None, t.fecha)
        if fecha_tx is not None and fecha_tx.year == anio and fecha_tx.month == mes:
            tx_mes.append(t)

    ingresos_mes: float = sum(
        _to_float(t.monto) for t in tx_mes if str(t.tipo_movimiento) == "INGRESO"
    )
    gastos_fijos: float = sum(
        _to_float(t.monto)
        for t in tx_mes
        if str(t.tipo_movimiento) == "GASTO" and str(t.clasificacion) == "FIJO"
    )
    gastos_casuales: float = sum(
        _to_float(t.monto)
        for t in tx_mes
        if str(t.tipo_movimiento) == "GASTO" and str(t.clasificacion) == "CASUAL"
    )
    total_gastos: float = sum(
        _to_float(t.monto) for t in tx_mes if str(t.tipo_movimiento) == "GASTO"
    )
    disponible_mes: float = round(ingresos_mes - total_gastos, 2)

    # 1. Ratio gastos fijos vs casuales
    if total_gastos > 0:
        pct_fijos: float = round((gastos_fijos / total_gastos) * 100.0, 1)
        pct_casuales: float = round((gastos_casuales / total_gastos) * 100.0, 1)
    else:
        pct_fijos = 0.0
        pct_casuales = 0.0

    # 2. Ritmo diario disponible hasta fin de mes
    dias_en_mes: int = int(calendar.monthrange(anio, mes)[1])
    if fecha_hoy.year == anio and fecha_hoy.month == mes:
        dias_restantes: int = max(dias_en_mes - fecha_hoy.day + 1, 1)
        dias_transcurridos: int = max(fecha_hoy.day, 1)
    else:
        dias_restantes = dias_en_mes
        dias_transcurridos = dias_en_mes

    ritmo_diario_disponible: float = round(disponible_mes / float(dias_restantes), 2)

    # 3. Detección de gastos hormiga / fugas (gastos casuales pequeños o frecuentes)
    casuales_tx: List[Transaccion] = [
        t
        for t in tx_mes
        if str(t.tipo_movimiento) == "GASTO" and str(t.clasificacion) == "CASUAL"
    ]
    gastos_hormiga: List[Transaccion] = [
        t for t in casuales_tx if _to_float(t.monto) <= 50000.0
    ]
    total_hormiga: float = round(sum(_to_float(t.monto) for t in gastos_hormiga), 2)

    # Agrupar gastos casuales por categoría/descripción para detectar fugas
    fugas_map: Dict[str, float] = {}
    for t in casuales_tx:
        categoria_str = str(t.categoria or "").strip()
        desc_str = str(t.descripcion or "Sin concepto").strip()
        clave = categoria_str if categoria_str else desc_str
        fugas_map[clave] = round(fugas_map.get(clave, 0.0) + _to_float(t.monto), 2)

    fugas_ordenadas = sorted(
        [{"concepto": k, "total": v} for k, v in fugas_map.items()],
        key=lambda x: float(x["total"]),
        reverse=True,
    )[:3]

    # 4. Proyección de cierre de mes (para el muñeco animado)
    proyeccion_gasto_total: float = round(
        (total_gastos / float(dias_transcurridos)) * float(dias_en_mes), 2
    )
    ingreso_base_usuario: float = _to_float(usuario.ingreso_mensual_base, 0.0)
    base_ingresos: float = ingresos_mes if ingresos_mes > 0 else ingreso_base_usuario
    proyeccion_balance: float = round(base_ingresos - proyeccion_gasto_total, 2)

    umbral_pct: float = _to_float(usuario.umbral_estado_verde_pct, 15.0)
    umbral_minimo: float = round(base_ingresos * (umbral_pct / 100.0), 2)

    if disponible_mes >= 0 and proyeccion_balance >= umbral_minimo:
        estado_muneco = "VERDE"
    elif disponible_mes >= 0:
        estado_muneco = "ALERTA"
    else:
        estado_muneco = "ROJO"

    total_faltante_metas: float = round(
        sum(
            max(_to_float(m.monto_objetivo) - _to_float(m.monto_ahorrado), 0.0)
            for m in metas
            if str(m.estado) == "ACTIVA"
        ),
        2,
    )
    total_deuda_pendiente: float = round(
        sum(
            max(_to_float(d.saldo_pendiente), 0.0)
            for d in deudas
            if str(d.estado) == "ACTIVA"
        ),
        2,
    )

    return {
        "periodo": f"{anio}-{mes:02d}",
        "ingresos_mes": round(ingresos_mes, 2),
        "total_gastos": round(total_gastos, 2),
        "disponible_mes": disponible_mes,
        "ratio_fijos_vs_casuales": {
            "gastos_fijos": round(gastos_fijos, 2),
            "gastos_casuales": round(gastos_casuales, 2),
            "pct_fijos": pct_fijos,
            "pct_casuales": pct_casuales,
        },
        "ritmo_diario": {
            "dias_restantes": dias_restantes,
            "ritmo_diario_disponible": ritmo_diario_disponible,
        },
        "gastos_hormiga_y_fugas": {
            "cantidad_movimientos_hormiga": len(gastos_hormiga),
            "total_hormiga": total_hormiga,
            "principales_fugas": fugas_ordenadas,
        },
        "proyeccion_cierre": {
            "proyeccion_gasto_total": proyeccion_gasto_total,
            "proyeccion_balance": proyeccion_balance,
            "estado_muneco": estado_muneco,
        },
        "resumen_metas_y_deudas": {
            "faltante_total_metas_verde": total_faltante_metas,
            "saldo_pendiente_deudas": total_deuda_pendiente,
        },
    }


def simular_compra(
    monto_compra: float,
    disponible_mes: float,
    total_faltante_metas: float,
    total_deuda_pendiente: float,
) -> Dict[str, Any]:
    """Simulador '¿Lo compro o no?' conectado a disponible, metas y deudas."""
    monto = _to_float(monto_compra)
    disp = _to_float(disponible_mes)
    faltante_metas = _to_float(total_faltante_metas)
    deuda_pendiente = _to_float(total_deuda_pendiente)

    nuevo_disponible: float = round(disp - monto, 2)
    pct_meta_equivalente: float = (
        round((monto / faltante_metas) * 100.0, 1) if faltante_metas > 0 else 0.0
    )
    pct_deuda_equivalente: float = (
        round((monto / deuda_pendiente) * 100.0, 1) if deuda_pendiente > 0 else 0.0
    )

    if nuevo_disponible < 0:
        recomendacion = "NO_CONVIENE"
        mensaje = "Este gasto dejaría tu disponible del mes en negativo."
    elif monto > disp * 0.25:
        recomendacion = "EVALUAR_CON_CALMA"
        mensaje = (
            "Consume más del 25% de tu disponible actual; considera postergarlo "
            "o abonar a tus metas/deudas."
        )
    else:
        recomendacion = "VIABLE"
        mensaje = "Cabe dentro de tu disponible actual sin comprometer el cierre del mes."

    return {
        "monto_compra": round(monto, 2),
        "nuevo_disponible_mes": nuevo_disponible,
        "impacto_metas_pct": pct_meta_equivalente,
        "impacto_deudas_pct": pct_deuda_equivalente,
        "recomendacion": recomendacion,
        "mensaje": mensaje,
    }