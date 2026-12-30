import hmac
import os
import threading

from flask import Flask, jsonify, request

from catalogo import calcular_total_pedido, formatear_menu, formatear_precio
from evolution import enviar_whatsapp, extraer_mensajes_nuevos
from mercado_pago import (
    MercadoPagoNoConfigurado,
    consultar_pago,
    crear_link_pago,
    firma_webhook_valida,
    interpretar_estado_pago,
)
from parser_ia import interpretar_con_ia
from parser_pedidos import interpretar_mensaje
from pedidos import (
    actualizar_estado_pedido,
    abrir_dia,
    cerrar_dia,
    consultar_balance,
    consultar_pedido,
    crear_pedido,
    guardar_preferencia_pago,
    listar_pedidos,
    listar_ventas_realizadas,
    obtener_pedido,
    registrar_estado_pago,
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
  return "🍕 *¡Bienvenido/a a la pizzería!*\n\n" + formatear_menu()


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

  if len(partes) == 2 and partes[0].lower() in {"link", "pago"}:
    pedido = obtener_pedido(partes[1], RUTA_PEDIDOS)
    if not pedido:
      return "No encontré ese pedido."
    if pedido["estado_pago"] == "pagado":
      return f"El pedido {pedido['pedido_id']} ya figura pagado."
    if pedido["estado"] in {"entregado", "cancelado"}:
      return "No genero links para pedidos entregados o cancelados."
    try:
      preference_id, link_pago = crear_link_pago(
          pedido["pedido_id"], pedido["total"]
      )
      guardar_preferencia_pago(
          pedido["pedido_id"], preference_id, link_pago, RUTA_PEDIDOS
      )
    except Exception as error:
      print(f"⚠️ No se pudo crear el link de pago: {error!r}", flush=True)
      return "No pude generar el link. Revisá la configuración de Mercado Pago."
    responder(
        f"{pedido['telefono']}@s.whatsapp.net",
        f"💳 Link actualizado para el pedido {pedido['pedido_id']} "
        f"(${pedido['total']:,}). Pagá acá: {link_pago}".replace(",", "."),
    )
    return f"✅ Envié un link nuevo para {pedido['pedido_id']}."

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
  errores = 0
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
      if operacion.get("accion") == "desconocido":
        interpretacion_ia = interpretar_con_ia(texto)
        if interpretacion_ia:
          operacion = interpretacion_ia
      accion = operacion.get("accion")
      if accion in {
          "balance", "ventas_realizadas", "abrir_dia", "cerrar_dia"
      }:
        if remitente.lower() not in REMITENTES_AUTORIZADOS:
          respuesta = "Ese comando está disponible solo para el equipo del local."
        else:
          fecha = operacion.get("fecha") or None
          comandos_dia = {
              "balance": consultar_balance,
              "ventas_realizadas": listar_ventas_realizadas,
              "abrir_dia": abrir_dia,
              "cerrar_dia": cerrar_dia,
          }
          respuesta = comandos_dia[accion](fecha, ruta_excel=RUTA_PEDIDOS)
        responder(remitente, respuesta)
        continue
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
      elif accion == "no_disponible":
        respuesta = (
            "Por ahora solo trabajamos pizzas al horno. Escribí *menú* para "
            "ver las variedades y precios."
        )
      elif accion == "pedido":
        total = calcular_total_pedido(
            operacion["detalle"], modalidad=operacion["modalidad"]
        )
        if total is None:
          respuesta = (
              "No pude reconocer las variedades del pedido. Escribí *menú* y "
              "volvé a enviarlo con el nombre de cada pizza."
          )
          responder(remitente, respuesta)
          continue
        pedido_id = crear_pedido(
            {
                **operacion,
                "telefono": remitente.split("@")[0],
                "total": total,
            },
            ruta_excel=RUTA_PEDIDOS,
        )
        link_pago = ""
        try:
          preference_id, link_pago = crear_link_pago(pedido_id, total)
          guardar_preferencia_pago(
              pedido_id, preference_id, link_pago, RUTA_PEDIDOS
          )
        except MercadoPagoNoConfigurado:
          pass
        except Exception as error:
          print(
              f"⚠️ Pedido {pedido_id} guardado, pero falló el link de pago: "
              f"{error!r}",
              flush=True,
          )
        aviso_delivery = (
            " El total incluye $1.500 de envío; si la zona es lejana, el local "
            "te confirma el ajuste a $2.000."
            if operacion["modalidad"] == "delivery"
            else ""
        )
        respuesta = (
            f"✅ Recibimos tu pedido *{pedido_id}*.\n"
            f"Total: {formatear_precio(total)}.{aviso_delivery} "
            + (
                f"\n💳 Para pagar: {link_pago}"
                if link_pago
                else "\nEl local te enviará el link de pago."
            )
            + "\nEl local confirma disponibilidad y tiempo de preparación. "
            "Para consultar el estado, escribí `estado "
            f"{pedido_id}`. Para cancelar antes de que se prepare, escribí "
            f"`cancelar {pedido_id}`."
        )
      else:
        respuesta = (
            "No pude identificar el pedido. Escribí *menú* para ver cómo pedir. "
            "Indicá pizzas al horno y cantidades, con delivery y dirección o "
            "retiro."
        )
      responder(remitente, respuesta)
    except Exception as error:
      errores += 1
      if msg_id:
        mensajes_vistos.discard(msg_id)
      print(f"⚠️ No se pudo procesar un mensaje: {error!r}", flush=True)
      responder(
          remitente,
          "⚠️ No pude registrar el pedido ahora. Probá de nuevo en unos minutos.",
      )
  if errores:
    return jsonify({"status": "error", "failed_messages": errores}), 500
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
  if not isinstance(payload, dict):
    payload = {}
  mensajes = extraer_mensajes_nuevos(payload)
  if not mensajes:
    return jsonify({"status": "ignored"}), 200
  with LOCK:
    return procesar_mensajes(mensajes)


@app.route("/webhooks/mercadopago", methods=["POST"])
def recibir_notificacion_mercado_pago():
  secreto = os.getenv("MP_WEBHOOK_SECRET", "").strip()
  if not secreto:
    return jsonify(
        {"status": "error", "message": "payment webhook not configured"}
    ), 503

  payload = request.get_json(silent=True) or {}
  if not isinstance(payload, dict):
    payload = {}
  data_id = request.args.get("data.id")
  if not data_id:
    data = payload.get("data")
    if isinstance(data, dict):
      data_id = data.get("id")
  tipo = request.args.get("type") or payload.get("type")
  if tipo != "payment" or not data_id:
    return jsonify({"status": "ignored"}), 200

  firma = request.headers.get("x-signature", "")
  request_id = request.headers.get("x-request-id", "")
  if not firma_webhook_valida(data_id, request_id, firma, secreto):
    return jsonify({"status": "error", "message": "unauthorized"}), 401

  try:
    pago = consultar_pago(data_id)
    if not isinstance(pago, dict):
      raise ValueError("Mercado Pago devolvió un pago inválido.")
    pedido_id = str(pago.get("external_reference") or "").strip().upper()
    pedido = obtener_pedido(pedido_id, RUTA_PEDIDOS)
    if not pedido:
      return jsonify({"status": "error", "message": "unknown order"}), 404
    monto_pagado = round(float(pago.get("transaction_amount", 0)) * 100)
    if (
        monto_pagado != pedido["total"] * 100
        or str(pago.get("currency_id") or "") != "ARS"
    ):
      return jsonify({"status": "error", "message": "amount mismatch"}), 409
    registrar_estado_pago(
        pedido_id,
        interpretar_estado_pago(pago.get("status")),
        str(pago.get("id") or data_id),
        RUTA_PEDIDOS,
    )
  except Exception as error:
    print(
        f"⚠️ No se pudo verificar el pago de Mercado Pago: {error!r}",
        flush=True,
    )
    return jsonify({"status": "error", "message": "payment verification failed"}), 502
  return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
  print("🍕 Servidor de pedidos de la pizzería escuchando Evolution API...", flush=True)
  if os.getenv("GOOGLE_SHEET_ID") and os.getenv("GOOGLE_CREDENTIALS_JSON"):
    print("📊 Los pedidos se guardan en Google Sheets.", flush=True)
  else:
    print(
        "📊 Los pedidos se guardan en Excel: "
        f"{os.path.abspath(RUTA_PEDIDOS)}",
        flush=True,
    )
  app.run(host="0.0.0.0", port=5000, debug=False)
