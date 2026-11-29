"""Обробка непередбачених помилок (ЛР3).

DEBUG=true (лише sandbox): Starlette показує розробнику повний стектрейс — зручно для відладки.
DEBUG=false (production):  користувач бачить коротке повідомлення і код звернення, а стектрейс
                           пишеться лише в журнал сервера з тим самим кодом. Так внутрішня будова
                           (шляхи до файлів, SQL, версії бібліотек) не розкривається назовні,
                           а підтримка за кодом звернення знаходить потрібний запис у журналі.
"""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

logger = logging.getLogger("app.errors")

PUBLIC_MESSAGE = "Внутрішня помилка сервера. Спробуйте пізніше або зверніться до підтримки."

_HTML = """<!DOCTYPE html>
<html lang="uk"><head><meta charset="utf-8"><title>Помилка сервера</title>
<style>body{{font:16px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;background:#f4f5f7;
color:#1d2433}} main{{max-width:520px;margin:12vh auto;background:#fff;
border:1px solid #e1e4ea;border-radius:10px;
padding:28px}}code{{background:#eef2f8;padding:2px 6px;border-radius:4px}}</style></head>
<body><main><h1>Щось пішло не так</h1><p>{message}</p>
<p>Код звернення: <code>{error_id}</code></p>
<p><a href="/ui">На головну</a></p></main></body></html>
"""


async def unhandled_exception(request: Request, exc: Exception) -> Response:
    error_id = uuid.uuid4().hex[:12]
    # Повний стектрейс — лише в журнал сервера.
    logger.exception(
        "Необроблена помилка %s %s [error_id=%s]",
        request.method,
        request.url.path,
        error_id,
        exc_info=exc,
    )
    if "text/html" in request.headers.get("accept", "") and not request.url.path.startswith("/api"):
        page = _HTML.format(message=PUBLIC_MESSAGE, error_id=error_id)
        return HTMLResponse(page, status_code=500)
    return JSONResponse({"detail": PUBLIC_MESSAGE, "error_id": error_id}, status_code=500)


def register_error_handlers(app: FastAPI) -> None:
    # Обробник для Exception Starlette передає в ServerErrorMiddleware: він спрацьовує для
    # будь-якої необробленої помилки. При debug=True middleware показує стектрейс замість нього.
    app.add_exception_handler(Exception, unhandled_exception)
