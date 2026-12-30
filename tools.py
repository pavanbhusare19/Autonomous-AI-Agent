
import os
import requests
from urllib.parse import urlparse, urlunparse

from tavily import TavilyClient
from dotenv import load_dotenv
from bs4 import BeautifulSoup

load_dotenv()

api_key = os.getenv("TAVILY_API_KEY")

if not api_key:
    raise ValueError("TAVILY_API_KEY is missing in .env")

tavily = TavilyClient(api_key=api_key)

HEADERS = {
    "User-Agent": "Mozilla/5.0 ResearchPilotAI/1.0"
}


def normalize_url(url: str) -> str:
    """Normalize URLs to help identify duplicate sources."""

    try:
        parsed = urlparse(url.strip())

        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ""

        # Remove fragments and common tracking parameters.
        return urlunparse((
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") or "/",
            "",
            "",
            ""
        ))

    except Exception:
        return ""


def web_search(query: str):
    """Search the web and remove duplicate or invalid results."""

    print(f"\nSearching: {query}")

    response = tavily.search(
        query=query,
        max_results=5,
        search_depth="advanced"
    )

    results = []
    seen_urls = set()

    for item in response.get("results", []):
        url = item.get("url", "")
        normalized = normalize_url(url)

        if not normalized or normalized in seen_urls:
            continue

        seen_urls.add(normalized)

        results.append({
            "title": item.get("title", "").strip(),
            "url": url,
            "normalized_url": normalized,
            "content": item.get("content", "").strip()
        })

    return results


def read_page(url: str):
    """Extract readable webpage text and handle unsupported formats."""

    print(f"\nReading: {url}")

    normalized = normalize_url(url)

    if not normalized:
        return "Page reading failed: Invalid URL."

    try:
        response = requests.get(
            normalized,
            headers=HEADERS,
            timeout=15,
            allow_redirects=True
        )

        response.raise_for_status()

        content_type = response.headers.get(
            "Content-Type", ""
        ).lower()

        if "application/pdf" in content_type or normalized.lower().endswith(".pdf"):
            return (
                "PDF source detected. HTML text extraction is not supported "
                "for this source. Use the search result snippet only; "
                "do not treat the PDF as fully verified."
            )

        if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
            return f"Unsupported content type: {content_type}"

        soup = BeautifulSoup(response.text, "html.parser")

        for tag in soup([
            "script",
            "style",
            "nav",
            "footer",
            "header",
            "aside",
            "form",
            "noscript"
        ]):
            tag.decompose()

        main_content = (
            soup.find("main")
            or soup.find("article")
            or soup.body
            or soup
        )

        text = main_content.get_text(
            separator=" ",
            strip=True
        )

        if not text:
            return "Page reading failed: No readable text found."

        return text[:12000]

    except requests.exceptions.Timeout:
        return "Page reading failed: Request timed out."

    except requests.exceptions.RequestException as error:
        return f"Page reading failed: {error}"

    except Exception as error:
        return f"Page reading failed: {error}"
