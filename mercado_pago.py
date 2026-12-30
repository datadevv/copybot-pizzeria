import hashlib
import hmac
import os
import re
import uuid

import requests


class MercadoPagoNoConfigurado(RuntimeError):
  pass


def _configuracion():
  access_token = os.getenv("MP_ACCESS_TOKEN", "").strip()
  webhook_secret = os.getenv("MP_WEBHOOK_SECRET", "").strip()
  base_url = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
  if not access_token and not webhook_secret and not base_url:
    raise MercadoPagoNoConfigurado(
        "Configura Mercado Pago y PUBLIC_BASE_URL para generar links."
    )
  if not access_token or not webhook_secret or not base_url:
    raise RuntimeError(
        "Falta MP_ACCESS_TOKEN, MP_WEBHOOK_SECRET o PUBLIC_BASE_URL."
    )
  if not base_url.startswith("https://"):
    raise RuntimeError("PUBLIC_BASE_URL debe usar HTTPS público.")
  return access_token, base_url


def crear_link_pago(pedido_id, total):
  access_token, base_url = _configuracion()
  respuesta = requests.post(
      "https://api.mercadopago.com/checkout/preferences",
      headers={
          "Authorization": f"Bearer {access_token}",
          "Content-Type": "application/json",
          "X-Idempotency-Key": str(uuid.uuid4()),
      },
      json={
          "items": [{
              "title": f"Pedido {pedido_id} - Pizzería",
              "quantity": 1,
              "currency_id": "ARS",
              "unit_price": total,
          }],
          "external_reference": str(pedido_id),
          "notification_url": f"{base_url}/webhooks/mercadopago",
      },
      timeout=20,
  )
  respuesta.raise_for_status()
  datos = respuesta.json()
  preference_id = datos.get("id")
  link_pago = datos.get("init_point")
  if not preference_id or not link_pago:
    raise ValueError("Mercado Pago no devolvió el link de pago.")
  return str(preference_id), str(link_pago)


def firma_webhook_valida(data_id, request_id, firma, secreto):
  if not data_id or not request_id or not firma or not secreto:
    return False
  partes = {}
  for parte in firma.split(","):
    clave, separador, valor = parte.strip().partition("=")
    if separador:
      partes[clave] = valor
  timestamp = partes.get("ts", "")
  firma_recibida = partes.get("v1", "")
  if not timestamp or not re.fullmatch(r"[a-fA-F0-9]{64}", firma_recibida):
    return False
  manifiesto = (
      f"id:{str(data_id).lower()};request-id:{request_id};ts:{timestamp};"
  )
  firma_esperada = hmac.new(
      secreto.encode("utf-8"),
      manifiesto.encode("utf-8"),
      hashlib.sha256,
  ).hexdigest()
  return hmac.compare_digest(firma_esperada, firma_recibida.lower())


def consultar_pago(payment_id):
  access_token, _ = _configuracion()
  respuesta = requests.get(
      f"https://api.mercadopago.com/v1/payments/{payment_id}",
      headers={"Authorization": f"Bearer {access_token}"},
      timeout=20,
  )
  respuesta.raise_for_status()
  return respuesta.json()


def interpretar_estado_pago(estado):
  return {
      "approved": "pagado",
      "refunded": "reembolsado",
      "charged_back": "reembolsado",
      "rejected": "rechazado",
      "cancelled": "rechazado",
      "pending": "pendiente",
      "in_process": "pendiente",
      "authorized": "pendiente",
  }.get(str(estado or "").lower(), "pendiente")
