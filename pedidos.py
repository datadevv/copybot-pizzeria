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
      None,
      "pendiente",
      None,
      None,
      None,
  ])
  return pedido_id


def obtener_pedido(pedido_id, ruta_excel="pedidos_pizzeria.xlsx"):
  pedido_id = str(pedido_id or "").strip().upper()
  for _, fila in crear_almacen(ruta_excel).filas():
    if str(fila[0] or "").upper() == pedido_id:
      return {
          "pedido_id": fila[0],
          "telefono": str(fila[3] or ""),
          "total": int(float(fila[7] or 0)),
          "estado": str(fila[8] or ""),
          "estado_pago": str(fila[10] or "pendiente"),
          "preference_id": str(fila[11] or ""),
          "payment_id": str(fila[12] or ""),
          "link_pago": str(fila[13] or ""),
      }
  return None


def guardar_preferencia_pago(
    pedido_id, preference_id, link_pago, ruta_excel="pedidos_pizzeria.xlsx"
):
  for numero, fila in crear_almacen(ruta_excel).filas():
    if str(fila[0] or "").upper() == str(pedido_id).strip().upper():
      crear_almacen(ruta_excel).actualizar(
          numero,
          {11: "pendiente", 12: preference_id, 14: link_pago},
      )
      return
  raise ValueError(f"No encontré el pedido {pedido_id}.")


def registrar_estado_pago(
    pedido_id, estado_pago, payment_id, ruta_excel="pedidos_pizzeria.xlsx"
):
  estados_validos = {"pendiente", "pagado", "rechazado", "reembolsado"}
  if estado_pago not in estados_validos:
    raise ValueError(f"Estado de pago inválido: {estado_pago}")
  for numero, fila in crear_almacen(ruta_excel).filas():
    if str(fila[0] or "").upper() != str(pedido_id).strip().upper():
      continue
    estado_actual = str(fila[10] or "pendiente").lower()
    if estado_actual == "pagado" and estado_pago != "reembolsado":
      return
    crear_almacen(ruta_excel).actualizar(
        numero, {11: estado_pago, 13: str(payment_id)}
    )
    return
  raise ValueError(f"No encontré el pedido {pedido_id}.")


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
        f"{fila[8]} | pago: {fila[10] or 'pendiente'}"
    )
  return "\n".join(lineas)


def _formato_total(total):
  if total is None:
    return "total pendiente"
  try:
    return formatear_precio(int(float(total)))
  except (TypeError, ValueError):
    return "total pendiente"


def _fecha_objetivo(fecha=None):
  if not fecha:
    return datetime.now(TZ_AR).date()
  if isinstance(fecha, datetime):
    return fecha.date()
  texto = str(fecha).strip()
  for formato in ("%d-%m-%Y", "%d-%m-%y", "%d/%m/%Y", "%d/%m/%y"):
    try:
      return datetime.strptime(texto, formato).date()
    except ValueError:
      continue
  raise ValueError(f"Fecha inválida: {texto}")


def _fecha_fila(valor):
  if isinstance(valor, datetime):
    return valor.date()
  texto = str(valor or "").strip()
  for formato in ("%d-%m-%Y %H:%M", "%d-%m-%y %H:%M", "%d-%m-%Y"):
    try:
      return datetime.strptime(texto, formato).date()
    except ValueError:
      continue
  return None


def _filas_pedidos(ruta_excel, fecha=None, campo_fecha=1):
  objetivo = _fecha_objetivo(fecha)
  return [
      (numero, fila)
      for numero, fila in crear_almacen(ruta_excel).filas()
      if _fecha_fila(fila[campo_fecha]) == objetivo
  ]


def abrir_dia(fecha=None, ruta_excel="pedidos_pizzeria.xlsx"):
  objetivo = _fecha_objetivo(fecha)
  fecha_texto = objetivo.strftime("%d-%m-%Y")
  filas = _filas_pedidos(ruta_excel, fecha_texto)
  lineas = [f"🌅 *Apertura de cocina ({fecha_texto}):*"]
  if not filas:
    lineas.append("Todavía no hay pedidos para este día.")
    return "\n".join(lineas)
  for _, fila in filas:
    detalle = str(fila[5] or "").replace("\n", " ").strip()
    direccion = f" — {fila[6]}" if fila[6] else ""
    lineas.append(
        f"• {fila[0]} | {fila[8]} | {fila[4]}: {detalle}{direccion} | "
        f"{_formato_total(fila[7])}"
    )
  return "\n".join(lineas)


def listar_ventas_realizadas(fecha=None, ruta_excel="pedidos_pizzeria.xlsx"):
  objetivo = _fecha_objetivo(fecha)
  fecha_texto = objetivo.strftime("%d-%m-%Y")
  filas = crear_almacen(ruta_excel).filas()
  ventas = []
  for _, fila in filas:
    if str(fila[8] or "").lower() != "entregado":
      continue
    fecha_venta = _fecha_fila(fila[9]) or _fecha_fila(fila[1])
    if fecha_venta == objetivo:
      ventas.append(fila)
  if not ventas:
    return f"💸 No hay ventas realizadas el {fecha_texto}."
  total = sum(int(float(fila[7] or 0)) for fila in ventas)
  lineas = [f"💸 *Ventas realizadas ({fecha_texto}):*"]
  for fila in ventas:
    lineas.append(
        f"• {fila[0]} — {fila[2]}: {fila[5]} | {_formato_total(fila[7])}"
    )
  lineas.append(f"\nTotal vendido: {formatear_precio(total)}")
  return "\n".join(lineas)


def consultar_balance(fecha=None, ruta_excel="pedidos_pizzeria.xlsx"):
  objetivo = _fecha_objetivo(fecha)
  fecha_texto = objetivo.strftime("%d-%m-%Y")
  filas = crear_almacen(ruta_excel).filas()
  ventas_dia = []
  pendientes_dia = []
  cancelados_dia = 0
  ventas_total = []
  pendientes_total = []
  for _, fila in filas:
    estado = str(fila[8] or "").lower()
    fecha_pedido = _fecha_fila(fila[1])
    fecha_venta = _fecha_fila(fila[9]) or fecha_pedido
    monto = int(float(fila[7] or 0))
    if estado == "entregado":
      ventas_total.append(monto)
      if fecha_venta == objetivo:
        ventas_dia.append(monto)
    elif estado == "cancelado":
      if fecha_pedido == objetivo:
        cancelados_dia += 1
    else:
      pendientes_total.append(monto)
      if fecha_pedido == objetivo:
        pendientes_dia.append(monto)

  return (
      f"💰 *Balance del día ({fecha_texto}):*\n"
      f"• Ventas entregadas: {len(ventas_dia)} "
      f"({_formato_total(sum(ventas_dia))})\n"
      f"• Pedidos pendientes: {len(pendientes_dia)} "
      f"({_formato_total(sum(pendientes_dia))})\n"
      f"• Cancelados: {cancelados_dia}\n\n"
      "📊 *Balance acumulado:*\n"
      f"• Ventas entregadas: {len(ventas_total)} "
      f"({_formato_total(sum(ventas_total))})\n"
      f"• Pedidos pendientes: {len(pendientes_total)} "
      f"({_formato_total(sum(pendientes_total))})"
  )


def cerrar_dia(fecha=None, ruta_excel="pedidos_pizzeria.xlsx"):
  objetivo = _fecha_objetivo(fecha)
  fecha_texto = objetivo.strftime("%d-%m-%Y")
  filas = crear_almacen(ruta_excel).filas()
  entregados = []
  pendientes = []
  cancelados = 0
  for _, fila in filas:
    estado = str(fila[8] or "").lower()
    if estado == "entregado":
      fecha_venta = _fecha_fila(fila[9]) or _fecha_fila(fila[1])
      if fecha_venta == objetivo:
        entregados.append(fila)
    elif estado == "cancelado":
      if _fecha_fila(fila[1]) == objetivo:
        cancelados += 1
    elif _fecha_fila(fila[1]) == objetivo:
      pendientes.append(fila)
  total = sum(int(float(fila[7] or 0)) for fila in entregados)
  lineas = [
      f"🌙 *Cierre de cocina ({fecha_texto}):*",
      f"• Pedidos entregados: {len(entregados)} "
      f"({_formato_total(total)})",
      f"• Pedidos pendientes: {len(pendientes)}",
      f"• Cancelados: {cancelados}",
  ]
  if pendientes:
    lineas.append("\n⚠️ *Pendientes de hoy:*")
    lineas.extend(f"  - {fila[0]} — {fila[5]}" for fila in pendientes)
  return "\n".join(lineas)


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
        f"Pago: {fila[10] or 'pendiente'}\n"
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
    cambios = {9: estado}
    if estado == "entregado":
      cambios[10] = datetime.now(TZ_AR).strftime("%d-%m-%Y %H:%M")
    almacen.actualizar(numero, cambios)
    return f"✅ Pedido {pedido_id}: estado actualizado a *{estado}*."
  return "No encontré ese pedido. Revisá el código y volvé a intentar."
