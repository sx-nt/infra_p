"""Cadastros de professores, disciplinas, turmas e habilitações."""


def test_crud_teacher(api):
    status, teacher = api("POST", "/teachers", {"name": "Ana", "email": "ANA@classly.test"})
    assert status == 201 and teacher["email"] == "ana@classly.test"
    path = f"/teachers/{teacher['teacherId']}"
    assert api("GET", path)[1]["name"] == "Ana"
    assert api("PUT", path, {"name": "Ana Souza", "email": "ana@classly.test"})[1]["name"] == "Ana Souza"
    assert api("DELETE", path)[0] == 204
    assert api("GET", path)[0] == 404


def test_duplicate_id_returns_409(api):
    body = {"teacherId": "t1", "name": "Ana", "email": "ana@classly.test"}
    assert api("POST", "/teachers", body)[0] == 201
    assert api("POST", "/teachers", body)[0] == 409


def test_missing_fields_return_400(api):
    status, body = api("POST", "/subjects", {"name": "Sem código"})
    assert status == 400
    assert "code" in body["message"]


def test_class_requires_existing_subject(api):
    assert api("POST", "/classes", {"code": "T1", "term": "2026.2", "subjectId": "nao-existe"})[0] == 400


def test_subject_with_class_cannot_be_deleted(api, catalog):
    status, _ = api("DELETE", f"/subjects/{catalog['subject']['subjectId']}")
    assert status == 409


def test_qualifications_are_listed_and_removed(api, catalog):
    _, items = api("GET", "/qualifications")
    assert len(items) == 1 and items[0]["enabled"] is True
    path = f"/teachers/{catalog['teacher']['teacherId']}/subjects/{catalog['subject']['subjectId']}"
    assert api("PUT", path, {"enabled": "sim"})[0] == 400
    assert api("DELETE", path)[0] == 204
    assert api("GET", "/qualifications")[1] == []


def test_options_and_unknown_routes(api):
    assert api("OPTIONS", "/teachers", email=None)[0] == 204
    assert api("GET", "/nada")[0] == 404
    assert api("POST", "/teachers", "{quebrado")[0] == 400


def test_teacher_email_must_be_unique(api):
    assert api("POST", "/teachers", {"teacherId": "a", "name": "Ana", "email": "ana@classly.test"})[0] == 201
    status, body = api("POST", "/teachers", {"teacherId": "b", "name": "Outra", "email": "ANA@classly.test"})
    assert status == 409 and "Ana" in body["message"]
    assert api("POST", "/teachers", {"teacherId": "b", "name": "Bia", "email": "bia@classly.test"})[0] == 201
    assert api("PUT", "/teachers/b", {"name": "Bia", "email": "ana@classly.test"})[0] == 409
    # Editar o próprio cadastro mantendo o e-mail continua permitido.
    assert api("PUT", "/teachers/a", {"name": "Ana Souza", "email": "ana@classly.test"})[0] == 200


def test_deleting_teacher_or_subject_removes_their_qualifications(api, catalog):
    tid, sid = catalog["teacher"]["teacherId"], catalog["subject"]["subjectId"]
    api("PUT", f"/teachers/{tid}/availability", {"availability": [{"day": "MON", "start": "08:00", "end": "10:00"}]})
    assert api("DELETE", f"/teachers/{tid}")[0] == 204
    assert api("GET", "/qualifications")[1] == []
    assert app_items("AvailabilityTable") == []
    # Disciplina: a turma precisa sair antes; depois, as habilitações vão junto.
    api("POST", "/teachers", {"teacherId": "t2", "name": "Bia", "email": "bia@classly.test"})
    api("PUT", f"/teachers/t2/subjects/{sid}", {"enabled": True})
    api("DELETE", f"/classes/{catalog['class']['classId']}")
    assert api("DELETE", f"/subjects/{sid}")[0] == 204
    assert api("GET", "/qualifications")[1] == []


def test_orphan_qualification_can_be_removed(api, catalog):
    tid, sid = catalog["teacher"]["teacherId"], catalog["subject"]["subjectId"]
    # Simula um dado antigo: habilitação de professor que já não existe.
    import boto3
    boto3.resource("dynamodb", region_name="us-east-1").Table("TeachersTable").delete_item(Key={"teacherId": tid})
    assert api("DELETE", f"/teachers/{tid}/subjects/{sid}")[0] == 204
    assert api("DELETE", f"/teachers/{tid}/subjects/{sid}")[0] == 404


def test_teacher_or_class_in_use_cannot_be_deleted(api, catalog):
    alloc = lambda day: {"classId": catalog["class"]["classId"], "teacherId": catalog["teacher"]["teacherId"],
                         "subjectId": catalog["subject"]["subjectId"], "day": day, "start": "08:00", "end": "10:00"}
    status, schedule = api("POST", "/schedules", {"term": "2026.2", "allocations": [alloc("MON"), alloc("WED")]})
    assert status == 201
    status, body = api("DELETE", f"/teachers/{catalog['teacher']['teacherId']}")
    assert status == 409 and "2026.2 (versão 1)" in body["message"]
    assert api("DELETE", f"/classes/{catalog['class']['classId']}")[0] == 409
    # Depois de excluir a grade, o professor pode ser removido.
    api("DELETE", f"/schedules/{schedule['scheduleId']}")
    assert api("DELETE", f"/teachers/{catalog['teacher']['teacherId']}")[0] == 204


def app_items(table):
    import boto3
    return boto3.resource("dynamodb", region_name="us-east-1").Table(table).scan()["Items"]
