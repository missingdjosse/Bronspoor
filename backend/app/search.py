import asyncio
import html
import logging
import re
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from pydantic import HttpUrl, ValidationError

logger = logging.getLogger(__name__)
WIKI_LANGUAGES = {"nl", "de", "en"}


def search_terms(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]{3,}", text.casefold())) - {
        "van",
        "het",
        "een",
        "voor",
        "met",
        "the",
        "and",
        "with",
        "for",
        "der",
        "die",
        "das",
        "und",
        "mit",
        "is",
        "zijn",
        "was",
        "werd",
        "volgens",
        "hoe",
        "welke",
        "over",
    }


def plain(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]*>", "", value)).strip()


def public_url(value: str | None) -> str | None:
    if not value:
        return None
    try:
        url = HttpUrl(value)
    except ValidationError:
        return None
    return str(url) if not (url.username or url.password) else None


async def wikipedia(client: httpx.AsyncClient, query: str, language: str) -> list[dict]:
    base = f"https://{language}.wikipedia.org"
    response = await client.get(
        f"{base}/w/rest.php/v1/search/page",
        params={"q": query, "limit": 4},
    )
    response.raise_for_status()
    return [
        {
            "title": p["title"],
            "url": f"{base}/wiki/{quote(p['key'], safe='')}",
            "excerpt": plain(p.get("excerpt") or p.get("description") or "")[:1500],
            "provider": "Wikipedia",
            "metadata": {
                "language": language,
                "description": p.get("description"),
                "source_type": "encyclopedia",
            },
        }
        for p in response.json()["pages"]
    ]


async def crossref(client: httpx.AsyncClient, query: str) -> list[dict]:
    response = await client.get(
        "https://api.crossref.org/works", params={"query.bibliographic": query, "rows": 12}
    )
    response.raise_for_status()
    items = response.json()["message"]["items"]
    terms = search_terms(query)
    candidates = []
    for item in items:
        doi = item.get("DOI", "")
        if not item.get("title") or not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            continue
        title = plain(item["title"][0])
        excerpt = plain(item.get("abstract") or "")
        title_terms = terms & search_terms(title)
        abstract_terms = (terms & search_terms(excerpt)) - title_terms
        if not title or not terms or len(title_terms | abstract_terms) < min(2, len(terms)):
            continue
        date_parts = (item.get("published") or item.get("issued") or {}).get("date-parts") or [[]]
        authors = [
            " ".join(filter(None, (author.get("given"), author.get("family"))))
            for author in (item.get("author") or [])[:3]
        ]
        candidates.append(
            (
                (2 * len(title_terms) + len(abstract_terms), len(title_terms)),
                {
                    "title": title,
                    "url": f"https://doi.org/{quote(doi, safe='/')}",
                    "excerpt": excerpt[:1500],
                    "provider": "Crossref",
                    "metadata": {
                        "doi": doi,
                        "year": next(iter(date_parts[0]), None),
                        "authors": list(filter(None, authors)),
                        "publication": plain(next(iter(item.get("container-title") or []), "")),
                        "organization": item.get("publisher"),
                        "source_type": item.get("type"),
                        "original_url": public_url(
                            ((item.get("resource") or {}).get("primary") or {}).get("URL")
                        )
                        or public_url(item.get("URL")),
                        "title_terms": sorted(title_terms),
                        "abstract_terms": sorted(abstract_terms),
                    },
                },
            )
        )
    candidates.sort(key=lambda candidate: candidate[0], reverse=True)
    return [source for _, source in candidates[:4]]


async def search_sources(
    query: str,
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    language: str | None = None,
    contact: str = "",
) -> dict:
    wiki_language = language if language in WIKI_LANGUAGES else "nl"
    agent = "BronspoorPrototype/0.2"
    if contact:
        agent += f" ({contact})"
    async with httpx.AsyncClient(
        timeout=12,
        headers={"User-Agent": agent},
        transport=transport,
    ) as client:
        results = await asyncio.gather(
            wikipedia(client, query, wiki_language), crossref(client, query), return_exceptions=True
        )
    sources, warnings = [], []
    for provider, result in zip(("Wikipedia", "Crossref"), results, strict=True):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if isinstance(result, Exception):
            status = (
                f" (HTTP {result.response.status_code})" if isinstance(result, httpx.HTTPStatusError) else ""
            )
            logger.warning("Source provider failed: %s%s (%s)", provider, status, type(result).__name__)
            warnings.append(f"{provider} gaf geen bruikbaar antwoord{status}. Probeer later opnieuw.")
        else:
            sources.extend(result)
    timestamp = datetime.now(timezone.utc).isoformat()
    return {
        "sources": [{**s, "query": query, "retrieved_at": timestamp} for s in sources],
        "warnings": warnings,
    }
