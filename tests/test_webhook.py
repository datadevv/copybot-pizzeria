import unittest
from unittest.mock import patch

from evolution import extraer_mensajes_nuevos
from servidor_whatsapp import app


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

  def test_message_parser_rejects_non_object_payload(self):
    self.assertEqual(extraer_mensajes_nuevos([]), [])


if __name__ == "__main__":
  unittest.main()
