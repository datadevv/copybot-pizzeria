from datetime import datetime, timedelta
import tempfile
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

import openpyxl

from almacen import COLUMNAS_PEDIDOS, crear_almacen
from parser_pedidos import interpretar_mensaje
from pedidos import (
    actualizar_estado_pedido,
    abrir_dia,
    cerrar_dia,
    consultar_balance,
    consultar_pedido,
    crear_pedido,
    listar_ventas_realizadas,
)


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

  def test_daily_reports_count_delivered_orders_as_sales(self):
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
      actualizar_estado_pedido(pedido_id, "preparando", ruta_excel=ruta)
      actualizar_estado_pedido(pedido_id, "enviado", ruta_excel=ruta)
      actualizar_estado_pedido(pedido_id, "entregado", ruta_excel=ruta)

      venta = listar_ventas_realizadas(ruta_excel=ruta)
      balance = consultar_balance(ruta_excel=ruta)
      cierre = cerrar_dia(ruta_excel=ruta)
      self.assertIn(pedido_id, venta)
      self.assertIn("$17.000", venta)
      self.assertIn("Ventas entregadas: 1 ($17.000)", balance)
      self.assertIn("Pedidos entregados: 1 ($17.000)", cierre)
      self.assertIn(pedido_id, abrir_dia(ruta_excel=ruta))

  def test_sales_are_counted_on_delivery_day_not_order_day(self):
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
      hoy = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires"))
      ayer = hoy - timedelta(days=1)
      crear_almacen(ruta).actualizar(
          2, {2: ayer.strftime("%d-%m-%Y %H:%M")}
      )
      actualizar_estado_pedido(pedido_id, "preparando", ruta_excel=ruta)
      actualizar_estado_pedido(pedido_id, "enviado", ruta_excel=ruta)
      actualizar_estado_pedido(pedido_id, "entregado", ruta_excel=ruta)
      self.assertIn(pedido_id, listar_ventas_realizadas(ruta_excel=ruta))
      self.assertIn(
          "Pedidos entregados: 1 ($17.000)", cerrar_dia(ruta_excel=ruta)
      )
      self.assertNotIn(pedido_id, abrir_dia(ruta_excel=ruta))

  def test_excel_storage_migrates_legacy_order_headers(self):
    with tempfile.TemporaryDirectory() as directorio:
      ruta = str(Path(directorio) / "pedidos.xlsx")
      libro = openpyxl.Workbook()
      hoja = libro.active
      hoja.append(COLUMNAS_PEDIDOS[:-1])
      libro.save(ruta)
      self.assertEqual(crear_almacen(ruta).filas(), [])
      libro = openpyxl.load_workbook(ruta, read_only=True)
      self.assertEqual(libro.active.cell(1, 10).value, "Fecha_entrega")
      libro.close()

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
