import os
import unittest
from unittest.mock import Mock, patch

from catalogo import calcular_total_pedido, cargar_catalogo, formatear_menu
from evolution import extraer_mensajes_nuevos
from parser_pedidos import interpretar_mensaje
from parser_ia import interpretar_con_ia
from servidor_whatsapp import app


class CatalogoTests(unittest.TestCase):
  def test_local_parser_recognizes_internal_day_commands(self):
    self.assertEqual(interpretar_mensaje("balance del día")["accion"], "balance")
    self.assertEqual(
        interpretar_mensaje("ventas realizadas")["accion"],
        "ventas_realizadas",
    )
    self.assertEqual(interpretar_mensaje("abrir cocina")["accion"], "abrir_dia")
    self.assertEqual(
        interpretar_mensaje("cerrar día")["accion"], "cerrar_dia"
    )
    self.assertTrue(
        interpretar_mensaje("balance de ayer")["fecha"]
    )

  def test_ai_fallback_tries_configured_models_in_order(self):
    respuesta = Mock()
    respuesta.json.return_value = {
        "candidates": [{
            "content": {
                "parts": [{
                    "text": (
                        '{"accion":"balance","fecha":"","pedido_id":"",'
                        '"modalidad":"","direccion":"","cliente":""}'
                    )
                }]
            }
        }]
    }
    with (
        patch.dict(
            os.environ,
            {"GOOGLE_API_KEY": "test-key", "GEMINI_MODELS": "first,second"},
            clear=True,
        ),
        patch(
            "parser_ia.requests.post",
            side_effect=[
                Mock(raise_for_status=Mock(side_effect=ValueError("model unavailable"))),
                respuesta,
            ],
        ) as post,
    ):
      operacion = interpretar_con_ia("¿cómo viene el balance?")
    self.assertEqual(operacion["accion"], "balance")
    self.assertEqual(post.call_count, 2)
    self.assertIn("/models/first:generateContent", post.call_args_list[0].args[0])
    self.assertIn("/models/second:generateContent", post.call_args_list[1].args[0])

  def test_menu_displays_current_prices_and_promos(self):
    menu = formatear_menu(cargar_catalogo())
    self.assertIn("Jamón y morrón — $12.000 c/u", menu)
    self.assertIn("2 por $22.000 · 3 por $34.000", menu)
    self.assertIn("Muzza — $9.000 c/u", menu)
    self.assertIn("2 por $17.000 · 3 por $22.000", menu)
    self.assertIn("cuesta $1.500 (zona lejana: $2.000", menu)
    self.assertNotIn("prelista", menu.lower())

  def test_catalog_rejects_invalid_promotion_price(self):
    catalogo = {
        "grupos_precios": [{
            "nombre": "Muzza",
            "pizzas": ["Muzza"],
            "precio_unitario": 9000,
            "promociones": {"2": -1},
        }]
    }
    with self.assertRaisesRegex(ValueError, "Precio de promo inválido"):
      formatear_menu(catalogo)

  def test_total_uses_promos_and_delivery_fee(self):
    self.assertEqual(
        calcular_total_pedido("2 muzzas y una napolitana al horno"),
        30500,
    )
    self.assertEqual(
        calcular_total_pedido("2 muzzarellas al horno, delivery"),
        18500,
    )
    self.assertEqual(
        calcular_total_pedido("dos jamón y morrón y una calabresa"),
        35500,
    )
    self.assertEqual(
        calcular_total_pedido(
            "2 muzzas y una napolitana al horno", modalidad="retiro"
        ),
        29000,
    )
    self.assertIsNone(calcular_total_pedido("pizza desconocida"))


class WebhookTests(unittest.TestCase):
  def setUp(self):
    self.client = app.test_client()

  def test_webhook_requires_configured_secret(self):
    with patch("servidor_whatsapp.WEBHOOK_SECRET", ""):
      respuesta = self.client.post("/webhook", json={})
    self.assertEqual(respuesta.status_code, 503)

  def test_webhook_rejects_missing_or_invalid_secret(self):
    with patch("servidor_whatsapp.WEBHOOK_SECRET", "test-secret"):
      sin_secreto = self.client.post("/webhook", json={})
      secreto_incorrecto = self.client.post(
          "/webhook", json={}, headers={"X-Webhook-Secret": "wrong"}
      )
    self.assertEqual(sin_secreto.status_code, 401)
    self.assertEqual(secreto_incorrecto.status_code, 401)

  def test_webhook_accepts_valid_secret_and_ignores_invalid_payload(self):
    with patch("servidor_whatsapp.WEBHOOK_SECRET", "test-secret"):
      respuesta = self.client.post(
          "/webhook",
          json=[],
          headers={"X-Webhook-Secret": "test-secret"},
      )
    self.assertEqual(respuesta.status_code, 200)
    self.assertEqual(respuesta.get_json(), {"status": "ignored"})

  def test_webhook_reports_order_storage_errors(self):
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "remoteJid": "5491100000000@s.whatsapp.net",
                "fromMe": False,
                "id": "storage-error-test",
            },
            "message": {
                "conversation": (
                    "2 muzzas al horno, delivery. Dirección: San Martín 123"
                )
            },
        },
    }
    with (
        patch("servidor_whatsapp.WEBHOOK_SECRET", "test-secret"),
        patch(
            "servidor_whatsapp.crear_pedido",
            side_effect=OSError("storage unavailable"),
        ),
        patch("servidor_whatsapp.responder"),
    ):
      respuesta = self.client.post(
          "/webhook",
          json=payload,
          headers={"X-Webhook-Secret": "test-secret"},
      )
    self.assertEqual(respuesta.status_code, 500)
    self.assertEqual(
        respuesta.get_json(),
        {"status": "error", "failed_messages": 1},
    )

  def test_balance_is_not_exposed_to_unauthorized_sender(self):
    payload = {
        "event": "messages.upsert",
        "data": {
            "key": {
                "remoteJid": "5491100000000@s.whatsapp.net",
                "fromMe": False,
                "id": "private-balance-test",
            },
            "message": {"conversation": "balance del día"},
        },
    }
    with (
        patch("servidor_whatsapp.WEBHOOK_SECRET", "test-secret"),
        patch("servidor_whatsapp.REMITENTES_AUTORIZADOS", set()),
        patch("servidor_whatsapp.responder") as responder,
    ):
      respuesta = self.client.post(
          "/webhook",
          json=payload,
          headers={"X-Webhook-Secret": "test-secret"},
      )
    self.assertEqual(respuesta.status_code, 200)
    self.assertIn("solo para el equipo", responder.call_args.args[1])

  def test_message_parser_rejects_non_object_payload(self):
    self.assertEqual(extraer_mensajes_nuevos([]), [])


if __name__ == "__main__":
  unittest.main()
