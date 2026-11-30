"""Integração com o Google Calendar (API do Google simulada)."""

import io
import json
import urllib.error
from datetime import datetime, timezone

import boto3
import pytest

from shared import app, google_calendar
from support import TEACHER


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def event(summary, start, end, series=None, **extra):
    item = {"summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end}, **extra}
    if series:
        item["recurringEventId"] = series
    return item


def fake_google(calendars, events_by_calendar, series_rules=None):
    """Opener que responde como a API do Google Calendar."""
    calls = []

    def opener(request, timeout):
        calls.append(request)
        url = request.full_url
        if "calendarList" in url:
            return FakeResponse(json.dumps({"items": calendars}).encode())
        for calendar_id, events in events_by_calendar.items():
            prefix = f"/calendars/{calendar_id.replace('@', '%40')}/events"
            if prefix + "?" in url:
                return FakeResponse(json.dumps({"items": events}).encode())
            if prefix + "/" in url:
                series = url.rsplit("/", 1)[1]
                return FakeResponse(json.dumps({"recurrence": (series_rules or {}).get(series, [])}).encode())
        raise AssertionError(f"URL inesperada: {url}")

    return opener, calls


NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_weekly_series_becomes_block_even_with_one_occurrence():
    opener, _ = fake_google(
        [{"id": "eu@gmail.com", "primary": True}],
        {"eu@gmail.com": [
            event("Aula de inglês", "2026-12-21T19:00:00-03:00", "2026-12-21T20:30:00-03:00", series="ingles"),
            event("Dentista", "2026-12-09T14:00:00-03:00", "2026-12-09T15:00:00-03:00"),
            {"summary": "Feriado", "start": {"date": "2026-12-25"}, "end": {"date": "2026-12-26"}},
            event("Reunião recusada", "2026-12-10T10:00:00-03:00", "2026-12-10T11:00:00-03:00",
                  attendees=[{"self": True, "responseStatus": "declined"}]),
            event("Cancelado", "2026-12-11T10:00:00-03:00", "2026-12-11T11:00:00-03:00", status="cancelled"),
        ]},
        {"ingles": ["RRULE:FREQ=WEEKLY;BYDAY=MO"]},
    )
    occurrences = google_calendar.fetch_events("tok", now=NOW, opener=opener)
    restrictions, summary, details = google_calendar.analyze(occurrences)
    assert restrictions == [{"day": "MON", "start": "19:00", "end": "20:30", "type": "BLOCKED", "origin": "GOOGLE"}]
    assert summary == {"found": 3, "recurring": 1, "single": 1, "allDay": 1}
    assert [(d["title"], d["status"]) for d in details] == [
        ("Aula de inglês", "IMPORTED"), ("Dentista", "SINGLE"), ("Feriado", "ALL_DAY"),
    ]


def test_events_marked_as_free_and_other_calendars_are_read():
    opener, calls = fake_google(
        [{"id": "eu@gmail.com", "primary": True},
         {"id": "aulas@group.calendar.google.com", "selected": True},
         {"id": "oculta@group.calendar.google.com", "selected": False}],
        {"eu@gmail.com": [],
         "aulas@group.calendar.google.com": [
             event("Monitoria", "2026-12-08T08:00:00-03:00", "2026-12-08T10:00:00-03:00", transparency="transparent"),
             event("Monitoria", "2026-12-15T08:00:00-03:00", "2026-12-15T10:00:00-03:00", transparency="transparent"),
         ]},
    )
    restrictions, summary, _ = google_calendar.analyze(google_calendar.fetch_events("tok", now=NOW, opener=opener))
    assert [(r["day"], r["start"]) for r in restrictions] == [("TUE", "08:00")]
    assert not any("oculta" in c.full_url for c in calls)
    assert calls[1].headers["Authorization"] == "Bearer tok"


def test_monthly_series_is_not_weekly():
    opener, _ = fake_google(
        [{"id": "eu@gmail.com", "primary": True}],
        {"eu@gmail.com": [event("Conselho", "2026-12-03T14:00:00-03:00", "2026-12-03T16:00:00-03:00", series="conselho")]},
        {"conselho": ["RRULE:FREQ=MONTHLY"]},
    )
    restrictions, summary, _ = google_calendar.analyze(google_calendar.fetch_events("tok", now=NOW, opener=opener))
    assert restrictions == [] and summary["single"] == 1


def test_description_explains_what_was_ignored():
    text = google_calendar.describe({"found": 5, "recurring": 0, "single": 3, "allDay": 2})
    assert "Encontramos 5 compromisso(s)" in text
    assert "nenhum bloqueio foi criado" in text
    assert "3 evento(s) único(s) e 2 evento(s) de dia inteiro" in text
    assert "Nenhum compromisso encontrado" in google_calendar.describe({"found": 0, "recurring": 0, "single": 0, "allDay": 0})


@pytest.mark.parametrize("error, kind", [
    (urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b"{}")), google_calendar.AuthorizationExpired),
    (urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b'{"error": "invalid_grant"}')), google_calendar.AuthorizationExpired),
    (urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO(b"{}")), google_calendar.CalendarError),
    (urllib.error.URLError("sem rede"), google_calendar.CalendarError),
])
def test_google_errors_are_explained(error, kind):
    def opener(request, timeout):
        raise error

    with pytest.raises(kind):
        google_calendar.calendar_ids("tok", opener=opener)


# --- Fluxo pela API ---

@pytest.fixture
def google(monkeypatch, aws):
    """Cliente OAuth configurado e Google simulado nas chamadas de rede."""
    boto3.client("ssm", region_name="us-east-1").put_parameter(
        Name="/classly/test/google-client-secret", Value="segredo", Type="SecureString")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cliente.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET_PARAM", "/classly/test/google-client-secret")
    monkeypatch.setenv("GOOGLE_TOKENS_PREFIX", "/classly/test/google-tokens")
    monkeypatch.setattr(google_calendar, "_client_secret", None)
    state = {"events": [], "refresh_ok": True, "codes": []}

    def fake_exchange(code, opener=None):
        state["codes"].append(code)
        return {"access_token": "a", "refresh_token": f"refresh-{code}"}

    def fake_access(refresh_token, opener=None):
        if not state["refresh_ok"]:
            raise google_calendar.AuthorizationExpired("A autorização do Google venceu ou foi revogada. Conecte a agenda novamente.")
        return "access"

    monkeypatch.setattr(google_calendar, "exchange_code", fake_exchange)
    monkeypatch.setattr(google_calendar, "access_token", fake_access)
    monkeypatch.setattr(google_calendar, "fetch_events", lambda token: state["events"])
    monkeypatch.setattr(google_calendar, "forget", lambda teacher_id: boto3.client("ssm", region_name="us-east-1").delete_parameter(
        Name=f"/classly/test/google-tokens/{teacher_id}"))
    return state


def weekly(title, day_iso, start, end):
    return {"title": title, "start": datetime.fromisoformat(f"{day_iso}T{start}:00-03:00"),
            "end": datetime.fromisoformat(f"{day_iso}T{end}:00-03:00"), "allDay": False, "series": title, "weekly": True}


def test_connect_sync_and_auto_update(api, catalog, google):
    tid = catalog["teacher"]["teacherId"]
    path = f"/teachers/{tid}/availability/google"
    api("PUT", f"/teachers/{tid}/availability", {"availability": [{"day": "FRI", "start": "08:00", "end": "12:00"}]}, email=TEACHER)
    assert api("GET", path, email=TEACHER)[1]["status"] == "DISCONNECTED"

    google["events"] = [weekly("Aula", "2026-12-07", "19:00", "21:00")]
    status, result = api("POST", path, {"code": "abc"}, email=TEACHER)
    assert status == 200 and result["status"] == "CONNECTED" and result["imported"] == 1
    assert result["details"][0] == {"title": "Aula", "day": "MON", "start": "19:00", "end": "21:00", "status": "IMPORTED"}
    stored = boto3.client("ssm", region_name="us-east-1").get_parameter(
        Name=f"/classly/test/google-tokens/{tid}", WithDecryption=True)["Parameter"]
    assert stored["Value"] == "refresh-abc" and stored["Type"] == "SecureString"

    # Um evento novo aparece na agenda: a sincronização automática pega sozinha.
    google["events"].append(weekly("Reunião", "2026-12-09", "14:00", "15:00"))
    assert app.calendar_sync_handler({}, None) == {"synced": 1, "expired": 0, "failed": 0}
    entries = {(e["day"], e["start"], e["origin"]) for e in api("GET", f"/teachers/{tid}/availability", email=TEACHER)[1]}
    assert entries == {("FRI", "08:00", "MANUAL"), ("MON", "19:00", "GOOGLE"), ("WED", "14:00", "GOOGLE")}

    # Sincronizar agora (sem novo código) usa a autorização guardada.
    google["events"] = []
    status, result = api("POST", path, {}, email=TEACHER)
    assert status == 200 and result["imported"] == 0
    link = api("GET", path, email=TEACHER)[1]
    assert link["status"] == "CONNECTED" and link["lastSyncAt"] and link["lastSummary"]["found"] == 0


def test_expired_authorization_is_reported(api, catalog, google):
    tid = catalog["teacher"]["teacherId"]
    path = f"/teachers/{tid}/availability/google"
    api("POST", path, {"code": "abc"}, email=TEACHER)
    google["refresh_ok"] = False
    assert app.calendar_sync_handler({}, None) == {"synced": 0, "expired": 1, "failed": 0}
    link = api("GET", path, email=TEACHER)[1]
    assert link["status"] == "EXPIRED" and "Conecte a agenda novamente" in link["lastMessage"]
    status, body = api("POST", path, {}, email=TEACHER)
    assert status == 409 and body["status"] == "EXPIRED"
    # Reconectar volta a sincronizar.
    google["refresh_ok"] = True
    assert api("POST", path, {"code": "novo"}, email=TEACHER)[1]["status"] == "CONNECTED"


def test_disconnect_removes_authorization(api, catalog, google):
    tid = catalog["teacher"]["teacherId"]
    path = f"/teachers/{tid}/availability/google"
    api("POST", path, {"code": "abc"}, email=TEACHER)
    assert api("DELETE", path, email=TEACHER)[1]["status"] == "DISCONNECTED"
    assert api("GET", path, email=TEACHER)[1]["status"] == "DISCONNECTED"
    assert app.calendar_sync_handler({}, None) == {"synced": 0, "expired": 0, "failed": 0}


def test_only_the_teacher_connects_own_calendar(api, catalog, google):
    tid = catalog["teacher"]["teacherId"]
    status, body = api("POST", f"/teachers/{tid}/availability/google", {"code": "abc"})
    assert status == 403 and "própria agenda" in body["message"]
    assert api("GET", f"/teachers/{tid}/availability/google", email="intruso@classly.test")[0] == 403


def test_not_configured_is_explained(api, catalog, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.setattr(google_calendar, "_client_secret", None)
    tid = catalog["teacher"]["teacherId"]
    status, body = api("POST", f"/teachers/{tid}/availability/google", {"code": "abc"}, email=TEACHER)
    assert status == 502 and "não está configurada" in body["message"]
