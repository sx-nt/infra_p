"""Importação de restrições do Google Calendar (API simulada)."""

import io
import json
import urllib.error
from datetime import datetime, timezone

import pytest

from shared import app, google_calendar
from support import TEACHER


def busy(*intervals):
    return [{"start": s, "end": e} for s, e in intervals]


def test_recurring_commitments_become_weekly_blocks():
    restrictions, summary = google_calendar.weekly_restrictions(busy(
        # Toda segunda 08:00-10:00 (horário de Brasília), em duas semanas.
        ("2026-12-07T11:00:00Z", "2026-12-07T13:00:00Z"),
        ("2026-12-14T08:00:00-03:00", "2026-12-14T10:00:00-03:00"),
        # Compromisso isolado: não vira restrição semanal.
        ("2026-12-09T14:00:00-03:00", "2026-12-09T15:00:00-03:00"),
        # Eventos de dia inteiro: ignorados.
        ("2026-12-10T03:00:00Z", "2026-12-11T03:00:00Z"),
        ("2026-12-17T03:00:00Z", "2026-12-18T03:00:00Z"),
        # O mesmo evento visto em duas agendas conta uma vez.
        ("2026-12-14T08:00:00-03:00", "2026-12-14T10:00:00-03:00"),
    ))
    assert restrictions == [{"day": "MON", "start": "08:00", "end": "10:00", "type": "BLOCKED", "origin": "GOOGLE"}]
    assert summary == {"found": 5, "recurring": 1, "single": 1, "allDay": 2}


def test_description_explains_what_was_ignored():
    text = google_calendar.describe({"found": 5, "recurring": 0, "single": 3, "allDay": 2})
    assert "Encontramos 5 compromisso(s)" in text
    assert "nenhum bloqueio foi criado" in text
    assert "3 evento(s) único(s) e 2 evento(s) de dia inteiro" in text
    assert "Nenhum compromisso encontrado" in google_calendar.describe({"found": 0, "recurring": 0, "single": 0, "allDay": 0})


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_fetch_busy_reads_every_visible_calendar():
    calls = []

    def opener(request, timeout):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer tok"
        if "calendarList" in request.full_url:
            return FakeResponse(json.dumps({"items": [
                {"id": "eu@gmail.com", "primary": True},
                {"id": "aulas@group.calendar.google.com", "selected": True},
                {"id": "feriados@group.v.calendar.google.com", "selected": False},
            ]}).encode())
        return FakeResponse(json.dumps({"calendars": {
            "eu@gmail.com": {"busy": busy(("a", "b"))},
            "aulas@group.calendar.google.com": {"busy": busy(("c", "d"))},
        }}).encode())

    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert google_calendar.fetch_busy("tok", now=now, opener=opener) == busy(("a", "b"), ("c", "d"))
    body = json.loads(calls[1].data)
    assert body["items"] == [{"id": "eu@gmail.com"}, {"id": "aulas@group.calendar.google.com"}]
    assert body["timeMax"].startswith("2026-12-29")


def test_fetch_busy_fails_when_no_calendar_can_be_read():
    def opener(request, timeout):
        if "calendarList" in request.full_url:
            return FakeResponse(b'{"items": []}')
        return FakeResponse(json.dumps({"calendars": {"primary": {"errors": [{"reason": "notFound"}]}}}).encode())

    with pytest.raises(google_calendar.CalendarError, match="Não foi possível ler"):
        google_calendar.fetch_busy("tok", opener=opener)


@pytest.mark.parametrize("error, message", [
    (urllib.error.HTTPError("u", 401, "x", {}, None), "expirou"),
    (urllib.error.HTTPError("u", 500, "x", {}, None), "erro 500"),
    (urllib.error.URLError("sem rede"), "indisponível"),
])
def test_fetch_busy_explains_failures(error, message):
    def opener(request, timeout):
        raise error

    with pytest.raises(google_calendar.CalendarError, match=message):
        google_calendar.fetch_busy("tok", opener=opener)


def test_sync_keeps_manual_entries_and_replaces_previous_import(api, catalog, monkeypatch):
    tid = catalog["teacher"]["teacherId"]
    api("PUT", f"/teachers/{tid}/availability", {"availability": [
        {"day": "FRI", "start": "08:00", "end": "12:00"},
        {"day": "TUE", "start": "07:00", "end": "08:00", "origin": "GOOGLE"},
    ]}, email=TEACHER)
    monkeypatch.setattr(google_calendar, "fetch_busy", lambda token: busy(
        ("2026-12-07T19:00:00-03:00", "2026-12-07T21:00:00-03:00"),
        ("2026-12-14T19:00:00-03:00", "2026-12-14T21:00:00-03:00"),
    ))
    status, result = api("POST", f"/teachers/{tid}/availability/google", {"accessToken": "tok"}, email=TEACHER)
    assert status == 200 and result["imported"] == 1
    assert result["summary"] == {"found": 2, "recurring": 1, "single": 0, "allDay": 0}
    assert result["message"].startswith("Encontramos 2 compromisso(s)")
    entries = {(e["day"], e["start"], e["origin"]) for e in api("GET", f"/teachers/{tid}/availability")[1]}
    assert entries == {("FRI", "08:00", "MANUAL"), ("MON", "19:00", "GOOGLE")}


def test_sync_errors_and_permissions(api, catalog, monkeypatch):
    tid = catalog["teacher"]["teacherId"]
    assert api("POST", f"/teachers/{tid}/availability/google", {}, email=TEACHER)[0] == 400

    def expired(token):
        raise google_calendar.CalendarError("A autorização do Google expirou ou foi negada. Autorize novamente.")

    monkeypatch.setattr(google_calendar, "fetch_busy", expired)
    status, body = api("POST", f"/teachers/{tid}/availability/google", {"accessToken": "x"}, email=TEACHER)
    assert status == 502 and "expirou" in body["message"]
    assert api("POST", f"/teachers/{tid}/availability/google", {"accessToken": "x"}, email="intruso@classly.test")[0] == 403
    assert app.TABLES["availability"]


def test_coordination_cannot_import_another_teachers_calendar(api, catalog, monkeypatch):
    monkeypatch.setattr(google_calendar, "fetch_busy", lambda token: [])
    tid = catalog["teacher"]["teacherId"]
    status, body = api("POST", f"/teachers/{tid}/availability/google", {"accessToken": "tok"})
    assert status == 403 and "própria agenda" in body["message"]
