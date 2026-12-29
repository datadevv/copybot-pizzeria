import tempfile
import unittest
from pathlib import Path

from parser_pedidos import interpretar_mensaje
from pedidos import actualizar_estado_pedido, consultar_pedido, crear_pedido


class ParserPedidosTests(unittest.TestCase):
  def test_menu_and_delivery_order(self):
    self.assertEqual(interpretar_mensaje("hola")["accion"], "menu")
    pedido = interpretar_mensaje(
        "Quiero 2 muzzarellas al horno, delivery. Dirección: San Martín 123"
    )
    self.assertEqual(pedido["accion"], "pedido")
    self.assertEqual(pedido["modalidad"], "delivery")
    self.assertEqual(pedido["direccion"], "San Martín 123")
    self.assertFalse(pedido["requiere_direccion"])

  def test_missing_delivery_address_and_pickup(self):
    delivery = interpretar_mensaje("Quiero una pizza al horno para delivery")
    self.assertTrue(delivery["requiere_direccion"])
    pickup = interpretar_mensaje("Quiero una pizza al horno, paso a buscar")
    self.assertEqual(pickup["modalidad"], "retiro")
    self.assertFalse(pickup["requiere_direccion"])

  def test_prelisted_pizzas_are_not_available(self):
    pedido = interpretar_mensaje("Quiero una pizza prelista para delivery")
    self.assertEqual(pedido["accion"], "no_disponible")

  def test_parser_accepts_new_and_legacy_order_ids(self):
    self.assertEqual(
        interpretar_mensaje("estado P-ABC123")["pedido_id"], "P-ABC123"
    )
    self.assertEqual(
        interpretar_mensaje("estado P-ABC123DEF456")["pedido_id"],
        "P-ABC123DEF456",
    )

  def test_order_lifecycle_and_customer_phone_isolation(self):
    with tempfile.TemporaryDirectory() as directorio:
      ruta = str(Path(directorio) / "pedidos.xlsx")
      pedido_id = crear_pedido(
          {
              "telefono": "5491100000000",
              "detalle": "2 muzzarellas al horno",
              "modalidad": "delivery",
              "direccion": "San Martín 123",
          },
          ruta_excel=ruta,
      )
      self.assertIn(pedido_id, consultar_pedido(pedido_id, "5491100000000", ruta))
      self.assertIn("No encontré", consultar_pedido(pedido_id, "5491100000001", ruta))
      self.assertIn(
          "preparando",
          actualizar_estado_pedido(pedido_id, "preparando", ruta_excel=ruta),
      )
      self.assertIn("$18.500", consultar_pedido(pedido_id, ruta_excel=ruta))
      self.assertIn(
          "No se puede cambiar",
          actualizar_estado_pedido(pedido_id, "entregado", ruta_excel=ruta),
      )
      self.assertIn("preparando", consultar_pedido(pedido_id, ruta_excel=ruta))
      self.assertIn(
          "contactá al local",
          actualizar_estado_pedido(
              pedido_id, "cancelado", ruta_excel=ruta, telefono="5491100000000"
          ),
      )

  def test_order_total_uses_mixed_flavor_promotions(self):
    with tempfile.TemporaryDirectory() as directorio:
      ruta = str(Path(directorio) / "pedidos.xlsx")
      pedido_id = crear_pedido(
          {
              "telefono": "5491100000000",
              "detalle": "2 muzzas y una napolitana al horno",
              "modalidad": "retiro",
          },
          ruta_excel=ruta,
      )
      pedido = consultar_pedido(pedido_id, ruta_excel=ruta)
      self.assertIn("$29.000", pedido)

  def test_pickup_order_has_no_delivery_fee(self):
    with tempfile.TemporaryDirectory() as directorio:
      ruta = str(Path(directorio) / "pedidos.xlsx")
      pedido_id = crear_pedido(
          {
              "telefono": "5491100000000",
              "detalle": "2 muzzas",
              "modalidad": "retiro",
          },
          ruta_excel=ruta,
      )
      self.assertIn("$17.000", consultar_pedido(pedido_id, ruta_excel=ruta))


if __name__ == "__main__":
  unittest.main()
