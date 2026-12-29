# Bot de pedidos para pizzería

El bot atiende por WhatsApp mediante Evolution API y registra pedidos en
`pedidos_pizzeria.xlsx`. Si están configuradas las credenciales de Google
Sheets, usa la pestaña `pedidos_pizzeria` en vez del archivo local.

El bot ofrece pizzas al horno para delivery o retiro. El menú y sus precios se
cargan desde un catálogo JSON editable.

## Variables de entorno

- `EVOLUTION_URL`, `EVOLUTION_INSTANCE` y `EVOLUTION_APIKEY`: conexión con
  Evolution API.
- `WEBHOOK_SECRET`: secreto obligatorio que Evolution (o el proxy delante)
  debe enviar en el header `X-Webhook-Secret` al llamar a `/webhook`.
- `REMITENTES_AUTORIZADOS`: números del equipo separados por coma; habilita
  los comandos internos.
- `RUTA_PEDIDOS`: opcional, ruta del Excel local (por defecto
  `pedidos_pizzeria.xlsx`).
- `RUTA_CATALOGO`: opcional, ruta al catálogo JSON privado. Por defecto el bot
  usa `catalogo_pizzeria.json` si existe; si no, usa
  `catalogo_pizzeria.example.json`.
- `GOOGLE_SHEET_ID` y `GOOGLE_CREDENTIALS_JSON`: opcionales para Google Sheets.
  Si ambas están definidas, los pedidos se guardan en Google Sheets; si no, se
  guardan en el archivo Excel local (no se escriben ambos destinos a la vez).

## Uso

- Cliente: escribir `menú` para ver variedades y precios, o enviar el pedido
  con pizzas/cantidades, modalidad y dirección. Para delivery, agregar
  `Dirección: calle y número`.
- Cliente: consultar con `estado P-ABC123` o cancelar con `cancelar P-ABC123`.
- Equipo autorizado: `pedidos`, `preparar P-ABC123`, `enviar P-ABC123`,
  `entregado P-ABC123` o `cancelar P-ABC123`.

El webhook de Evolution debe apuntar a `/webhook` y enviar el evento
`messages.upsert`. El endpoint devuelve `503` si `WEBHOOK_SECRET` no está
configurado y `401` si falta el header o no coincide.
Si falla el guardado de un mensaje, responde `500` en lugar de indicar éxito;
revisá el log del servidor para ver el error.

La lógica de pedidos está en `pedidos.py`; `almacen.py` contiene los adaptadores
de Excel y Google Sheets, y `evolution.py` encapsula la integración con WhatsApp.
El almacenamiento Excel usa un lock de archivo entre procesos, por lo que
requiere un sistema POSIX (como Linux). Los archivos `.xlsx` no se versionan:
contienen datos operativos y deben mantenerse fuera del repositorio.

## Editar el menú y los precios

El catálogo de ejemplo está en `catalogo_pizzeria.example.json`. Para tener una
copia editable local, ejecutá:

```bash
cp catalogo_pizzeria.example.json catalogo_pizzeria.json
```

Editá `precio_unitario` y los importes de `promociones` en
`catalogo_pizzeria.json`. Las cantidades de promoción son las claves (`"2"`,
`"3"`). El archivo local está ignorado por Git; no se publica al hacer push.
Si el JSON local no existe, el bot muestra los valores del archivo de ejemplo.
El menú y el cálculo de pedidos leen el archivo al responder, así que los
cambios se ven sin reiniciar el servidor. El bot combina variedades del mismo
grupo de precios para aplicar la combinación de promociones más barata. A los
pedidos de delivery suma `delivery_fee` ($1.500); retiro no suma envío.
`delivery_fee_far` ($2.000) documenta la tarifa para zona lejana, que el local
debe ajustar manualmente en el total guardado del pedido.
