from datetime import datetime
import uuid
from zoneinfo import ZoneInfo

from almacen import crear_almacen
from catalogo import calcular_total_pedido, formatear_precio

TZ_AR = ZoneInfo("America/Argentina/Buenos_Aires")
ESTADOS_PEDIDO = {"recibido", "preparando", "enviado", "entregado", "cancelado"}


def crear_pedido(datos, ruta_excel="pedidos_pizzeria.xlsx"):
  telefono = str(datos.get("telefono") or "").strip()
  detalle = str(datos.get("detalle") or "").strip()
  modalidad = str(datos.get("modalidad") or "delivery").strip().lower()
  direccion = str(datos.get("direccion") or "").strip()
  cliente = str(datos.get("cliente") or "").strip() or f"Cliente {telefono}"
  total = datos.get("total")
  if total is None:
    total = calcular_total_pedido(detalle, modalidad=modalidad)

  if not telefono or not detalle:
    raise ValueError("El pedido necesita un teléfono y el detalle de las pizzas.")
  if not isinstance(total, int) or isinstance(total, bool) or total < 0:
    raise ValueError("No pude calcular el total de las pizzas del pedido.")
  if modalidad not in {"delivery", "retiro"}:
    raise ValueError("La modalidad debe ser delivery o retiro.")
  if modalidad == "delivery" and not direccion:
    raise ValueError("Falta la dirección para el delivery.")

  almacen = crear_almacen(ruta_excel)
  ids_existentes = {str(fila[0]) for _, fila in almacen.filas()}
  pedido_id = f"P-{uuid.uuid4().hex[:12].upper()}"
  while pedido_id in ids_existentes:
    pedido_id = f"P-{uuid.uuid4().hex[:12].upper()}"

  fecha = datetime.now(TZ_AR).strftime("%d-%m-%Y %H:%M")
  almacen.agregar([
      pedido_id,
      fecha,
      cliente,
      telefono,
      modalidad,
      detalle,
      direccion,
      total,
      "recibido",
  ])
  return pedido_id


def listar_pedidos(ruta_excel="pedidos_pizzeria.xlsx", activos=True):
  filas = crear_almacen(ruta_excel).filas()
  if activos:
    filas = [
        par
        for par in filas
        if str(par[1][8] or "").lower() not in {"entregado", "cancelado"}
    ]
  if not filas:
    return "📭 No hay pedidos para mostrar."

  lineas = ["🍕 *Pedidos:*"]
  for _, fila in filas[-30:]:
    detalle = str(fila[5] or "").replace("\n", " ").strip()
    direccion = f" — {fila[6]}" if fila[6] else ""
    lineas.append(
        f"• {fila[0]} | {fila[1]} | {fila[2]} ({fila[3]})\n"
        f"  {fila[4]}: {detalle}{direccion} | {_formato_total(fila[7])} | "
        f"{fila[8]}"
    )
  return "\n".join(lineas)


def _formato_total(total):
  if total is None:
    return "total pendiente"
  try:
    return formatear_precio(int(float(total)))
  except (TypeError, ValueError):
    return "total pendiente"


def consultar_pedido(pedido_id, telefono=None, ruta_excel="pedidos_pizzeria.xlsx"):
  pedido_id = str(pedido_id or "").strip().upper()
  telefono = str(telefono or "").strip()
  for _, fila in crear_almacen(ruta_excel).filas():
    if str(fila[0] or "").upper() != pedido_id:
      continue
    if telefono and str(fila[3] or "") != telefono:
      continue
    direccion = f"\n📍 Dirección: {fila[6]}" if fila[6] else ""
    return (
        f"🍕 *Pedido {fila[0]}* — {fila[8]}\n"
        f"Detalle: {fila[5]}\nTotal: {_formato_total(fila[7])}\n"
        f"Modalidad: {fila[4]}{direccion}"
    )
  return "No encontré ese pedido. Revisá el código y volvé a intentar."


def actualizar_estado_pedido(
    pedido_id, estado, ruta_excel="pedidos_pizzeria.xlsx", telefono=None
):
  pedido_id = str(pedido_id or "").strip().upper()
  estado = str(estado or "").strip().lower()
  telefono = str(telefono or "").strip()
  if estado not in ESTADOS_PEDIDO:
    raise ValueError(f"Estado inválido: {estado}")

  almacen = crear_almacen(ruta_excel)
  for numero, fila in almacen.filas():
    if str(fila[0] or "").upper() != pedido_id:
      continue
    if telefono and str(fila[3] or "") != telefono:
      continue
    estado_actual = str(fila[8] or "").lower()
    if estado_actual in {"entregado", "cancelado"}:
      return f"El pedido {pedido_id} ya está {fila[8]}."
    transiciones = {
        "recibido": {"preparando", "cancelado"},
        "preparando": {"enviado", "cancelado"},
        "enviado": {"entregado", "cancelado"},
    }
    if estado not in transiciones.get(estado_actual, set()):
      return f"No se puede cambiar el pedido de {estado_actual} a {estado}."
    if (
        telefono
        and estado == "cancelado"
        and str(fila[8] or "").lower() != "recibido"
    ):
      return "El pedido ya está en preparación; contactá al local para cancelarlo."
    almacen.actualizar(numero, {9: estado})
    return f"✅ Pedido {pedido_id}: estado actualizado a *{estado}*."
  return "No encontré ese pedido. Revisá el código y volvé a intentar."
