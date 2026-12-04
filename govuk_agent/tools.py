"""Tools for retrieving public GOV.UK guidance."""

import re
from pathlib import Path
from tempfile import NamedTemporaryFile


def get_tool_definitions() -> list[dict]:
    """Build the strict function definitions sent to the Responses API."""
    # Describe the result of each tool and the one argument it accepts.
    definitions = [
        (
            "search_govuk",
            "Find up to five ranked GOV.UK page candidates with titles and descriptions.",
            "query",
            "A nonempty search query about UK government guidance.",
        ),
        (
            "get_govuk_page",
            "Retrieve readable guidance and its citation URL from a GOV.UK page.",
            "path",
            "A GOV.UK page path such as /renew-adult-passport.",
        ),
        (
            "save_note",
            "Save a local note at the user's request. Requires explicit human approval.",
            "text",
            "The exact note text to save. Exclude personal data.",
        ),
    ]

    # Strict mode requires every declared property and rejects unknown ones.
    return [
        {
            "type": "function",
            "name": name,
            "description": description,
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    argument: {"type": "string", "description": argument_description},
                },
                "required": [argument],
                "additionalProperties": False,
            },
        }
        for name, description, argument, argument_description in definitions
    ]


def validate_govuk_path(path: str) -> str:
    """Return a GOV.UK page path or raise ValueError if it is invalid."""
    # Require a single leading slash and nonempty segments. A slug allowlist
    # excludes hostnames in URL syntax, traversal, and encoded separators.
    if not isinstance(path, str) or not re.fullmatch(
        r"/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", path
    ):
        raise ValueError("Expected a GOV.UK page path such as /renew-adult-passport.")

    return path


def get_govuk_page(path: str, *, session) -> dict:
    """Fetch a Content API item using a requests-compatible HTTP session."""
    # Build both URLs from the validated path and a fixed GOV.UK origin.
    path = validate_govuk_path(path)
    origin = "https://www.gov.uk"
    # Disable automatic redirects because a redirect could point outside GOV.UK.
    response = session.get(
        f"{origin}/api/content{path}",
        headers={"Accept": "application/json"},
        timeout=10,
        allow_redirects=False,
    )

    # Raise for HTTP errors and reject redirects before reading the body.
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError(f"Unexpected GOV.UK response status: {response.status_code}.")

    # Content schemas vary by document type, but each item is a JSON object.
    content = response.json()
    if not isinstance(content, dict):
        raise ValueError("Expected a JSON object from the GOV.UK Content API.")
    # Carry the public page URL forward for citations in the final answer.
    return {"url": f"{origin}{path}", "content": content}


def extract_govuk_page_text(page: dict) -> dict[str, str]:
    """Convert a fetched Content API item into guidance text with its source URL."""
    from bs4 import BeautifulSoup

    content = page["content"]
    details = content.get("details") or {}
    sections = []

    # Standalone guidance puts the body in details. Guides use ordered parts.
    for section in details.get("parts") or [details]:
        body = section.get("body")
        if isinstance(body, list):
            # When several renditions are present, select the HTML rendition.
            body = next(
                (item.get("content") for item in body if item.get("content_type") == "text/html"),
                None,
            )
        if not isinstance(body, str):
            continue

        # Extract text from the HTML without fetching links or embedded resources.
        text = BeautifulSoup(body, "html.parser").get_text(" ", strip=True)
        if text:
            title = section.get("title")
            sections.append(f"{title}\n{text}" if title else text)

    if not sections:
        # Signal that this page has no extractable text for grounding an answer.
        raise ValueError("This GOV.UK page has no supported guidance body.")

    return {
        "url": page["url"],
        "title": content.get("title") or "",
        "text": "\n\n".join(sections),
    }


def search_govuk(query: str, *, session) -> list[dict[str, str]]:
    """Return ranked search results that can be fetched as GOV.UK pages."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Enter a nonempty GOV.UK search query.")

    # Let the HTTP session encode the query and request only the fields we use. For now limit to 5 results
    # Search results are candidates for a later Content API request.
    response = session.get(
        "https://www.gov.uk/api/search.json",
        params={"q": query.strip(), "count": 5, "fields": "link,title,description"},
        headers={"Accept": "application/json"},
        timeout=10,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError(f"Unexpected GOV.UK search status: {response.status_code}.")

    payload = response.json()
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        raise ValueError("Expected a results list from the GOV.UK Search API.")

    # Keep the API's ranking and skip links the page fetcher cannot accept.
    pages = []
    for result in results:
        if not isinstance(result, dict):
            continue
        try:
            path = validate_govuk_path(result.get("link"))
        except ValueError:
            continue
        # This path can be passed directly to the page fetcher.
        pages.append({
            "path": path,
            "title": result.get("title") or "",
            "description": result.get("description") or "",
        })
    return pages


def save_note(text: str, *, notes_dir: Path) -> dict[str, str]:
    """Save an approved note to a new UTF-8 file in the configured directory."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Enter nonempty text for the note.")

    # The caller supplies the directory and the filesystem allocates the name.
    # Model-supplied text is used only as the contents of the file.
    notes_dir.mkdir(parents=True, exist_ok=True)
    note = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=notes_dir,
        prefix="note-", suffix=".txt", delete=False,
    )
    try:
        # Closing the file flushes buffered text before we report success.
        with note:
            note.write(text)
    except OSError:
        # Remove an incomplete note if writing or closing the file fails.
        Path(note.name).unlink(missing_ok=True)
        raise

    return {"filename": Path(note.name).name}
