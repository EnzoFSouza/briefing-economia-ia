import json
import os
import feedparser
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Carregar variáveis do arquivo .env
load_dotenv()

RSS_URL = "https://g1.globo.com/rss/g1/economia/"
MODELO = "gemini-2.5-flash"

ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "nota": {
            "type": "INTEGER",
            "description": "Relevância de 1 (irrelevante) a 5 (alto impacto para economia e mercados).",
        },
        "motivo": {
            "type": "STRING",
            "description": "Justificativa curta em uma frase.",
        },
    },
    "required": ["nota", "motivo"],
}

def buscar_manchetes(url: str = RSS_URL, limite: int = 15) -> list[dict]:
    """Lê o feed RSS e retorna uma lista de manchetes."""
    feed = feedparser.parse(url)
    manchetes = []

    for noticia in feed.entries[:limite]:
        manchetes.append({
            "titulo": noticia.title,
            "link": noticia.link,
        })

    return manchetes

def classificar_manchete(client: genai.Client, titulo: str) -> dict:
    """Envia a manchete para o Gemini e retorna nota e motivo estruturados."""
    prompt = f"""Classifique a relevância da manchete abaixo para quem acompanha economia e mercados.
    Use nota de 1 a 5 e um motivo curto.
    Manchete: {titulo}"""

    resposta = client.models.generate_content(
        model=MODELO,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ESQUEMA,
            temperature=0.0,
        ),
    )

    return json.loads(resposta.text)

if __name__ == "__main__":
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY não encontrada. Verifique o arquivo .env.")

    client = genai.Client(api_key=api_key)
    itens = buscar_manchetes(limite=3)

    for i, manchete in enumerate(itens, start=1):
        resultado = classificar_manchete(client, manchete["titulo"])
        print(f"{i:02d}. [{resultado['nota']}/5] {manchete['titulo']}")
        print(f"Motivo: {resultado['motivo']}\n")