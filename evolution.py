import os
import time
from urllib.parse import quote

import requests

EVOLUTION_URL = os.getenv("EVOLUTION_URL", "").rstrip("/")
EVOLUTION_INSTANCE = os.getenv("EVOLUTION_INSTANCE", "")
EVOLUTION_APIKEY = os.getenv("EVOLUTION_APIKEY", "")
MAX_ANTIGUEDAD_SEG = 300


def es_chat_valido(remitente):
  return bool(remitente) and not remitente.endswith("@g.us")


def enviar_whatsapp(remitente, texto):
  if not EVOLUTION_APIKEY or not EVOLUTION_URL or not EVOLUTION_INSTANCE or not texto:
    print("⚠️ Faltan variables de Evolution API; no se envió la respuesta.", flush=True)
    return

  url = f"{EVOLUTION_URL}/message/sendText/{quote(EVOLUTION_INSTANCE)}"
  headers = {"apikey": EVOLUTION_APIKEY, "Content-Type": "application/json"}
  payload = {"number": remitente.split("@")[0], "text": str(texto)}
  try:
    respuesta = requests.post(url, json=payload, headers=headers, timeout=10)
    if respuesta.status_code >= 400:
      print(f"⚠️ Error Evolution API ({respuesta.status_code}).", flush=True)
  except requests.RequestException as error:
    print(f"⚠️ No se pudo enviar respuesta por WhatsApp: {error!r}", flush=True)


def extraer_mensajes_nuevos(payload):
  if not isinstance(payload, dict):
    return []
  if payload.get("event") not in (None, "messages.upsert"):
    return []
  raw_data = payload.get("data", payload)
  items = raw_data if isinstance(raw_data, list) else [raw_data]
  ahora = int(time.time())
  mensajes = []

  def extraer_texto(mensaje):
    while isinstance(mensaje, dict):
      texto = (
          mensaje.get("conversation")
          or (mensaje.get("extendedTextMessage") or {}).get("text")
          or (mensaje.get("imageMessage") or {}).get("caption")
          or (mensaje.get("videoMessage") or {}).get("caption")
          or (mensaje.get("documentMessage") or {}).get("caption")
      )
      if texto:
        return str(texto).strip()
      envoltorio = (
          mensaje.get("ephemeralMessage")
          or mensaje.get("viewOnceMessage")
          or mensaje.get("viewOnceMessageV2")
          or mensaje.get("documentWithCaptionMessage")
      )
      if not isinstance(envoltorio, dict):
        return ""
      mensaje = envoltorio.get("message") or {}
    return ""

  for item in items:
    if not isinstance(item, dict):
      continue
    key = item.get("key") or {}
    if key.get("fromMe"):
      continue
    remitente = key.get("remoteJid") or ""
    if remitente.endswith("@lid"):
      remitente = key.get("remoteJidAlt") or remitente
    if not es_chat_valido(remitente):
      continue
    msg_id = key.get("id") or ""
    ts = item.get("messageTimestamp")
    if isinstance(ts, (int, float)) and ahora - ts > MAX_ANTIGUEDAD_SEG:
      continue
    texto = extraer_texto(item.get("message") or {})
    if texto:
      mensajes.append((msg_id, texto, remitente))
  return mensajes
