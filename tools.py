
import os
import requests
from tavily import TavilyClient
from dotenv import load_dotenv
from bs4 import BeautifulSoup

load_dotenv()

api_key = os.getenv("TAVILY_API_KEY")

if not api_key:
    raise ValueError("TAVILY_API_KEY is missing in .env")

tavily = TavilyClient(api_key=api_key)


def web_search(query: str):
    """Search the web using Tavily."""
    print(f"\nSearching: {query}")

    response = tavily.search(
        query=query,
        max_results=5,
        search_depth="advanced"
    )

    results = []

    for item in response.get("results", []):
        results.append({
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content", "")
        })

    return results


def read_page(url: str):
    """Read and extract webpage content."""

    print(f"\nReading: {url}")

    try:
        headers = {
            "User-Agent": "Mozilla/5.0 ResearchPilotAI/1.0"
        }

        response = requests.get(
            url,
            headers=headers,
            timeout=15
        )

        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()

        text = soup.get_text(separator=" ", strip=True)

        return text[:10000]

    except Exception as error:
        return f"Page reading failed: {error}"
