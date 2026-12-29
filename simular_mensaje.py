import sys
import time
import uuid
import os
import requests

texto = " ".join(sys.argv[1:]) or (
    "Quiero 2 muzzarellas al horno, delivery. Dirección: San Martín 123"
)

payload = {
    "event": "messages.upsert",
    "data": {
        "key": {
            "remoteJid": "5491176361030@s.whatsapp.net",
            "fromMe": False,
            "id": uuid.uuid4().hex,
        },
        "messageTimestamp": int(time.time()),
        "message": {"conversation": texto},
    },
}

r = requests.post(
    "http://localhost:5000/webhook",
    json=payload,
    headers={"X-Webhook-Secret": os.environ.get("WEBHOOK_SECRET", "")},
    timeout=60,
)
print(r.status_code, r.text)