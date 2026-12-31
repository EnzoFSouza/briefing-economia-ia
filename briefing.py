import html
import json
import os
from datetime import datetime
import time
import feedparser
import requests
from dotenv import load_dotenv
from google import genai
from google.genai import types

# Carregar variáveis do arquivo .env
load_dotenv()

RSS_URL = "https://g1.globo.com/rss/g1/economia/"
MODELO = "gemini-2.5-flash"
MODELOS_FALLBACK = [MODELO, "gemini-2.5-flash-lite"]
LIMITE_MANCHETES = 25
TAMANHO_LOTE = 10

ESQUEMA_LOTE = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "indice": {
                "type": "INTEGER",
                "description": "Mesmo índice enviado na lista de manchetes do lote.",
            },
            "nota": {
                "type": "INTEGER",
                "description": "Relevância de 1 (irrelevante) a 5 (alto impacto para economia e mercados).",
            },
            "motivo": {
                "type": "STRING",
                "description": "Justificativa curta em uma frase.",
            },
        },
        "required": ["indice", "nota", "motivo"],
    },
}

def buscar_manchetes(url: str = RSS_URL, limite: int = 15) -> list[dict]:
    """Lê o feed RSS e retorna uma lista de manchetes."""
    # RSS: formato padronizado/estruturado para distribuir atualizações (como manchetes, links, datas e resumos)
    feed = feedparser.parse(url)
    manchetes = []

    for noticia in feed.entries[:limite]:
        manchetes.append({
            "titulo": noticia.title,
            "link": noticia.link,
        })

    return manchetes

def classificar_lote(client: genai.Client, manchetes: list[dict], tentativas_extras: int = 2, delay_segundos: int = 5) -> list[dict]:
    """Classifica um lote de até 10 manchetes em uma única chamada ao Gemini com retry + fallback de modelo."""
    # Numeramos cada manchete para não perder o vínculo na volta do JSON
    entrada = [
        {"indice": i, "titulo": item["titulo"]}
        for i, item in enumerate(manchetes)
    ]

    prompt = (
        "Classifique a relevância de cada manchete abaixo para quem acompanha economia e mercados.\n"
        "Use nota de 1 a 5 e um motivo curto em uma frase. Retorne um item para cada índice.\n"
        f"Manchetes: {json.dumps(entrada, ensure_ascii=False)}"
    )

    for modelo_atual in MODELOS_FALLBACK:
        for tentativa in range(tentativas_extras + 1):
            try:
                resposta = client.models.generate_content(
                    model=modelo_atual,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=ESQUEMA_LOTE,
                        temperature=0.0, # modelo mais determinístico, reduzir oscilações entre execuções parecidas
                    ),
                )

                # Gemini só vê índice e título, devolve índice, nota e motivo
                # O código reconecta tudo sem depender da ordem da lista devolvida pelo modelo
                # resposta.text é uma string formatada em JSON
                # json.loads converte essa string em uma lista de dicionários python
                avaliacoes = json.loads(resposta.text)
                # Ex. de avaliacoes:
                #[
                #    {"indice": 0, "nota": 4, "motivo": "Impacta juros e inflação."},
                #    {"indice": 2, "nota": 2, "motivo": "Foco local sem efeito macro."},
                #]

                # dictionary comprehension que cria um índice de busca rápida: a chave é o índice (INTEGER) e o valor é 
                # o dicionário inteiro daquela avaliação
                # lembrando: item["indice"] é um número: 0, 1, 2...
                mapa = {item["indice"]: item for item in avaliacoes}
                # Ex. de mapa:
                #{
                #    0: {"indice": 0, "nota": 4, "motivo": "Impacta juros e inflação."},
                #    2: {"indice": 2, "nota": 2, "motivo": "Foco local sem efeito macro."},
                #}

                # Não utiliza avaliacoes[i] pois se o modelo reordenar a lista ou pular um índice, acessar por posição daria
                # nota errada ou IndexError. Com mapa, consultamos pelo ID que o modelo devolveu

                avaliadas = []
                # enumerate(manchetes) entrega o par (i, manchete) -> o índice original (0, 1, 2...) e o dict da notícia (título, link)
                for i, manchete in enumerate(manchetes):
                    # se i existe em mapa, pega a avaliação correspondente
                    # se o modelo não avaliou o índice i, não quebra o programa porque usa fallback como nota: 0
                    av = mapa.get(i, {"nota": 0, "motivo": "Não avaliada no lote."})

                    # monta um novo dicionário unificado
                    # utiliza os dados originais (titulo, link) e os do LLM (nota, motivo)
                    avaliadas.append({
                        "titulo": manchete["titulo"],
                        "link": manchete["link"],
                        "nota": av["nota"],
                        "motivo": av["motivo"],
                    })

                return avaliadas
            
            except Exception:
                if tentativa < tentativas_extras:
                    time.sleep(delay_segundos)

    raise RuntimeError(
        "Falha ao classificar lote após retries e fallback."
    ) from None

def montar_mensagem(avaliadas: list[dict], nota_minima: int = 3) -> str:
    """Filtra, ordena e formata as manchetes relevantes em HTML para o Telegram."""
    relevantes = [item for item in avaliadas if item["nota"] >= nota_minima]

    
    # Pega cada notícia da lista, olha só para o campo "nota" dela e reordena a lista do maior impacto para o menor
    # key=lambda x: x["nota"] diz por qual critério comparar dois itens.
    # lambda extrai x["nota"] para servir de chave de comparação
    # Por padrão, python ordena do menor pro maior. Com reverse=true, fica do maior pro menor (5, 4, 3)
    relevantes.sort(key=lambda x: x["nota"], reverse=True)

    data_hoje = datetime.now().strftime("%d/%m/%Y")
    cabecalho = f"<b> Briefing de Economia — {data_hoje}</b>\n"

    if not relevantes:
        return cabecalho + f"\nNenhuma manchete atingiu nota ≥ {nota_minima} hoje."

    linhas = [
        cabecalho + f"Selecionadas <b>{len(relevantes)}</b> de {len(avaliadas)} manchetes (nota ≥ {nota_minima}).\n"
    ]

    for item in relevantes:
        # html.escape altera caracteres que podem ser confundidos com tags HTML para outros equivalentes
        titulo = html.escape(item["titulo"])
        motivo = html.escape(item["motivo"])
        link = html.escape(item["link"], quote=True)
        linhas.append(
            f"<b>[{item['nota']}/5]</b> {titulo}\n"
            f"<i>{motivo}</i>\n"
            f'<a href="{link}">Ler notícia</a>\n'
        )

    # junta todas as strings da lista linhas em uma única string colocando "\n" entre cada elemento
    return "\n".join(linhas)


def enviar_telegram(texto: str) -> None:
    """Envia mensagem via Telegram sem propagar credenciais em exceções."""

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        raise RuntimeError(
            "Credenciais do Telegram ausentes no ambiente."
        )

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    try:
        resposta = requests.post(
            url,
            json=payload,
            timeout=30
        )

        if not resposta.ok:
            raise RuntimeError(
                "Telegram retornou uma resposta HTTP de erro."
            )

    except requests.RequestException:
        raise RuntimeError(
            "Falha na comunicação com o Telegram."
        ) from None


if __name__ == "__main__":
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY não encontrada. Verifique o arquivo .env.")

    client = genai.Client(api_key=api_key)
    itens = buscar_manchetes(limite=LIMITE_MANCHETES)

    try:
        avaliadas = []
        for inicio in range(0, len(itens), TAMANHO_LOTE):
            lote = itens[inicio : inicio + TAMANHO_LOTE]
            avaliadas.extend(classificar_lote(client, lote))

        mensagem = montar_mensagem(avaliadas, nota_minima=3)
        print(mensagem)
        enviar_telegram(mensagem)
        print("\n Briefing enviado no Telegram!")

    
    except Exception:
        data_hoje = datetime.now().strftime("%d/%m/%Y")

        alerta = (
            f"<b>Briefing de Economia — {data_hoje}</b>\n"
            "Não foi possível gerar o briefing. "
            "Verifique os logs de execução."
        )

        try:
            enviar_telegram(alerta)

        except Exception:
            pass

        raise SystemExit(
            "Falha na execução do briefing. "
            "Consulte os logs de execução."
        ) from None
