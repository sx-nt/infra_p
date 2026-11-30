"""Integração com o Google Calendar.

O professor conecta a agenda uma vez (código de autorização com escopo
calendar.readonly); o backend guarda a autorização de longo prazo (refresh
token) criptografada no SSM Parameter Store e sincroniza sozinho, de hora em
hora. Compromissos que se repetem toda semana viram bloqueios; eventos únicos e
de dia inteiro são listados, mas não bloqueiam, porque a disponibilidade é
semanal.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import ClientError

API = "https://www.googleapis.com/calendar/v3"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
MAX_CALENDARS = 50
# Horário de Brasília (sem horário de verão desde 2019).
LOCAL_TZ = timezone(timedelta(hours=-3), "America/Sao_Paulo")
WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
LOOKAHEAD_WEEKS = 4
# Sem regra de repetição, um horário vira bloqueio se aparecer em 2 semanas.
MIN_OCCURRENCES = 2
MAX_DETAILS = 30


class CalendarError(Exception):
    pass


class AuthorizationExpired(CalendarError):
    pass


# --- HTTP ---

def _request(url, access_token=None, body=None, form=None, opener=urllib.request.urlopen):
    headers = {"Authorization": f"Bearer {access_token}"} if access_token else {}
    data = None
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    if form is not None:
        data, headers["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with opener(request, timeout=10) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read() or b"{}").get("error", "")
        except ValueError:
            pass
        if error.code in (400, 401) and detail in ("invalid_grant", "unauthorized_client") or error.code == 401:
            raise AuthorizationExpired("A autorização do Google venceu ou foi revogada. Conecte a agenda novamente.")
        if error.code == 403:
            raise CalendarError("O Google negou o acesso à agenda. Conecte a agenda novamente.")
        raise CalendarError(f"O Google Calendar respondeu com erro {error.code}. Tente mais tarde.")
    except (urllib.error.URLError, TimeoutError):
        raise CalendarError("O Google Calendar está indisponível no momento. Tente mais tarde.")


# --- Credenciais do cliente OAuth e autorização do professor ---

_client_secret = None


def _client():
    global _client_secret
    client_id = os.environ.get("GOOGLE_CLIENT_ID")
    parameter = os.environ.get("GOOGLE_CLIENT_SECRET_PARAM")
    if not client_id or not parameter:
        raise CalendarError("A integração com o Google Calendar não está configurada.")
    if _client_secret is None:
        _client_secret = _ssm().get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]
    return client_id, _client_secret


def _ssm():
    return boto3.client("ssm", region_name=os.environ.get("AWS_REGION", "us-east-1"))


def _token_parameter(teacher_id):
    return f"{os.environ.get('GOOGLE_TOKENS_PREFIX', '/classly/local/google-tokens')}/{teacher_id}"


def exchange_code(code, opener=urllib.request.urlopen):
    """Troca o código da tela de consentimento por tokens (fluxo popup do Google)."""
    client_id, secret = _client()
    tokens = _request(TOKEN_URL, form={
        "code": code, "client_id": client_id, "client_secret": secret,
        "redirect_uri": "postmessage", "grant_type": "authorization_code",
    }, opener=opener)
    if not tokens.get("refresh_token"):
        raise CalendarError("O Google não liberou o acesso contínuo à agenda. Conecte novamente e aceite todas as permissões.")
    return tokens


def access_token(refresh_token, opener=urllib.request.urlopen):
    client_id, secret = _client()
    return _request(TOKEN_URL, form={
        "refresh_token": refresh_token, "client_id": client_id,
        "client_secret": secret, "grant_type": "refresh_token",
    }, opener=opener)["access_token"]


def save_refresh_token(teacher_id, refresh_token):
    _ssm().put_parameter(Name=_token_parameter(teacher_id), Value=refresh_token, Type="SecureString", Overwrite=True)


def _not_found(error):
    return error.response["Error"]["Code"] == "ParameterNotFound"


def load_refresh_token(teacher_id):
    try:
        return _ssm().get_parameter(Name=_token_parameter(teacher_id), WithDecryption=True)["Parameter"]["Value"]
    except ClientError as error:
        if _not_found(error):
            raise AuthorizationExpired("A agenda do Google não está conectada.")
        raise


def forget(teacher_id, opener=urllib.request.urlopen):
    """Revoga a autorização no Google (se possível) e apaga o token guardado."""
    ssm = _ssm()
    try:
        token = ssm.get_parameter(Name=_token_parameter(teacher_id), WithDecryption=True)["Parameter"]["Value"]
    except ClientError as error:
        if _not_found(error):
            return
        raise
    try:
        _request(REVOKE_URL, form={"token": token}, opener=opener)
    except CalendarError:
        pass  # Mesmo sem revogar no Google, o Classly deixa de usar o token.
    ssm.delete_parameter(Name=_token_parameter(teacher_id))


# --- Leitura dos eventos ---

def calendar_ids(token, opener=urllib.request.urlopen):
    """Agendas que o usuário mostra no Google Calendar (não só a principal)."""
    items = _request(f"{API}/users/me/calendarList?minAccessRole=reader&maxResults=100", token, opener=opener).get("items", [])
    ids = [c["id"] for c in items if c.get("primary") or c.get("selected")]
    return ids[:MAX_CALENDARS] or ["primary"]


def _when(value):
    if "dateTime" in value:
        return datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00")).astimezone(LOCAL_TZ), False
    return datetime.fromisoformat(value["date"]).replace(tzinfo=LOCAL_TZ), True


def _declined(event):
    return any(a.get("self") and a.get("responseStatus") == "declined" for a in event.get("attendees", []))


def _weekly(recurrence):
    return any(re.search(r"FREQ=(WEEKLY|DAILY)", rule or "") for rule in recurrence or [])


def fetch_events(token, now=None, opener=urllib.request.urlopen):
    """Ocorrências das próximas semanas em todas as agendas visíveis.

    Cada item: título, início, fim, dia inteiro e se pertence a uma série que se
    repete toda semana (pela regra RRULE do próprio evento).
    """
    now = now or datetime.now(timezone.utc)
    window = urllib.parse.urlencode({
        "timeMin": now.isoformat(), "timeMax": (now + timedelta(weeks=LOOKAHEAD_WEEKS)).isoformat(),
        "singleEvents": "true", "orderBy": "startTime", "maxResults": "2500",
    })
    occurrences, series_rules = [], {}
    for calendar_id in calendar_ids(token, opener):
        quoted = urllib.parse.quote(calendar_id, safe="")
        try:
            events = _request(f"{API}/calendars/{quoted}/events?{window}", token, opener=opener).get("items", [])
        except AuthorizationExpired:
            raise
        except CalendarError:
            continue  # Uma agenda com problema não impede a leitura das outras.
        for event in events:
            if event.get("status") == "cancelled" or _declined(event) or "start" not in event:
                continue
            series = event.get("recurringEventId")
            if series and series not in series_rules:
                try:
                    parent = _request(f"{API}/calendars/{quoted}/events/{urllib.parse.quote(series, safe='')}", token, opener=opener)
                    series_rules[series] = _weekly(parent.get("recurrence"))
                except AuthorizationExpired:
                    raise
                except CalendarError:
                    series_rules[series] = None
            start, all_day = _when(event["start"])
            end, _ = _when(event.get("end", event["start"]))
            occurrences.append({
                "title": event.get("summary") or "(sem título)", "start": start, "end": end,
                "allDay": all_day, "series": series, "weekly": series_rules.get(series),
            })
    return occurrences


def analyze(occurrences):
    """Converte as ocorrências em bloqueios semanais e explica cada compromisso.

    Retorna (restrições, resumo, detalhes).
    """
    slots, groups = {}, {}
    for item in occurrences:
        if item["allDay"] or item["end"] - item["start"] >= timedelta(hours=12) or item["end"] <= item["start"]:
            key = ("allDay", item["title"])
            groups.setdefault(key, {"title": item["title"], "kind": "allDay", "slots": set()})
            continue
        end = item["end"] if item["end"].date() == item["start"].date() else item["start"].replace(hour=23, minute=59)
        slot = (WEEKDAYS[item["start"].weekday()], item["start"].strftime("%H:%M"), end.strftime("%H:%M"))
        slots.setdefault(slot, {"weeks": set(), "weekly": False})
        slots[slot]["weeks"].add(item["start"].isocalendar()[:2])
        slots[slot]["weekly"] |= bool(item["weekly"])
        key = (item["series"] or item["title"], slot)
        groups.setdefault(key, {"title": item["title"], "slot": slot, "weekly": bool(item["weekly"])})

    blocked = {s for s, info in slots.items() if info["weekly"] or len(info["weeks"]) >= MIN_OCCURRENCES}
    restrictions = sorted(
        ({"day": d, "start": s, "end": e, "type": "BLOCKED", "origin": "GOOGLE"} for d, s, e in blocked),
        key=lambda r: (WEEKDAYS.index(r["day"]), r["start"]),
    )

    details = []
    for group in groups.values():
        if group.get("kind") == "allDay":
            details.append({"title": group["title"], "status": "ALL_DAY"})
            continue
        day, start, end = group["slot"]
        status = "IMPORTED" if group["slot"] in blocked else "SINGLE"
        details.append({"title": group["title"], "day": day, "start": start, "end": end, "status": status})
    order = {"IMPORTED": 0, "SINGLE": 1, "ALL_DAY": 2}
    details.sort(key=lambda d: (order[d["status"]], WEEKDAYS.index(d.get("day", "SUN")), d.get("start", ""), d["title"]))

    summary = {
        "found": len(details),
        "recurring": len(restrictions),
        "single": sum(1 for d in details if d["status"] == "SINGLE"),
        "allDay": sum(1 for d in details if d["status"] == "ALL_DAY"),
    }
    return restrictions, summary, details[:MAX_DETAILS]


def describe(summary):
    """Mensagem para a tela explicando o que foi importado e o que não foi."""
    if summary["found"] == 0:
        return f"Nenhum compromisso encontrado nas suas agendas do Google nas próximas {LOOKAHEAD_WEEKS} semanas."
    parts = [f"Encontramos {summary['found']} compromisso(s) nas próximas {LOOKAHEAD_WEEKS} semanas."]
    if summary["recurring"]:
        parts.append(f"{summary['recurring']} horário(s) que se repete(m) toda semana virou(aram) bloqueio.")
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
