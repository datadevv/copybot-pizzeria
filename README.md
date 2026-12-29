# Bot de pedidos para pizzería

El bot atiende por WhatsApp mediante Evolution API y registra pedidos en
`pedidos_pizzeria.xlsx`. Si están configuradas las credenciales de Google
Sheets, usa la pestaña `pedidos_pizzeria` en vez del archivo local.

Los clientes pueden pedir pizzas prelistas o al horno, para delivery o retiro.
Como todavía no hay un catálogo ni precios definidos, el bot guarda el texto
del pedido y el local confirma disponibilidad, precio y demora.

## Variables de entorno

- `EVOLUTION_URL`, `EVOLUTION_INSTANCE` y `EVOLUTION_APIKEY`: conexión con
  Evolution API.
- `WEBHOOK_SECRET`: secreto obligatorio que Evolution (o el proxy delante)
  debe enviar en el header `X-Webhook-Secret` al llamar a `/webhook`.
- `REMITENTES_AUTORIZADOS`: números del equipo separados por coma; habilita
  los comandos internos.
- `RUTA_PEDIDOS`: opcional, ruta del Excel local (por defecto
  `pedidos_pizzeria.xlsx`).
- `GOOGLE_SHEET_ID` y `GOOGLE_CREDENTIALS_JSON`: opcionales para Google Sheets.

## Uso

- Cliente: escribir `menú`, o enviar el pedido con pizzas/cantidades, modalidad
  y dirección. Ejemplo: `2 muzzarellas al horno, delivery. Dirección: San
  Martín 123`.
- Cliente: consultar con `estado P-ABC123` o cancelar con `cancelar P-ABC123`.
- Equipo autorizado: `pedidos`, `preparar P-ABC123`, `enviar P-ABC123`,
  `entregado P-ABC123` o `cancelar P-ABC123`.

El webhook de Evolution debe apuntar a `/webhook` y enviar el evento
`messages.upsert`. El endpoint devuelve `503` si `WEBHOOK_SECRET` no está
configurado y `401` si falta el header o no coincide.

La lógica de pedidos está en `pedidos.py`; `almacen.py` contiene los adaptadores
de Excel y Google Sheets, y `evolution.py` encapsula la integración con WhatsApp.
El almacenamiento Excel usa un lock de archivo entre procesos, por lo que
requiere un sistema POSIX (como Linux). Los archivos `.xlsx` no se versionan:
contienen datos operativos y deben mantenerse fuera del repositorio.
