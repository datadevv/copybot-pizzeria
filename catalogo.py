import json
import os
from pathlib import Path


_DIRECTORIO = Path(__file__).resolve().parent
_ARCHIVO_LOCAL = _DIRECTORIO / "catalogo_pizzeria.json"
_ARCHIVO_EJEMPLO = _DIRECTORIO / "catalogo_pizzeria.example.json"


def _validar_catalogo(catalogo):
  if not isinstance(catalogo, dict) or not isinstance(
      catalogo.get("grupos_precios"), list
  ):
    raise ValueError("El catálogo debe tener una lista 'grupos_precios'.")

  nombres = set()
  for grupo in catalogo["grupos_precios"]:
    if not isinstance(grupo, dict):
      raise ValueError("Cada grupo de precios debe ser un objeto.")
    nombre = str(grupo.get("nombre") or "").strip()
    pizzas = grupo.get("pizzas")
    precio = grupo.get("precio_unitario")
    promos = grupo.get("promociones")
    if not nombre or not isinstance(pizzas, list) or not pizzas:
      raise ValueError("Cada grupo necesita nombre y al menos una pizza.")
    if not isinstance(precio, int) or isinstance(precio, bool) or precio <= 0:
      raise ValueError(f"El precio unitario del grupo {nombre} no es válido.")
    if not isinstance(promos, dict):
      raise ValueError(f"Las promociones del grupo {nombre} no son válidas.")
    for pizza in pizzas:
      if not isinstance(pizza, str) or not pizza.strip():
        raise ValueError(f"Hay un nombre de pizza inválido en {nombre}.")
      clave = pizza.strip().casefold()
      if clave in nombres:
        raise ValueError(f"La pizza {pizza} está repetida en el catálogo.")
      nombres.add(clave)
    for cantidad, precio_promo in promos.items():
      try:
        cantidad_num = int(cantidad)
      except (TypeError, ValueError) as error:
        raise ValueError(f"Cantidad de promo inválida en {nombre}.") from error
      if cantidad_num < 2 or str(cantidad_num) != str(cantidad):
        raise ValueError(f"Cantidad de promo inválida en {nombre}.")
      if (
          not isinstance(precio_promo, int)
          or isinstance(precio_promo, bool)
          or precio_promo <= 0
      ):
        raise ValueError(f"Precio de promo inválido en {nombre}.")
  return catalogo


def cargar_catalogo(ruta=None):
  ruta_configurada = ruta or os.getenv("RUTA_CATALOGO")
  if ruta_configurada:
    archivo = Path(ruta_configurada).expanduser()
  elif _ARCHIVO_LOCAL.exists():
    archivo = _ARCHIVO_LOCAL
  else:
    archivo = _ARCHIVO_EJEMPLO
  try:
    with archivo.open(encoding="utf-8") as contenido:
      catalogo = json.load(contenido)
  except FileNotFoundError as error:
    raise FileNotFoundError(
        f"No encontré el catálogo de precios: {archivo}"
    ) from error
  except json.JSONDecodeError as error:
    raise ValueError(
        f"El catálogo {archivo} no contiene JSON válido: {error}"
    ) from error
  return _validar_catalogo(catalogo)


def _precio(valor):
  return f"${valor:,}".replace(",", ".")


def formatear_menu(catalogo=None):
  catalogo = _validar_catalogo(catalogo or cargar_catalogo())
  lineas = ["🍕 *Pizzas al horno*"]
  for grupo in catalogo["grupos_precios"]:
    lineas.append("")
    lineas.extend(
        f"• {pizza} — {_precio(grupo['precio_unitario'])} c/u"
        for pizza in grupo["pizzas"]
    )
    promociones = sorted(
        grupo["promociones"].items(), key=lambda promo: int(promo[0])
    )
    if promociones:
      ofertas = [
          f"{cantidad} por {_precio(precio)}"
          for cantidad, precio in promociones
      ]
      lineas.append(
          f"Promo ({grupo['nombre']}): " + " · ".join(ofertas)
      )
  lineas.extend([
      "",
      "Para pedir, escribí las variedades y cantidades, y elegí delivery o "
      "retiro. Para delivery agregá `Dirección: calle y número`.",
      "El local confirma el total y el tiempo de preparación.",
  ])
  return "\n".join(lineas)
