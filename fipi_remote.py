"""Isolated client for FIPI's official short-answer validation endpoint.

This module has no database imports or initialization side effects.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

import truststore
truststore.inject_into_ssl()

import httpx


def check_fipi_remote(config: dict, submitted: Any) -> bool | None:
    """Validate one FIPI short answer through a warmed PHP session.

    FIPI status 3 means correct and 2 means incorrect. Statuses 0/1 and every
    unknown payload remain unverified; they never award points.
    """
    guid = str(config.get("fipi_guid", "")).strip()
    project = str(config.get("fipi_project", "")).strip()
    if not guid or not project or not isinstance(submitted, str):
        return None
    if not submitted.strip() or len(submitted) > 10000:
        raise HTTPException(status_code=422, detail="Некорректный краткий ответ.")

    base_url = "https://ege.fipi.ru/bank/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ru-RU,ru;q=0.9",
    }
    try:
        # Retry only transient connection failures. Do not retry HTTP 403/429:
        # those usually indicate access limits and should not be bypassed.
        transport = httpx.HTTPTransport(retries=2)
        with httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=httpx.Timeout(15.0, connect=7.0),
            follow_redirects=True,
            verify=True,
            transport=transport,
        ) as client:
            # FIPI's solve.php relies on a PHP session initialized by visiting
            # the bank, the selected project, and its questions page in order.
            index_page = client.get("index.php")
            index_page.raise_for_status()

            project_page = client.get(
                "index.php",
                params={"proj": project},
            )
            project_page.raise_for_status()

            questions_page = client.get(
                "questions.php",
                params={
                    "proj": project,
                    "page": 0,
                    "pagesize": 5,
                    "init_filter_themes": 1,
                },
            )
            questions_page.raise_for_status()

            response = client.post(
                "solve.php",
                data={
                    "proj": project,
                    "guid": guid,
                    "answer": submitted,
                    "chkcode": "",
                    "ajax": "1",
                },
                headers={
                    "Referer": str(questions_page.url),
                    "Origin": "https://ege.fipi.ru",
                },
            )
            response.raise_for_status()
            status = response.content.decode("cp1251", errors="strict").strip().lstrip("\\ufeff")
    except (httpx.HTTPError, UnicodeError):
        return None

    if status == "3":
        return True
    if status == "2":
        return False
    return None
