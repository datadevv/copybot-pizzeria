import hmac
import os
import threading

from flask import Flask, jsonify, request

from evolution import enviar_whatsapp, extraer_mensajes_nuevos
from parser_pedidos import interpretar_mensaje
from pedidos import (
    actualizar_estado_pedido,
    consultar_pedido,
    crear_pedido,
    listar_pedidos,
)

app = Flask(__name__)
LOCK = threading.Lock()

RUTA_PEDIDOS = os.getenv("RUTA_PEDIDOS", "pedidos_pizzeria.xlsx")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")


def _leer_autorizados():
  autorizados = set()
  for parte in os.getenv("REMITENTES_AUTORIZADOS", "").split(","):
    numero = "".join(c for c in parte if c.isdigit())
    if numero:
      autorizados.add(f"{numero}@s.whatsapp.net")
  return autorizados


REMITENTES_AUTORIZADOS = _leer_autorizados()
mensajes_vistos = set()


def menu_principal():
  return (
      "🍕 *¡Bienvenido/a a la pizzería!*\n\n"
      "Vendemos pizzas prelistas y pizzas recién hechas al horno, con delivery "
      "o retiro por el local.\n\n"
      "Para pedir, escribí en un solo mensaje qué pizzas y cantidades querés, "
      "si las querés *prelistas* o *al horno*, y la modalidad. Para delivery "
      "agregá `Dirección: calle y número`.\n\n"
      "Ejemplo: `Quiero 2 muzzarellas al horno, delivery. Dirección: San Martín 123`.\n"
      "El local confirma disponibilidad, precio y demora antes de preparar."
  )


def responder(remitente, texto):
  print(f"📨 Respuesta preparada para {remitente.split('@')[0]}.", flush=True)
  enviar_whatsapp(remitente, texto)


def comando_admin(remitente, texto):
  if remitente.lower() not in REMITENTES_AUTORIZADOS:
    return None

  partes = texto.strip().split()
  normalizado = " ".join(partes).lower()
  if normalizado in {"pedidos", "pedidos pendientes", "ver pedidos"}:
    return listar_pedidos(RUTA_PEDIDOS)

  estados = {
      "preparar": "preparando",
      "preparando": "preparando",
      "enviar": "enviado",
      "enviado": "enviado",
      "entregado": "entregado",
      "cancelar": "cancelado",
  }
  if len(partes) == 2 and partes[0].lower() in estados:
    pedido_id = partes[1]
    return actualizar_estado_pedido(
        pedido_id, estados[partes[0].lower()], ruta_excel=RUTA_PEDIDOS
    )
  return None


def procesar_mensajes(mensajes):
  for msg_id, texto, remitente in mensajes:
    if msg_id:
      if msg_id in mensajes_vistos:
        continue
      mensajes_vistos.add(msg_id)
      if len(mensajes_vistos) > 2000:
        mensajes_vistos.clear()

    try:
      resultado_admin = comando_admin(remitente, texto)
      if resultado_admin is not None:
        responder(remitente, resultado_admin)
        continue

      operacion = interpretar_mensaje(texto)
      accion = operacion.get("accion")
      if accion == "menu":
        respuesta = menu_principal()
      elif accion == "consultar":
        respuesta = consultar_pedido(
            operacion["pedido_id"], telefono=remitente.split("@")[0],
            ruta_excel=RUTA_PEDIDOS,
        )
      elif accion == "cancelar":
        respuesta = actualizar_estado_pedido(
            operacion["pedido_id"],
            "cancelado",
            ruta_excel=RUTA_PEDIDOS,
            telefono=remitente.split("@")[0],
        )
      elif accion == "pedido" and operacion["requiere_direccion"]:
        respuesta = (
            "¡Dale! Para registrar el delivery, mandame de nuevo el pedido "
            "completo e incluí `Dirección: calle y número`. "
            "También podés indicar `retiro` si pasás por el local."
        )
      elif accion == "pedido":
        pedido_id = crear_pedido(
            {
                **operacion,
                "telefono": remitente.split("@")[0],
            },
            ruta_excel=RUTA_PEDIDOS,
        )
        respuesta = (
            f"✅ Recibimos tu pedido *{pedido_id}*.\n"
            "El local va a confirmar disponibilidad, precio y tiempo de entrega. "
            "Para consultar el estado, escribí `estado "
            f"{pedido_id}`. Para cancelar antes de que se prepare, escribí "
            f"`cancelar {pedido_id}`."
        )
      else:
        respuesta = (
            "No pude identificar el pedido. Escribí *menú* para ver cómo pedir. "
            "Indicá pizzas y cantidades, prelistas o al horno, y delivery con "
            "dirección o retiro."
        )
      responder(remitente, respuesta)
    except Exception as error:
      print(f"⚠️ No se pudo procesar un mensaje: {error!r}", flush=True)
      responder(
          remitente,
          "⚠️ No pude registrar el pedido ahora. Probá de nuevo en unos minutos.",
      )
  return jsonify({"status": "ok"}), 200


@app.route("/")
def home():
  return "ok", 200


@app.route("/webhook", methods=["POST"])
def recibir_mensaje_whatsapp():
  if not WEBHOOK_SECRET:
    return jsonify(
        {"status": "error", "message": "webhook auth not configured"}
    ), 503
  recibido = request.headers.get("X-Webhook-Secret", "")
  if not hmac.compare_digest(
      recibido.encode("utf-8"), WEBHOOK_SECRET.encode("utf-8")
  ):
    return jsonify({"status": "error", "message": "unauthorized"}), 401
  payload = request.get_json(silent=True) or {}
  mensajes = extraer_mensajes_nuevos(payload)
  if not mensajes:
    return jsonify({"status": "ignored"}), 200
  with LOCK:
    return procesar_mensajes(mensajes)


if __name__ == "__main__":
  print("🍕 Servidor de pedidos de la pizzería escuchando Evolution API...", flush=True)
  app.run(host="0.0.0.0", port=5000, debug=False)
