"""Importação de planilha: prévia, gravação tudo-ou-nada e atualização."""

from support import TEACHER

SHEET = {
    "teachers": [
        {"row": 2, "name": "Ana Souza", "email": "ANA@classly.test"},
        {"row": 3, "name": "Bruno Lima", "email": "bruno@classly.test"},
    ],
    "subjects": [
        {"row": 2, "code": "ISN", "name": "Infraestrutura", "weeklyHours": 4},
        {"row": 3, "code": "PRG", "name": "Programação", "weeklyHours": "2"},
    ],
    "classes": [
        {"row": 2, "code": "T1", "term": 2026.2, "subjectCode": "isn"},
        {"row": 3, "code": "T1", "term": "2026.2", "subjectCode": "PRG"},
    ],
    "qualifications": [
        {"row": 2, "teacherEmail": "ana@classly.test", "subjectCode": "ISN", "enabled": "sim"},
        {"row": 3, "teacherEmail": "bruno@classly.test", "subjectCode": "PRG", "enabled": ""},
    ],
}


def counts(api):
    return {path: len(api("GET", f"/{path}")[1]) for path in ("teachers", "subjects", "classes", "qualifications")}


def test_preview_does_not_write(api):
    status, body = api("POST", "/import", {**SHEET, "dryRun": True})
    assert status == 200 and body["dryRun"] and body["errors"] == []
    assert body["report"]["teachers"] == {"created": 2, "updated": 0, "unchanged": 0}
    assert counts(api) == {"teachers": 0, "subjects": 0, "classes": 0, "qualifications": 0}


def test_import_creates_everything_and_is_idempotent(api):
    status, body = api("POST", "/import", SHEET)
    assert status == 200 and body["message"] == "Importação concluída."
    assert counts(api) == {"teachers": 2, "subjects": 2, "classes": 2, "qualifications": 2}
    assert {c["term"] for c in api("GET", "/classes")[1]} == {"2026.2"}
    assert "ana@classly.test" in {t["email"] for t in api("GET", "/teachers")[1]}

    status, body = api("POST", "/import", SHEET)
    assert body["report"]["classes"] == {"created": 0, "updated": 0, "unchanged": 2}
    assert body["report"]["teachers"]["unchanged"] == 2
    assert counts(api)["classes"] == 2
    assert any(entry["action"] == "IMPORT" for entry in api("GET", "/audit")[1])


def test_existing_records_are_updated(api, catalog):
    sheet = {
        "teachers": [{"row": 2, "name": "Ana S. Souza", "email": TEACHER}],
        "subjects": [{"row": 2, "code": "isn", "name": "Infraestrutura", "weeklyHours": 6}],
        "qualifications": [{"row": 2, "teacherEmail": TEACHER, "subjectCode": "ISN", "enabled": "não"}],
    }
    status, body = api("POST", "/import", sheet)
    assert status == 200
    assert body["report"]["teachers"]["updated"] == 1 and body["report"]["subjects"]["updated"] == 1
    assert api("GET", f"/teachers/{catalog['teacher']['teacherId']}")[1]["name"] == "Ana S. Souza"
    assert api("GET", "/qualifications")[1][0]["enabled"] is False
    assert counts(api)["teachers"] == 1


def test_any_error_aborts_whole_import(api):
    sheet = {
        "teachers": [{"row": 2, "name": "Ana", "email": "ana@classly.test"}, {"row": 3, "name": "Sem email", "email": "x"}],
        "classes": [{"row": 2, "code": "T9", "term": "2026.2", "subjectCode": "NAO"}],
        "qualifications": [{"row": 4, "teacherEmail": "ana@classly.test", "subjectCode": "NAO", "enabled": "talvez"}],
    }
    status, body = api("POST", "/import", sheet)
    assert status == 422 and "nada foi importado" in body["message"]
    assert [(e["sheet"], e["row"]) for e in body["errors"]] == [("Professores", 3), ("Turmas", 2), ("Habilitações", 4)]
    assert counts(api)["teachers"] == 0


def test_only_coordinator_imports(api, catalog):
    assert api("POST", "/import", SHEET, email=TEACHER)[0] == 403
    assert api("POST", "/import", {})[0] == 400
