from dotenv import load_dotenv
import os
import requests

load_dotenv()

token = os.getenv("TELEGRAM_BOT_TOKEN")
chat_id = os.getenv("TELEGRAM_CHAT_ID")

url = f"https://api.telegram.org/bot{token}/sendMessage"

resposta = requests.post(
    url,
    json={
        "chat_id": chat_id,
        "text": "Novo bot configurado com sucesso!"
    },
    timeout=30
)

if resposta.ok:
    print("Mensagem enviada com sucesso!")
else:
    print("Falha no envio. Verifique a configuração.")