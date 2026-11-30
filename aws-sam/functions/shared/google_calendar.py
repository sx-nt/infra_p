"""Importação de restrições de horário a partir do Google Calendar.

O frontend obtém do Google um token de acesso de leitura da agenda
(escopo calendar.readonly) e o envia uma única vez; o backend consulta os
horários ocupados (API freeBusy) e transforma compromissos que se repetem
semanalmente em bloqueios. O token não é armazenado.
"""

import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"
CALENDAR_LIST_URL = "https://www.googleapis.com/calendar/v3/users/me/calendarList?minAccessRole=freeBusyReader&maxResults=100"
MAX_CALENDARS = 50
# Horário de Brasília (sem horário de verão desde 2019).
LOCAL_TZ = timezone(timedelta(hours=-3), "America/Sao_Paulo")
WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
LOOKAHEAD_WEEKS = 4
# Um compromisso vira restrição semanal se aparecer em pelo menos 2 semanas.
MIN_OCCURRENCES = 2
# Eventos de dia inteiro (ou muito longos) não representam horários de aula.
MAX_EVENT_HOURS = 12


class CalendarError(Exception):
    pass


def _request(url, access_token, body=None, opener=urllib.request.urlopen):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
        method="POST" if body is not None else "GET",
    )
    try:
        with opener(request, timeout=10) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise CalendarError("A autorização do Google expirou ou foi negada. Autorize novamente.")
        raise CalendarError(f"O Google Calendar respondeu com erro {error.code}. Tente mais tarde.")
    except (urllib.error.URLError, TimeoutError):
        raise CalendarError("O Google Calendar está indisponível no momento. Tente mais tarde.")


def calendar_ids(access_token, opener=urllib.request.urlopen):
    """Agendas que o usuário mostra no Google Calendar (não só a principal)."""
    items = _request(CALENDAR_LIST_URL, access_token, opener=opener).get("items", [])
    ids = [c["id"] for c in items if c.get("primary") or c.get("selected")]
    return ids[:MAX_CALENDARS] or ["primary"]


def fetch_busy(access_token, now=None, opener=urllib.request.urlopen):
    """Consulta os intervalos ocupados de todas as agendas visíveis nas próximas semanas."""
    now = now or datetime.now(timezone.utc)
    ids = calendar_ids(access_token, opener)
    payload = _request(FREEBUSY_URL, access_token, {
        "timeMin": now.isoformat(),
        "timeMax": (now + timedelta(weeks=LOOKAHEAD_WEEKS)).isoformat(),
        "timeZone": "America/Sao_Paulo",
        "items": [{"id": calendar_id} for calendar_id in ids],
    }, opener=opener)
    calendars = payload.get("calendars", {})
    readable = [c for c in calendars.values() if not c.get("errors")]
    if calendars and not readable:
        raise CalendarError("Não foi possível ler as agendas do Google.")
    return [interval for calendar in readable for interval in calendar.get("busy", [])]


def weekly_restrictions(busy):
    """Converte intervalos ocupados em bloqueios semanais recorrentes.

    Retorna (restrições, resumo). Eventos únicos e de dia inteiro não viram
    bloqueios, porque a disponibilidade é semanal; o resumo informa quantos foram
    ignorados para a tela explicar o resultado.
    """
    weeks_by_slot, long_events, seen = {}, 0, set()
    for interval in busy:
        key_raw = (interval["start"], interval["end"])
        if key_raw in seen:  # o mesmo evento em duas agendas
            continue
        seen.add(key_raw)
        start = datetime.fromisoformat(interval["start"].replace("Z", "+00:00")).astimezone(LOCAL_TZ)
        end = datetime.fromisoformat(interval["end"].replace("Z", "+00:00")).astimezone(LOCAL_TZ)
        if end - start >= timedelta(hours=MAX_EVENT_HOURS) or end <= start:
            long_events += 1
            continue
        if end.date() != start.date():
            end = start.replace(hour=23, minute=59)
        key = (WEEKDAYS[start.weekday()], start.strftime("%H:%M"), end.strftime("%H:%M"))
        weeks_by_slot.setdefault(key, set()).add(start.isocalendar()[:2])

    restrictions = [
        {"day": day, "start": start, "end": end, "type": "BLOCKED", "origin": "GOOGLE"}
        for (day, start, end), weeks in weeks_by_slot.items()
        if len(weeks) >= MIN_OCCURRENCES
    ]
    single = sum(1 for weeks in weeks_by_slot.values() if len(weeks) < MIN_OCCURRENCES)
    summary = {"found": len(seen), "recurring": len(restrictions), "single": single, "allDay": long_events}
    return sorted(restrictions, key=lambda r: (WEEKDAYS.index(r["day"]), r["start"])), summary


def describe(summary):
    """Mensagem para a tela explicando o que foi importado e o que não foi."""
    if summary["found"] == 0:
        return f"Nenhum compromisso encontrado nas suas agendas do Google nas próximas {LOOKAHEAD_WEEKS} semanas."
    parts = [f"Encontramos {summary['found']} compromisso(s) nas próximas {LOOKAHEAD_WEEKS} semanas."]
    if summary["recurring"]:
        parts.append(f"{summary['recurring']} se repete(m) toda semana e virou(aram) bloqueio.")
    else:
        parts.append("Nenhum se repete toda semana, então nenhum bloqueio foi criado.")
    ignored = []
    if summary["single"]:
        ignored.append(f"{summary['single']} evento(s) único(s)")
    if summary["allDay"]:
        ignored.append(f"{summary['allDay']} evento(s) de dia inteiro")
    if ignored:
        parts.append(" e ".join(ignored) + " não entra(m), porque a disponibilidade é semanal;"
                     " se precisar, adicione esses horários manualmente.")
    return " ".join(parts)
