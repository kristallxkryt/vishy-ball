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
    """Ask FIPI to validate one short answer; never retrieve or guess its key.

    Returns True/False for FIPI's explicit correct/incorrect statuses, or None
    when the official service is unavailable or returns an unknown status.
    TLS verification stays enabled. No answer is sent for manual/long-text tasks.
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
        "Accept-Language": "ru-RU,ru;q=0.9",
    }
    try:
        with httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=httpx.Timeout(12.0, connect=6.0),
            follow_redirects=True,
            verify=True,
        ) as client:
            page = client.get(
                "questions.php",
                params={"proj": project, "page": 0, "pagesize": 10},
            )
            page.raise_for_status()
            fields = {
                "guid": (None, guid),
                "answer": (None, submitted),
                "ajax": (None, "1"),
                "proj": (None, project),
            }
            response = client.post(
                "solve.php",
                files=fields,
                headers={
                    "Referer": str(page.url),
                    "Origin": "https://ege.fipi.ru",
                },
            )
            response.raise_for_status()
            status = response.content.decode("cp1251", errors="replace").strip()
    except (httpx.HTTPError, UnicodeError):
        return None

    # FIPI solve.php status codes: 3 = correct, 2 = incorrect.
    # Unknown statuses remain pending; never infer correctness.
    if status == "3":
        return True
    if status == "2":
        return False
    return None

