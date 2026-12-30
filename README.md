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
- `GOOGLE_API_KEY` o `GEMINI_API_KEY`: opcional, habilita Gemini como respaldo
  cuando el parser local no reconoce el mensaje.
- `GEMINI_MODELS`: opcional, nombres de modelos Gemini separados por coma y en
  orden de intento. Si no se define, se usa `GEMINI_MODEL` (por defecto
  `gemini-2.0-flash`).
- `MP_ACCESS_TOKEN`: token privado de Mercado Pago; habilita la creación de
  links de Checkout Pro.
- `MP_WEBHOOK_SECRET`: clave de firma que Mercado Pago entrega para validar
  las notificaciones de pagos.
- `PUBLIC_BASE_URL`: URL pública HTTPS del servidor, sin barra final. Se usa
  para registrar `https://.../webhooks/mercadopago` como URL de notificaciones.
- `GOOGLE_SHEET_ID` y `GOOGLE_CREDENTIALS_JSON`: opcionales para Google Sheets.
  Si ambas están definidas, los pedidos se guardan en Google Sheets; si no, se
  guardan en el archivo Excel local (no se escriben ambos destinos a la vez).

## Uso

- Cliente: escribir `menú` para ver variedades y precios, o enviar el pedido
  con pizzas/cantidades, modalidad y dirección. Para delivery, agregar
  `Dirección: calle y número`.
- Cliente: consultar con `estado P-ABC123` o cancelar con `cancelar P-ABC123`.
- Equipo autorizado: `pedidos`, `preparar P-ABC123`, `enviar P-ABC123`,
  `entregado P-ABC123`, `cancelar P-ABC123`, `abrir cocina`, `cerrar cocina`,
  `balance`, `ventas realizadas` o `link P-ABC123` para regenerar el link de
  pago con el total actual y enviárselo al cliente.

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

Los comandos de cocina/balance solo responden a `REMITENTES_AUTORIZADOS`.
Un pedido cuenta como venta realizada al pasar a `entregado`; se guarda la
fecha de entrega para los balances diarios. `abrir cocina` lista los pedidos
creados hoy; `cerrar cocina` resume entregados, pendientes y cancelados.
Cuando Gemini está configurado, el parser local se intenta primero; si no
reconoce el mensaje, se prueban los modelos en `GEMINI_MODELS` en orden.

Para habilitar los comandos internos, define `REMITENTES_AUTORIZADOS` con
números en formato internacional, sin `+`, separados por coma. Para habilitar
el respaldo con Gemini, define `GOOGLE_API_KEY` (o `GEMINI_API_KEY`) antes de
iniciar el servidor. Estas variables no se guardan en el repositorio.

## Mercado Pago

En Mercado Pago Developers crea una aplicación con Checkout Pro y copia el
Access Token de prueba para probar; usa el Access Token de producción solo al
publicar. Configura `MP_ACCESS_TOKEN`, `PUBLIC_BASE_URL` (tu dominio HTTPS
público) y `MP_WEBHOOK_SECRET` como variables privadas del hosting. En la
configuración de notificaciones de Mercado Pago registra
`https://TU-DOMINIO/webhooks/mercadopago` para el evento de pagos. El bot crea
una preferencia por pedido y verifica el pago consultando la API de Mercado
Pago; solo un pago aprobado con código de pedido e importe coincidentes queda
marcado como `pagado`. El cliente recibe el link inicial de inmediato. Si el
local corrige el total por envío de zona lejana, edita el total del pedido y
envía `link P-...` al bot para crear y mandar un link nuevo.

Las columnas `Estado_pago`, `MP_preference_id`, `MP_payment_id` y `Link_pago`
se agregan automáticamente a hojas Excel/Sheets compatibles que tengan los
encabezados actuales anteriores.
