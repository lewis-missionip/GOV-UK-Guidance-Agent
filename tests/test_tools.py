"""Offline regression checks for GOV.UK tools."""

from unittest.mock import Mock

from govuk_agent.tools import extract_govuk_page_text, get_govuk_page, search_govuk


def test_get_govuk_page_keeps_requests_on_govuk():
    """Verify that page retrieval rejects unsafe paths and stops at redirects."""
    session = Mock()
    response = session.get.return_value
    response.status_code = 200
    response.json.return_value = {"title": "Renew an adult passport"}

    # Fetch JSON from the Content API, then return the public URL for citations.
    path = "/renew-adult-passport"
    page = get_govuk_page(path, session=session)
    session.get.assert_called_once_with(
        "https://www.gov.uk/api/content/renew-adult-passport",
        headers={"Accept": "application/json"}, timeout=10, allow_redirects=False,
    )
    assert page == {
        "url": "https://www.gov.uk/renew-adult-passport",
        "content": {"title": "Renew an adult passport"},
    }

    # Even if the HTTP client considers a redirect successful, the fetcher
    # rejects it before reading the response body.
    response.json.reset_mock()
    response.status_code = 302
    try:
        get_govuk_page(path, session=session)
    except ValueError as error:
        assert "302" in str(error)
    else:
        raise AssertionError("Expected a redirect to be rejected.")
    response.json.assert_not_called()

    # Unsafe paths must fail validation before they reach the HTTP client.
    session.get.reset_mock()
    for unsafe_path in ("https://example.com/page", "//example.com/page", "/a/../b", "/a/%2e%2e/b"):
        try:
            get_govuk_page(unsafe_path, session=session)
        except ValueError:
            continue
        raise AssertionError(f"Accepted an unsafe page path: {unsafe_path}")
    session.get.assert_not_called()


def test_search_govuk_returns_ranked_page_candidates():
    """Verify the search request and the result shape used by page retrieval."""
    session = Mock()
    response = session.get.return_value
    response.status_code = 200
    response.json.return_value = {
        "results": [
            {"link": "/renew-adult-passport", "title": "Renew", "description": "Renew online"},
            {"link": "https://example.com/passports", "title": "External result"},
            {"link": "/apply-first-adult-passport", "title": "Apply"},
        ],
    }

    # Pass the query as a parameter so the HTTP client handles encoding.
    # Leading and trailing spaces are removed while punctuation is preserved.
    results = search_govuk("  passport & travel  ", session=session)
    session.get.assert_called_once_with(
        "https://www.gov.uk/api/search.json",
        params={"q": "passport & travel", "count": 5, "fields": "link,title,description"},
        headers={"Accept": "application/json"}, timeout=10, allow_redirects=False,
    )

    # The fetchable results keep their original order after the external link
    # is skipped. A missing description becomes an empty string.
    assert results == [
        {"path": "/renew-adult-passport", "title": "Renew", "description": "Renew online"},
        {"path": "/apply-first-adult-passport", "title": "Apply", "description": ""},
    ]


def test_extract_govuk_page_text_reads_standalone_and_guide_bodies():
    """Verify that supported Content API body formats yield readable guidance."""
    url = "https://www.gov.uk/renew-adult-passport"
    title = "Renew an adult passport"

    # Standalone pages supply one HTML body. Decode entities and retain the
    # public citation URL alongside the extracted text.
    standalone = {
        "url": url,
        "content": {"title": title, "details": {"body": "<p>Apply online &amp; pay the fee.</p>"}},
    }
    assert extract_govuk_page_text(standalone) == {
        "url": url, "title": title, "text": "Apply online & pay the fee.",
    }

    # A guide supplies ordered chapters. Where a chapter has multiple body
    # representations, use its HTML rendition and keep the chapter heading.
    guide = {
        "url": url,
        "content": {
            "title": title,
            "details": {
                "parts": [
                    {"title": "Before you start", "body": "<p>Check your details.</p>"},
                    {
                        "title": "Apply online",
                        "body": [
                            {"content_type": "text/govspeak", "content": "Draft source"},
                            {"content_type": "text/html", "content": "<p>Submit your application.</p>"},
                        ],
                    },
                ],
            },
        },
    }
    assert extract_govuk_page_text(guide) == {
        "url": url,
        "title": title,
        "text": "Before you start\nCheck your details.\n\nApply online\nSubmit your application.",
    }
