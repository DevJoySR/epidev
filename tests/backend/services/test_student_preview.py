"""Vérifie les données fictives de l'aperçu étudiant (`services/student_preview.py`)."""
from backend.services.student_preview import (
    build_preview_courses_page,
    build_preview_dashboard_page,
)


def test_courses_cover_the_three_states_without_any_address():
    courses = build_preview_courses_page()["cours"]

    assert [c["etat"] for c in courses] == [
        "not_started", "in_progress", "completed"
    ]
    assert [c["progression"] for c in courses] == [0, 25, 100]
    assert all(c["url_reprise"] is None for c in courses)
    assert all(step["url"] is None for c in courses for step in c["parcours"])


def test_dashboard_resumes_the_course_in_progress_and_certifies_the_finished_one():
    dashboard = build_preview_dashboard_page()
    by_state = {c["etat"]: c for c in dashboard["cours"]}

    assert dashboard["dernier_cours"] == by_state["in_progress"]["titre"]
    assert dashboard["prochaine_etape"]["url"] is None
    assert by_state["completed"]["certificat_id"] is not None
    assert by_state["completed"]["prochaine_etape"] is None
    assert by_state["not_started"]["certificat_id"] is None
