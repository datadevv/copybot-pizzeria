import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ_AR = ZoneInfo("America/Argentina/Buenos_Aires")


def _normalizar(texto):
  texto = unicodedata.normalize("NFD", (texto or "").lower().strip())
  texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
  return re.sub(r"\s+", " ", texto)


def _extraer_direccion(texto):
  match = re.search(
      r"\b(?:direcci[oó]n|domicilio)\s*[:=]\s*(.+)$",
      texto,
      flags=re.IGNORECASE,
  )
  return match.group(1).strip(" .") if match else ""


def _fecha_comando(normalizado):
  hoy = datetime.now(TZ_AR).date()
  relativas = {
      "hoy": hoy,
      "ayer": hoy - timedelta(days=1),
      "anteayer": hoy - timedelta(days=2),
      "mañana": hoy + timedelta(days=1),
      "manana": hoy + timedelta(days=1),
      "pasado mañana": hoy + timedelta(days=2),
      "pasado manana": hoy + timedelta(days=2),
  }
  for palabra, fecha in relativas.items():
    if re.search(rf"\b{re.escape(palabra)}\b", normalizado):
      return fecha.strftime("%d-%m-%Y")
  match = re.search(
      r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b",
      normalizado,
  )
  if match:
    dia, mes, anio = match.groups()
    anio = int(anio) if anio else hoy.year
    if anio < 100:
      anio += 2000
    return datetime(anio, int(mes), int(dia)).strftime("%d-%m-%Y")
  return ""


def interpretar_mensaje(texto):
  original = (texto or "").strip()
  normalizado = _normalizar(original)

  if not normalizado:
    return {"accion": "desconocido"}
  if normalizado in {
      "hola", "buenas", "buen dia", "buenos dias", "buenas tardes",
      "buenas noches", "menu", "menú", "inicio", "ayuda",
  }:
    return {"accion": "menu"}

  if re.search(r"\b(?:balance|recaudacion|recaudado|cuanto voy)\b", normalizado):
    return {"accion": "balance", "fecha": _fecha_comando(normalizado)}
  if re.search(
      r"\b(?:ventas?|pedidos?)\s+(?:(?:de|del)\s+)?"
      r"(?:realizadas?|entregadas?|entregados?|hoy|ayer)"
      r"(?:\s+(?:hoy|ayer))?\b",
      normalizado,
  ):
    return {
        "accion": "ventas_realizadas",
        "fecha": _fecha_comando(normalizado),
    }
  if re.search(
      r"\b(?:abrir|apertura)\b.*\b(?:cocina|dia|jornada)\b",
      normalizado,
  ):
    return {"accion": "abrir_dia", "fecha": _fecha_comando(normalizado)}
  if re.search(
      r"\b(?:cerrar|cierre)\b.*\b(?:cocina|dia|jornada)\b",
      normalizado,
  ):
    return {"accion": "cerrar_dia", "fecha": _fecha_comando(normalizado)}

  estado = re.fullmatch(
      r"(?:estado|consultar pedido)\s+(p-[a-f0-9]{6,12})", normalizado
  )
  if estado:
    return {"accion": "consultar", "pedido_id": estado.group(1).upper()}

  cancelar = re.fullmatch(
      r"(?:cancelar|anular)\s+(p-[a-f0-9]{6,12})", normalizado
  )
  if cancelar:
    return {"accion": "cancelar", "pedido_id": cancelar.group(1).upper()}

  if re.search(r"\b(?:pre\s*listas?|congeladas?)\b", normalizado):
    return {"accion": "no_disponible"}

  tiene_pizza = bool(
      re.search(
          r"\b(pizzas?|al horno|horno)\b",
          normalizado,
      )
  )
  if not tiene_pizza:
    return {"accion": "desconocido"}

  if re.search(
      r"\b(retiro|retirar|paso a buscar|voy a buscar|busco en el local)\b",
      normalizado,
  ):
    modalidad = "retiro"
  else:
    modalidad = "delivery"

  direccion = _extraer_direccion(original)
  nombre = ""
  match_nombre = re.search(
      r"\b(?:soy|nombre)\s*[:=]?\s*([A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]+?)(?=\s+(?:quiero|pedido|pizza|delivery|a domicilio)\b|$)",
      original,
      flags=re.IGNORECASE,
  )
  if match_nombre:
    nombre = match_nombre.group(1).strip()

  return {
      "accion": "pedido",
      "detalle": original,
      "modalidad": modalidad,
      "direccion": direccion,
      "cliente": nombre,
      "requiere_direccion": modalidad == "delivery" and not direccion,
  }
