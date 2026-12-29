import json
import os

import requests

from catalogo import cargar_catalogo

ACCIONES = {
    "menu",
    "pedido",
    "consultar",
    "cancelar",
    "balance",
    "ventas_realizadas",
    "abrir_dia",
    "cerrar_dia",
    "no_disponible",
    "desconocido",
}

_INSTRUCCIONES = """
Interpretas mensajes para una pizzería argentina. Devuelve únicamente JSON
con la forma {"accion": "...", "fecha": "...", "pedido_id": "...",
"modalidad": "...", "direccion": "...", "cliente": "..."}.
Acciones válidas: menu, pedido, consultar, cancelar, balance,
ventas_realizadas, abrir_dia, cerrar_dia, no_disponible, desconocido.
Usa pedido solo si el mensaje pide pizzas al horno; usa no_disponible para
pizzas prelistas/congeladas. En pedidos, conserva la variedad y cantidad
solicitadas; modalidad debe ser delivery o retiro. Si falta dirección para
delivery, deja direccion vacía. Consultas de estado/cancelación llevan el
código literal P- seguido de 6 a 12 caracteres hexadecimales. Nunca inventes
un pedido ni un código. Las fechas relativas son hoy/ayer/mañana en formato
DD-MM-YYYY; si no hay fecha explícita, usa cadena vacía.
"""

_ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "accion": {"type": "STRING", "enum": sorted(ACCIONES)},
        "fecha": {"type": "STRING"},
        "pedido_id": {"type": "STRING"},
        "modalidad": {"type": "STRING", "enum": ["delivery", "retiro", ""]},
        "direccion": {"type": "STRING"},
        "cliente": {"type": "STRING"},
    },
    "required": ["accion", "fecha", "pedido_id", "modalidad", "direccion", "cliente"],
}


def _modelos():
  lista = os.getenv("GEMINI_MODELS", "").strip()
  if lista:
    return [modelo.strip() for modelo in lista.split(",") if modelo.strip()]
  return [os.getenv("GEMINI_MODEL", "").strip() or "gemini-2.0-flash"]


def interpretar_con_ia(texto):
  api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
  if not api_key:
    return None

  variedades = [
      pizza
      for grupo in cargar_catalogo()["grupos_precios"]
      for pizza in grupo["pizzas"]
  ]
  instrucciones = _INSTRUCCIONES + (
      "\nVariedades del menú: " + ", ".join(variedades) + "."
  )
  payload = {
      "systemInstruction": {"parts": [{"text": instrucciones}]},
      "contents": [{"role": "user", "parts": [{"text": texto}]}],
      "generationConfig": {
          "responseMimeType": "application/json",
          "responseSchema": _ESQUEMA,
      },
  }
  for modelo in _modelos():
    try:
      respuesta = requests.post(
          "https://generativelanguage.googleapis.com/v1beta/"
          f"models/{modelo}:generateContent",
          headers={"x-goog-api-key": api_key},
          json=payload,
          timeout=20,
      )
      respuesta.raise_for_status()
      candidatos = respuesta.json().get("candidates") or []
      partes = (candidatos[0].get("content") or {}).get("parts") or []
      contenido = next(
          (parte.get("text") for parte in partes if parte.get("text")), None
      )
      if not contenido:
        raise ValueError("Gemini no devolvió contenido.")
      operacion = json.loads(contenido)
      if not isinstance(operacion, dict):
        raise ValueError("Gemini devolvió un resultado inválido.")
      accion = operacion.get("accion")
      if accion not in ACCIONES:
        raise ValueError("Gemini devolvió una acción inválida.")
      if accion == "pedido":
        operacion["detalle"] = texto
        if operacion.get("modalidad") not in {"delivery", "retiro"}:
          operacion["modalidad"] = "delivery"
        operacion["requiere_direccion"] = (
            operacion["modalidad"] == "delivery"
            and not str(operacion.get("direccion") or "").strip()
        )
      return operacion
    except (
        requests.RequestException,
        ValueError,
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
    ) as error:
      print(f"⚠️ Gemini ({modelo}) no interpretó el mensaje: {error!r}", flush=True)
  return None
