import json
import os
from pathlib import Path
import re
import unicodedata


_DIRECTORIO = Path(__file__).resolve().parent
_ARCHIVO_LOCAL = _DIRECTORIO / "catalogo_pizzeria.json"
_ARCHIVO_EJEMPLO = _DIRECTORIO / "catalogo_pizzeria.example.json"
_CANTIDADES = {
    "un": 1,
    "uno": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
}
_ALIAS = {
    "jamon y morron": ("jamon y morrones",),
    "muzza": ("muzzarella", "mozzarella", "mozza"),
    "muzzarella": ("muzza", "muzzarella", "mozzarella", "mozza"),
    "fugazzetta": ("fugazzeta",),
}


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
  for clave, valor_predeterminado in (
      ("delivery_fee", 1500),
      ("delivery_fee_far", 2000),
  ):
    valor = catalogo.get(clave, valor_predeterminado)
    if not isinstance(valor, int) or isinstance(valor, bool) or valor < 0:
      raise ValueError(f"El valor de '{clave}' no es válido.")
    catalogo[clave] = valor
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


def formatear_precio(valor):
  return _precio(valor)


def _normalizar(texto):
  texto = unicodedata.normalize("NFD", str(texto).casefold())
  texto = "".join(
      caracter
      for caracter in texto
      if unicodedata.category(caracter) != "Mn"
  )
  return re.sub(r"\s+", " ", texto)


def _menciones_pizzas(detalle, catalogo):
  texto = _normalizar(detalle)
  menciones = []
  for indice_grupo, grupo in enumerate(catalogo["grupos_precios"]):
    for pizza in grupo["pizzas"]:
      nombre = _normalizar(pizza)
      alias = (nombre, *_ALIAS.get(nombre, ()))
      for variante in alias:
        patron = re.compile(
            rf"(?<!\w){re.escape(variante)}(?:s)?(?!\w)"
        )
        for match in patron.finditer(texto):
          menciones.append((match.start(), match.end(), indice_grupo))

  menciones.sort(key=lambda item: (item[0], -(item[1] - item[0])))
  filtradas = []
  for mencion in menciones:
    if filtradas and mencion[0] < filtradas[-1][1]:
      continue
    filtradas.append(mencion)

  cantidades = [0] * len(catalogo["grupos_precios"])
  anterior = 0
  patron_cantidad = re.compile(
      r"(?:^|[\s,;])(\d+|un|uno|una|dos|tres|cuatro|cinco|seis|"
      r"siete|ocho|nueve|diez)\s*(?:x\s*)?(?:de\s*)?$"
  )
  for inicio, fin, indice_grupo in filtradas:
    prefijo = texto[anterior:inicio]
    cantidad_match = patron_cantidad.search(prefijo)
    if cantidad_match:
      valor = cantidad_match.group(1)
      cantidad = int(valor) if valor.isdigit() else _CANTIDADES[valor]
    else:
      cantidad = 1
    cantidades[indice_grupo] += cantidad
    anterior = fin
  return cantidades


def calcular_total_pedido(detalle, catalogo=None, modalidad="delivery"):
  catalogo = _validar_catalogo(catalogo or cargar_catalogo())
  cantidades = _menciones_pizzas(detalle, catalogo)
  if not any(cantidades):
    return None

  total = 0
  for grupo, cantidad in zip(catalogo["grupos_precios"], cantidades):
    if not cantidad:
      continue
    costos = [0] * (cantidad + 1)
    for numero in range(1, cantidad + 1):
      costos[numero] = costos[numero - 1] + grupo["precio_unitario"]
      for unidades, precio in grupo["promociones"].items():
        unidades = int(unidades)
        if numero >= unidades:
          costos[numero] = min(costos[numero], costos[numero - unidades] + precio)
    total += costos[cantidad]
  if modalidad == "delivery":
    total += catalogo["delivery_fee"]
  return total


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
      "Las promos combinan variedades del mismo grupo de precio; el delivery "
      f"cuesta {_precio(catalogo['delivery_fee'])} (zona lejana: "
      f"{_precio(catalogo['delivery_fee_far'])}; el local ajusta el total).",
  ])
  return "\n".join(lineas)
