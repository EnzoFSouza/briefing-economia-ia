import feedparser

RSS_URL = "https://g1.globo.com/rss/g1/economia/"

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

if __name__ == "__main__":
    itens = buscar_manchetes()
    print(f"Encontradas {len(itens)} manchetes:\n")
    for i, manchete in enumerate(itens, start=1):
        print(f"{i:02d}. {manchete['titulo']}")
        print(f"    {manchete['link']}")