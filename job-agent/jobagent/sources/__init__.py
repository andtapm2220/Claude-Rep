from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Callable

from ..http import Http
from ..models import Job

# Firma común: fetch(cfg_fuente, cfg_perfil, http, is_seen) -> list[Job]
Fetcher = Callable[[dict, dict, Http, Callable[[str], bool]], list[Job]]


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone(timedelta(hours=-4)))  # hora de Bolivia
    except ValueError:
        return None


def json_ld(html: str, type_: str) -> list[dict]:
    """Bloques schema.org del tipo pedido (p. ej. JobPosting, ItemList)."""
    out = []
    for raw in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(raw.strip())
        except json.JSONDecodeError:
            continue
        for d in data if isinstance(data, list) else data.get("@graph", [data]):
            if isinstance(d, dict) and d.get("@type") == type_:
                out.append(d)
    return out


def relative_date(text: str, now: datetime | None = None) -> datetime | None:
    """'Hace 9 horas', 'Ayer', 'Hace 3 días', 'Hace más de 30 días' -> datetime."""
    from ..models import norm

    t = norm(text)
    now = now or datetime.now(timezone.utc)
    if re.search(r"\b(?:hoy|minutos?|ahora|minutes?|just now|today)\b", t):
        return now
    if re.search(r"\b(?:ayer|yesterday)\b", t):
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\s*(hora|hour|dia|day|semana|week|mes|month)", t)
    if not m:
        return None
    n = int(m.group(1))
    unit = {"hour": "hora", "day": "dia", "week": "semana", "month": "mes"}.get(m.group(2), m.group(2))
    return now - {"hora": timedelta(hours=n), "dia": timedelta(days=n),
                  "semana": timedelta(weeks=n), "mes": timedelta(days=30 * n)}[unit]


MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}


def spanish_date(text: str) -> datetime | None:
    """Primera fecha tipo '10 de Noviembre de 2026' o '16 septiembre, 2026' en el texto."""
    m = re.search(r"(\d{1,2})\s*(?:de\s+)?(" + "|".join(MESES) + r")\s*,?\s*(?:de(?:l)?\s+)?(20\d\d)", text, re.I)
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), MESES[m.group(2).lower()], int(m.group(1)), 12, tzinfo=timezone(timedelta(hours=-4)))
    except ValueError:
        return None


def deadline_in_text(text: str) -> datetime | None:
    """Plazo de postulación: 'vence el 26 de noviembre 2026', 'hasta el lunes 16 de noviembre de 2026'...
    Si hay varios cargos con plazos distintos, devuelve el más tardío."""
    found = []
    text = re.sub(r"\s+", " ", text)  # "Envía tu oferta\\nhasta el lunes,\\n4 de enero de 2027": el plazo venía partido en renglones
    # "hasta" solo cuenta si habla de postular/enviar/recibir ("contrato hasta 2027" no es un plazo)
    for m in re.finditer(r"(?:vence|vencimiento|(?:postula\w*|env[ií]\w*|recib\w*|recepci[oó]n|present\w*)[^.\n]{0,40}?hasta|"
                         r"plazo|cierre|fecha l[ií]mite|deadline)[^.\n]{0,40}?"
                         r"(\d{1,2}\s*(?:de\s+)?(?:" + "|".join(MESES) + r")\s*,?\s*(?:de(?:l)?\s+)?20\d\d)", text, re.I):
        d = spanish_date(m.group(1))
        if d:
            found.append(d.replace(hour=23, minute=59))
    return max(found) if found else None


def _explorador(*args) -> list[Job]:
    from . import explorer  # carga la librería de Anthropic (lenta) solo si se usa

    return explorer.fetch(*args)


def all_fetchers() -> dict[str, Fetcher]:
    from . import (computrabajo, email_alerts, getonbrd, linkedin, reliefweb, remotive, trabajito,
                   trabajopolis, undp, watch)

    return {
        "pnud": undp.fetch,
        "vigia": watch.fetch,
        "email_alerts": email_alerts.fetch,
        "linkedin": linkedin.fetch,
        "reliefweb": reliefweb.fetch,
        "trabajito": trabajito.fetch,
        "computrabajo": computrabajo.fetch,
        "trabajopolis": trabajopolis.fetch,
        "getonbrd": getonbrd.fetch,
        "remotive": remotive.fetch,
        "explorador_web": _explorador,  # al final: es la fuente más cara
    }
