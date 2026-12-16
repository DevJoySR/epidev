"""Vérifie les données de démonstration de `backend/demo_data.py`."""
from backend.demo_data import DEMO_DASHBOARD

DASHBOARD_KEYS = {
    "prenom",
    "dernier_cours",
    "derniere_lecon",
    "derniere_progression",
    "cours",
    "activites",
}
COURSE_KEYS = {
    "titre",
    "categorie",
    "description",
    "icone",
    "couleur",
    "progression",
}


def test_demo_dashboard_has_the_variables_read_by_the_template():
    assert set(DEMO_DASHBOARD) == DASHBOARD_KEYS


def test_each_demo_course_is_complete():
    assert DEMO_DASHBOARD["cours"]
    for course in DEMO_DASHBOARD["cours"]:
        assert set(course) == COURSE_KEYS


def test_demo_progressions_are_percentages():
    progressions = [DEMO_DASHBOARD["derniere_progression"]]
    for course in DEMO_DASHBOARD["cours"]:
        progressions.append(course["progression"])
    assert all(0 <= progression <= 100 for progression in progressions)
