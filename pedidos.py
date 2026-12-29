from datetime import datetime
import json
import os
import uuid
from zoneinfo import ZoneInfo

import openpyxl

TZ_AR = ZoneInfo("America/Argentina/Buenos_Aires")
COLUMNAS_PEDIDOS = [
    "Pedido",
    "Fecha",
    "Cliente",
    "Telefono",
    "Modalidad",
    "Detalle",
    "Direccion",
    "Total",
    "Estado",
]
ESTADOS_PEDIDO = {"recibido", "preparando", "enviado", "entregado", "cancelado"}


class _AlmacenExcel:
  def __init__(self, ruta):
    self.ruta = ruta

  def _abrir(self):
    if not os.path.exists(self.ruta):
      libro = openpyxl.Workbook()
      hoja = libro.active
      hoja.title = "Pedidos"
      hoja.append(COLUMNAS_PEDIDOS)
      libro.save(self.ruta)
      return libro, hoja

    libro = openpyxl.load_workbook(self.ruta)
    hoja = libro.active
    encabezados = [
        hoja.cell(1, col).value
        for col in range(1, len(COLUMNAS_PEDIDOS) + 1)
    ]
    if encabezados != COLUMNAS_PEDIDOS:
      raise ValueError(
          f"El archivo {self.ruta} no tiene el formato de pedidos esperado."
      )
    return libro, hoja

  def filas(self):
    _, hoja = self._abrir()
    resultado = []
    for numero in range(2, hoja.max_row + 1):
      fila = [
          hoja.cell(numero, col).value
          for col in range(1, len(COLUMNAS_PEDIDOS) + 1)
      ]
      if any(valor is not None for valor in fila):
        resultado.append((numero, fila))
    return resultado

  def agregar(self, fila):
    libro, hoja = self._abrir()
    hoja.append(fila)
    libro.save(self.ruta)

  def actualizar(self, numero_fila, cambios):
    libro, hoja = self._abrir()
    for columna, valor in cambios.items():
      hoja.cell(numero_fila, columna).value = valor
    libro.save(self.ruta)


class _AlmacenSheets:
  _planilla_cache = None
  _hojas_cache = {}

  def __init__(self, ruta):
    self.titulo = os.path.splitext(os.path.basename(ruta))[0] or "pedidos"

  @classmethod
  def _planilla(cls):
    if cls._planilla_cache is None:
      import gspread

      credenciales = json.loads(os.environ["GOOGLE_CREDENTIALS_JSON"])
      cliente = gspread.service_account_from_dict(credenciales)
      cls._planilla_cache = cliente.open_by_key(os.environ["GOOGLE_SHEET_ID"])
    return cls._planilla_cache

  def _hoja(self):
    if self.titulo in self._hojas_cache:
      return self._hojas_cache[self.titulo]

    import gspread

    planilla = self._planilla()
    try:
      hoja = planilla.worksheet(self.titulo)
    except gspread.WorksheetNotFound:
      hoja = planilla.add_worksheet(
          title=self.titulo, rows=1000, cols=len(COLUMNAS_PEDIDOS)
      )
      hoja.append_row(COLUMNAS_PEDIDOS, value_input_option="RAW")

    valores = hoja.row_values(1)
    if not valores:
      hoja.append_row(COLUMNAS_PEDIDOS, value_input_option="RAW")
    elif valores[:len(COLUMNAS_PEDIDOS)] != COLUMNAS_PEDIDOS:
      raise ValueError(
          f"La pestaña {self.titulo} no tiene el formato de pedidos esperado."
      )
    self._hojas_cache[self.titulo] = hoja
    return hoja

  def filas(self):
    valores = self._hoja().get_all_values()
    resultado = []
    for numero, fila in enumerate(valores[1:], start=2):
      fila = (list(fila) + [""] * len(COLUMNAS_PEDIDOS))[
          :len(COLUMNAS_PEDIDOS)
      ]
      if not any(str(valor).strip() for valor in fila):
        continue
      fila = [valor if valor != "" else None for valor in fila]
      try:
        if fila[7] is not None:
          fila[7] = int(float(fila[7]))
      except (TypeError, ValueError):
        pass
      resultado.append((numero, fila))
    return resultado

  def agregar(self, fila):
    self._hoja().append_row(fila, value_input_option="RAW")

  def actualizar(self, numero_fila, cambios):
    hoja = self._hoja()
    actualizaciones = []
    for columna, valor in cambios.items():
      celda = openpyxl.utils.get_column_letter(columna) + str(numero_fila)
      actualizaciones.append({"range": celda, "values": [[valor]]})
    hoja.batch_update(actualizaciones, value_input_option="RAW")


def _almacen(ruta_excel=None):
  ruta = str(ruta_excel or "pedidos_pizzeria.xlsx")
  if os.getenv("GOOGLE_SHEET_ID") and os.getenv("GOOGLE_CREDENTIALS_JSON"):
    return _AlmacenSheets(ruta)
  return _AlmacenExcel(ruta)


def crear_pedido(datos, ruta_excel="pedidos_pizzeria.xlsx"):
  telefono = str(datos.get("telefono") or "").strip()
  detalle = str(datos.get("detalle") or "").strip()
  modalidad = str(datos.get("modalidad") or "delivery").strip().lower()
  direccion = str(datos.get("direccion") or "").strip()
  cliente = str(datos.get("cliente") or "").strip() or f"Cliente {telefono}"

  if not telefono or not detalle:
    raise ValueError("El pedido necesita un teléfono y el detalle de las pizzas.")
  if modalidad not in {"delivery", "retiro"}:
    raise ValueError("La modalidad debe ser delivery o retiro.")
  if modalidad == "delivery" and not direccion:
    raise ValueError("Falta la dirección para el delivery.")

  almacen = _almacen(ruta_excel)
  ids_existentes = {str(fila[0]) for _, fila in almacen.filas()}
  pedido_id = f"P-{uuid.uuid4().hex[:6].upper()}"
  while pedido_id in ids_existentes:
    pedido_id = f"P-{uuid.uuid4().hex[:6].upper()}"

  fecha = datetime.now(TZ_AR).strftime("%d-%m-%Y %H:%M")
  almacen.agregar([
      pedido_id,
      fecha,
      cliente,
      telefono,
      modalidad,
      detalle,
      direccion,
      None,
      "recibido",
  ])
  return pedido_id


def listar_pedidos(ruta_excel="pedidos_pizzeria.xlsx", activos=True):
  filas = _almacen(ruta_excel).filas()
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
        f"  {fila[4]}: {detalle}{direccion} | {fila[8]}"
    )
  return "\n".join(lineas)


def consultar_pedido(pedido_id, telefono=None, ruta_excel="pedidos_pizzeria.xlsx"):
  pedido_id = str(pedido_id or "").strip().upper()
  telefono = str(telefono or "").strip()
  for _, fila in _almacen(ruta_excel).filas():
    if str(fila[0] or "").upper() != pedido_id:
      continue
    if telefono and str(fila[3] or "") != telefono:
      continue
    direccion = f"\n📍 Dirección: {fila[6]}" if fila[6] else ""
    return (
        f"🍕 *Pedido {fila[0]}* — {fila[8]}\n"
        f"Detalle: {fila[5]}\nModalidad: {fila[4]}{direccion}\n"
        "El local confirma el precio y el tiempo de preparación."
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

  for numero, fila in _almacen(ruta_excel).filas():
    if str(fila[0] or "").upper() != pedido_id:
      continue
    if telefono and str(fila[3] or "") != telefono:
      continue
    if str(fila[8] or "").lower() in {"entregado", "cancelado"}:
      return f"El pedido {pedido_id} ya está {fila[8]}."
    if (
        telefono
        and estado == "cancelado"
        and str(fila[8] or "").lower() != "recibido"
    ):
      return "El pedido ya está en preparación; contactá al local para cancelarlo."
    _almacen(ruta_excel).actualizar(numero, {9: estado})
    return f"✅ Pedido {pedido_id}: estado actualizado a *{estado}*."
  return "No encontré ese pedido. Revisá el código y volvé a intentar."
