import hashlib
import json
import os
import threading
from contextlib import contextmanager

import openpyxl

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
    "Fecha_entrega",
    "Estado_pago",
    "MP_preference_id",
    "MP_payment_id",
    "Link_pago",
]
COLUMNAS_ANTERIORES = COLUMNAS_PEDIDOS[:10]
COLUMNAS_BASE = COLUMNAS_PEDIDOS[:9]


@contextmanager
def _bloquear_archivo(ruta):
  import fcntl

  directorio = os.path.dirname(os.path.abspath(ruta))
  os.makedirs(directorio, exist_ok=True)
  with open(ruta + ".lock", "a+b") as archivo_lock:
    fcntl.flock(archivo_lock.fileno(), fcntl.LOCK_EX)
    try:
      yield
    finally:
      fcntl.flock(archivo_lock.fileno(), fcntl.LOCK_UN)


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
      longitud = None
      for cantidad in (len(COLUMNAS_ANTERIORES), len(COLUMNAS_BASE)):
        sufijo_valido = all(
            valor in (None, COLUMNAS_PEDIDOS[indice])
            for indice, valor in enumerate(
                encabezados[cantidad:], start=cantidad
            )
        )
        if (
            encabezados[:cantidad] == COLUMNAS_PEDIDOS[:cantidad]
            and sufijo_valido
        ):
          longitud = cantidad
          break
      if longitud is not None:
        for columna, encabezado in enumerate(
            COLUMNAS_PEDIDOS[longitud:], start=longitud + 1
        ):
          hoja.cell(1, columna).value = encabezado
        libro.save(self.ruta)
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
    with _bloquear_archivo(self.ruta):
      libro, hoja = self._abrir()
      resultado = []
      for numero in range(2, hoja.max_row + 1):
        fila = [
            hoja.cell(numero, col).value
            for col in range(1, len(COLUMNAS_PEDIDOS) + 1)
        ]
        if any(valor is not None for valor in fila):
          resultado.append((numero, fila))
      libro.close()
      return resultado

  def agregar(self, fila):
    with _bloquear_archivo(self.ruta):
      libro, hoja = self._abrir()
      hoja.append(fila)
      libro.save(self.ruta)
      libro.close()

  def actualizar(self, numero_fila, cambios):
    with _bloquear_archivo(self.ruta):
      libro, hoja = self._abrir()
      for columna, valor in cambios.items():
        hoja.cell(numero_fila, columna).value = valor
      libro.save(self.ruta)
      libro.close()


_PLANILLAS = {}
_PLANILLAS_LOCK = threading.Lock()


class _AlmacenSheets:
  def __init__(self, ruta):
    self.titulo = os.path.splitext(os.path.basename(ruta))[0] or "pedidos"

  @classmethod
  def _planilla(cls):
    import gspread

    sheet_id = os.environ["GOOGLE_SHEET_ID"]
    credenciales_json = os.environ["GOOGLE_CREDENTIALS_JSON"]
    clave = (sheet_id, hashlib.sha256(credenciales_json.encode()).hexdigest())
    with _PLANILLAS_LOCK:
      if clave not in _PLANILLAS:
        credenciales = json.loads(credenciales_json)
        cliente = gspread.service_account_from_dict(credenciales)
        _PLANILLAS[clave] = cliente.open_by_key(sheet_id)
      return _PLANILLAS[clave]

  def _hoja(self):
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
    elif valores != COLUMNAS_PEDIDOS:
      longitud = None
      for cantidad in (len(COLUMNAS_ANTERIORES), len(COLUMNAS_BASE)):
        sufijo_valido = all(
            valor == COLUMNAS_PEDIDOS[indice]
            for indice, valor in enumerate(valores[cantidad:], start=cantidad)
        )
        if valores[:cantidad] == COLUMNAS_PEDIDOS[:cantidad] and sufijo_valido:
          longitud = cantidad
          break
      if longitud is not None:
        for columna, encabezado in enumerate(
            COLUMNAS_PEDIDOS[longitud:], start=longitud + 1
        ):
          hoja.update_cell(1, columna, encabezado)
      elif valores[:len(COLUMNAS_PEDIDOS)] != COLUMNAS_PEDIDOS:
        raise ValueError(
            f"La pestaña {self.titulo} no tiene el formato de pedidos esperado."
        )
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


def crear_almacen(ruta_excel=None):
  ruta = str(ruta_excel or "pedidos_pizzeria.xlsx")
  if os.getenv("GOOGLE_SHEET_ID") and os.getenv("GOOGLE_CREDENTIALS_JSON"):
    return _AlmacenSheets(ruta)
  return _AlmacenExcel(ruta)
