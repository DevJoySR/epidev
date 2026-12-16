"""Vérifie la délivrance, la liste et le PDF des certificats (`services/certificates.py`)."""

import threading

import pytest

from backend.services import certificates
from backend.services.certificates import (
    CERTIFIED_STATUS,
    COMPLETED_STATUS,
    IN_PROGRESS_STATUS,
    CertificateError,
    CertificateProblem,
    award_certificates,
    list_course_certificates,
    list_earned_certificates,
    load_certificate,
    load_student_certificate,
)

CERTIFICATE_ROWS = (
    "SELECT user_id, course_id, final_score_percent FROM certificates"
    " ORDER BY id"
)
NOTIFICATION_ROWS = (
    "SELECT user_id, type, title, message FROM notifications"
    " WHERE type = 'certificate' ORDER BY id"
)


def test_a_finished_course_gives_one_certificate_and_one_notification(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)

    with app.app_context():
        awarded = award_certificates(school.student_id)

    assert [(item.course_id, item.course_title) for item in awarded] == [
        (school.course_id, "Python")
    ]
    assert school.read(CERTIFICATE_ROWS) == [
        (school.student_id, school.course_id, 85)
    ]
    assert school.read(NOTIFICATION_ROWS) == [
        (
            school.student_id,
            "certificate",
            "Certificat obtenu : Python",
            "Votre certificat est disponible dans « Mes certificats ».",
        )
    ]


def test_awarding_again_never_creates_a_duplicate(app, certificate_school):
    school = certificate_school
    school.finish_course(school.student_id)

    with app.app_context():
        first = award_certificates(school.student_id)
        second = award_certificates(school.student_id)

    assert (len(first), second) == (1, [])
    assert len(school.read(CERTIFICATE_ROWS)) == 1
    assert len(school.read(NOTIFICATION_ROWS)) == 1


def test_nothing_is_written_when_there_is_no_certificate_to_award(
    app, certificate_school, monkeypatch
):
    # une page affichée plusieurs fois n'ouvre aucune écriture : ni cours
    # déjà certifié, ni cours terminé sans QCM final, ni cours en cours
    school = certificate_school
    school.finish_course(school.student_id)
    school.finish_lessons_only_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
    loaded = []
    original_load_query = certificates.load_query
    monkeypatch.setattr(
        certificates, "load_query",
        lambda name: loaded.append(name) or original_load_query(name),
    )

    with app.app_context():
        assert award_certificates(school.student_id) == []

    assert "certificates/insert_certificate" not in loaded
    assert "notifications/insert_notification" not in loaded


def test_simultaneous_awards_create_a_single_certificate(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    results, errors = [], []
    barrier = threading.Barrier(6)

    def award():
        with app.app_context():
            barrier.wait()
            try:
                results.append(len(award_certificates(school.student_id)))
            except CertificateError as err:
                errors.append(err)

    threads = [threading.Thread(target=award) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert sorted(results) == [0] * 5 + [1]
    assert len(school.read(CERTIFICATE_ROWS)) == 1
    assert len(school.read(NOTIFICATION_ROWS)) == 1


def test_an_unfinished_course_gives_no_certificate(app, certificate_school):
    school = certificate_school
    school.complete_lesson(school.student_id, school.lesson_id)
    school.submit_quiz(school.student_id, school.first_quiz_id, 90)

    with app.app_context():
        assert award_certificates(school.student_id) == []

    assert school.read(CERTIFICATE_ROWS) == []
    assert school.read(NOTIFICATION_ROWS) == []


def test_a_failed_final_quiz_gives_no_certificate(app, certificate_school):
    school = certificate_school
    school.finish_course(school.student_id, final_score=40)

    with app.app_context():
        assert award_certificates(school.student_id) == []

    assert school.read(CERTIFICATE_ROWS) == []


def test_a_course_without_final_quiz_gives_no_certificate_at_100_percent(
    app, certificate_school
):
    school = certificate_school
    school.finish_lessons_only_course(school.student_id)

    with app.app_context():
        assert award_certificates(school.student_id) == []
        statuses = {
            course.title: course.status
            for course in list_course_certificates(school.student_id)
        }

    assert school.read(CERTIFICATE_ROWS) == []
    assert statuses["Sans QCM"] == COMPLETED_STATUS


def test_the_progress_of_a_classmate_gives_nothing_to_the_student(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.classmate_id)

    with app.app_context():
        assert award_certificates(school.student_id) == []

    assert school.read(CERTIFICATE_ROWS) == []


def test_each_student_gets_their_own_certificate(app, certificate_school):
    school = certificate_school
    school.finish_course(school.student_id, final_score=85)
    school.finish_course(school.classmate_id, final_score=95)

    with app.app_context():
        award_certificates(school.student_id)
        award_certificates(school.classmate_id)

    assert school.read(CERTIFICATE_ROWS) == [
        (school.student_id, school.course_id, 85),
        (school.classmate_id, school.course_id, 95),
    ]


def test_a_new_attempt_does_not_change_or_remove_the_certificate(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id, final_score=85)
    with app.app_context():
        award_certificates(school.student_id)

    school.submit_quiz(school.student_id, school.final_quiz_id, 30)
    school.submit_quiz(school.student_id, school.final_quiz_id, 100)

    with app.app_context():
        assert award_certificates(school.student_id) == []
        [earned] = list_earned_certificates(school.student_id)
        download = load_student_certificate(school.student_id, earned.certificate_id)

    assert earned.final_score_percent == 85
    assert b"R\xe9sultat au QCM final : 85 %" in download.content


def test_the_pdf_of_an_older_certificate_prints_a_whole_percentage(
    app, certificate_school
):
    # certificat sans score figé : le meilleur score actuel (un réel dans la
    # base) est lu à la place et ne doit pas s'imprimer « 85.0 % »
    school = certificate_school
    school.finish_course(school.student_id, final_score=85)
    with app.app_context():
        award_certificates(school.student_id)
    school.execute("UPDATE certificates SET final_score_percent = NULL")

    with app.app_context():
        [earned] = list_earned_certificates(school.student_id)
        download = load_student_certificate(school.student_id, earned.certificate_id)

    assert b"R\xe9sultat au QCM final : 85 %" in download.content
    assert b"85.0" not in download.content


def test_the_certificate_survives_a_change_of_the_course(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)

    # un nouveau QCM devient le QCM final : le cours n'est plus terminé
    new_final_quiz_id = school.run(
        "qcm/insert_quiz",
        {"course_id": school.course_id, "title": "Nouveau QCM final",
         "pass_threshold": 70, "is_retakable": 1},
    )
    school.run(
        "steps/insert_course_step",
        {"course_id": school.course_id, "position": 4,
         "lesson_id": None, "quiz_id": new_final_quiz_id},
    )
    school.run(
        "courses/update_course_publication",
        {"id": school.course_id, "is_published": 0},
    )

    with app.app_context():
        [earned] = list_earned_certificates(school.student_id)
        download = load_student_certificate(school.student_id, earned.certificate_id)

    assert earned.course_title == "Python"
    assert earned.final_score_percent == 85
    assert download.content.startswith(b"%PDF-1.4")


def test_course_states_are_certified_completed_or_in_progress(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    school.complete_lesson(school.student_id, school.lessons_only_ids[0])

    with app.app_context():
        award_certificates(school.student_id)
        courses = {
            course.title: course
            for course in list_course_certificates(school.student_id)
        }
        assert courses["Python"].status == CERTIFIED_STATUS
        assert courses["Sans QCM"].status == IN_PROGRESS_STATUS
        assert courses["Python"].certificate_number == "CERT-001"
        assert courses["Sans QCM"].certificate_number is None
        assert courses["Python"].progress_percent == 100
        assert courses["Sans QCM"].progress_percent == 50
        assert courses["Python"].issued_on is not None
        assert courses["Sans QCM"].issued_on is None


def test_issue_date_is_shown_in_paris_time(app, certificate_school):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
    # 23 h 30 UTC : le lendemain à Paris
    school.execute("UPDATE certificates SET issued_at = '2026-11-29 23:30:00'")

    with app.app_context():
        [earned] = list_earned_certificates(school.student_id)

    assert earned.issued_on == "30/11/2026"


def test_the_student_downloads_a_readable_pdf_of_the_certificate(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
        [earned] = list_earned_certificates(school.student_id)
        download = load_student_certificate(
            school.student_id, earned.certificate_id
        )

    assert download.file_name == "certificat-CERT-001.pdf"
    assert download.content.startswith(b"%PDF-1.4")
    for expected in (b"(Emma Martin)", b"(Python)", b"(CERT-001)"):
        assert expected in download.content


def test_a_student_cannot_download_the_certificate_of_a_classmate(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.classmate_id)
    with app.app_context():
        award_certificates(school.classmate_id)
        [earned] = list_earned_certificates(school.classmate_id)
        with pytest.raises(CertificateError) as refusal:
            load_student_certificate(school.student_id, earned.certificate_id)

    assert refusal.value.problem is CertificateProblem.NOT_FOUND


def test_an_unknown_certificate_is_not_found(app, certificate_school):
    with app.app_context():
        with pytest.raises(CertificateError) as student_refusal:
            load_student_certificate(certificate_school.student_id, 999)
        with pytest.raises(CertificateError) as admin_refusal:
            load_certificate(999)

    assert student_refusal.value.problem is CertificateProblem.NOT_FOUND
    assert admin_refusal.value.problem is CertificateProblem.NOT_FOUND


def test_the_admin_reads_the_certificate_of_any_student(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.classmate_id)
    with app.app_context():
        award_certificates(school.classmate_id)
        [earned] = list_earned_certificates(school.classmate_id)
        download = load_certificate(earned.certificate_id)

    assert b"(Emma Martin)" in download.content


def test_a_database_error_is_reported_as_a_storage_problem(
    empty_app, caplog
):
    with empty_app.app_context():
        for call in (
            lambda: award_certificates(1),
            lambda: list_course_certificates(1),
            lambda: list_earned_certificates(1),
            lambda: load_student_certificate(1, 1),
            lambda: load_certificate(1),
        ):
            with pytest.raises(CertificateError) as refusal:
                call()
            assert refusal.value.problem is CertificateProblem.STORAGE


def test_a_failed_notification_cancels_the_certificate_too(
    app, certificate_school, monkeypatch
):
    school = certificate_school
    school.finish_course(school.student_id)
    original_load_query = certificates.load_query

    def broken_notification(name):
        if name == "notifications/insert_notification":
            return "INSERT INTO missing_table VALUES (1)"
        return original_load_query(name)

    monkeypatch.setattr(certificates, "load_query", broken_notification)
    with app.app_context(), pytest.raises(CertificateError) as refusal:
        award_certificates(school.student_id)
    monkeypatch.setattr(certificates, "load_query", original_load_query)

    assert refusal.value.problem is CertificateProblem.STORAGE
    assert school.read(CERTIFICATE_ROWS) == []
    # le rattrapage suivant délivre le certificat
    with app.app_context():
        assert len(award_certificates(school.student_id)) == 1


def test_a_pdf_that_cannot_be_built_is_a_rendering_problem(
    app, certificate_school, monkeypatch
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
        [earned] = list_earned_certificates(school.student_id)

        def refuse(document):
            raise ValueError("vide")

        monkeypatch.setattr(certificates, "build_certificate_pdf", refuse)
        with pytest.raises(CertificateError) as refusal:
            load_student_certificate(school.student_id, earned.certificate_id)

    assert refusal.value.problem is CertificateProblem.RENDERING


def test_a_malformed_issue_date_is_a_rendering_problem(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
    school.execute("UPDATE certificates SET issued_at = 'hier'")

    with app.app_context(), pytest.raises(CertificateError) as refusal:
        list_earned_certificates(school.student_id)

    assert refusal.value.problem is CertificateProblem.RENDERING


def certificate_snapshot(school):
    return school.read(
        "SELECT id, user_id, course_id, issued_at, final_score_percent"
        " FROM certificates ORDER BY id"
    )


def test_editing_a_lesson_after_the_certificate_changes_nothing(
    app, certificate_school
):
    # A07 : la modification du contenu d'une leçon terminée reste possible ;
    # elle ne touche ni au certificat ni au PDF
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
    before = certificate_snapshot(school)
    school.run(
        "lessons/update_lesson",
        {"id": school.lesson_id, "title": "Leçon réécrite",
         "html_content": "<p>Nouveau contenu</p>"},
    )
    school.run(
        "courses/update_course",
        {"id": school.course_id, "title": "Python (édition 2)",
         "description": None, "category": "WEB"},
    )

    with app.app_context():
        assert award_certificates(school.student_id) == []
        [earned] = list_earned_certificates(school.student_id)
        download = load_student_certificate(school.student_id, earned.certificate_id)

    assert certificate_snapshot(school) == before
    # le titre imprimé est le titre actuel du cours (non figé)
    assert b"(Python \\(\xe9dition 2\\))" in download.content


def test_a_certificate_stays_through_unpublishing_and_republishing(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
    before = certificate_snapshot(school)

    for is_published in (0, 1, 0, 1):
        school.run(
            "courses/update_course_publication",
            {"id": school.course_id, "is_published": is_published},
        )
        with app.app_context():
            assert award_certificates(school.student_id) == []
            assert len(list_earned_certificates(school.student_id)) == 1

    assert certificate_snapshot(school) == before
    assert len(school.read(NOTIFICATION_ROWS)) == 1


def test_a_course_finished_while_unpublished_gives_its_certificate_once_republished(
    app, certificate_school
):
    # cours dépublié : il n'est plus accessible, rien n'est délivré ; publié
    # de nouveau, le cours terminé reçoit son certificat (rattrapage)
    school = certificate_school
    school.finish_course(school.student_id)
    school.run(
        "courses/update_course_publication",
        {"id": school.course_id, "is_published": 0},
    )
    with app.app_context():
        assert award_certificates(school.student_id) == []
    school.run(
        "courses/update_course_publication",
        {"id": school.course_id, "is_published": 1},
    )
    with app.app_context():
        assert len(award_certificates(school.student_id)) == 1


def test_a_course_removed_from_the_group_keeps_its_certificate(
    app, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        award_certificates(school.student_id)
    school.run(
        "courses/delete_group_course",
        {"group_id": school.group_id, "course_id": school.course_id},
    )

    with app.app_context():
        earned = list_earned_certificates(school.student_id)
        courses = list_course_certificates(school.student_id)
        download = load_student_certificate(
            school.student_id, earned[0].certificate_id
        )

    assert [item.course_title for item in earned] == ["Python"]
    assert "Python" not in [course.title for course in courses]
    assert download.content.startswith(b"%PDF-1.4")
