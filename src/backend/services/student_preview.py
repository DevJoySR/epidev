"""Données fictives de l'aperçu étudiant de l'administrateur (lecture seule).

Aucune donnée réelle n'est lue : ni base, ni session. Les cartes ont la forme
de celles des pages « Tableau de bord » et « Mes cours » de l'élève, avec un
cours non commencé, un en cours et un terminé. Aucune adresse n'est fournie
(`url` et `url_reprise` à None) : le gabarit remplace chaque action par un
bouton inactif.
"""

import logging

logger = logging.getLogger(__name__)

PREVIEW_STUDENT_FIRST_NAME = "Camille"
LESSON_KIND_NORMAL = "normal"


def _lesson_step(position: int, title: str, state: str) -> dict:
    """Construit une étape de leçon du parcours d'un cours fictif.

    Args:
        position: Rang de l'étape dans le parcours.
        title: Titre fictif de la leçon.
        state: « done », « open » ou « locked ».

    Returns:
        L'étape, au format lu par le gabarit « Mes cours ».
    """
    logger.debug("Preview lesson step %d built", position)
    return {
        "type": "lesson",
        "position": position,
        "title": title,
        "url": None,
        "is_open": state != "locked",
        "is_completed": state == "done",
        "kind": LESSON_KIND_NORMAL,
        "status": None,
        "quiz_id": None,
        "is_final": False,
    }


def _quiz_step(position: int, title: str, state: str, is_final: bool) -> dict:
    """Construit une étape de QCM du parcours d'un cours fictif.

    Args:
        position: Rang de l'étape dans le parcours.
        title: Titre fictif du QCM.
        state: « done », « open » ou « locked ».
        is_final: Vrai pour le QCM final du cours.

    Returns:
        L'étape, au format lu par le gabarit « Mes cours ».
    """
    status_by_state = {"done": "passed", "open": "not_started", "locked": None}
    logger.debug("Preview quiz step %d built", position)
    return {
        "type": "quiz",
        "position": position,
        "title": title,
        "url": None,
        "is_open": state != "locked",
        "is_completed": state == "done",
        "kind": LESSON_KIND_NORMAL,
        "status": status_by_state[state],
        "quiz_id": position,
        "is_final": is_final,
    }


def _course_steps() -> dict[str, list[dict]]:
    """Donne le parcours des trois cours fictifs, par état du cours.

    Returns:
        Les étapes de chaque cours, rangées par état (`not_started`,
        `in_progress`, `completed`).
    """
    logger.debug("Preview course paths built")
    return {
        "not_started": [
            _lesson_step(1, "Installer l'environnement", "open"),
            _lesson_step(2, "Premier programme", "locked"),
            _quiz_step(3, "QCM final", "locked", True),
        ],
        "in_progress": [
            _lesson_step(1, "Structure d'une page", "done"),
            _lesson_step(2, "Mettre en forme avec le CSS", "open"),
            _lesson_step(3, "Mise en page responsive", "locked"),
            _quiz_step(4, "QCM final", "locked", True),
        ],
        "completed": [
            _lesson_step(1, "Créer une table", "done"),
            _lesson_step(2, "Interroger les données", "done"),
            _quiz_step(3, "QCM final", "done", True),
        ],
    }


def _course_cards() -> list[dict]:
    """Prépare les trois cours fictifs avec leur avancement.

    Returns:
        Les cours, un par état, avec le même vocabulaire que « Mes cours ».
    """
    steps = _course_steps()
    definitions = (
        (1, "not_started", "Exemple — Python pour débutants", "PROGRAMMATION",
         "Variables, conditions et boucles.", "blue", "terminal"),
        (2, "in_progress", "Exemple — Développement web", "DÉVELOPPEMENT",
         "HTML, CSS et mise en page.", "green", "code"),
        (3, "completed", "Exemple — Bases de données", "BASES DE DONNÉES",
         "Tables, requêtes et jointures.", "orange", "database"),
    )
    cards = []
    for (
        course_id, state, title, category, description, color, icon
    ) in definitions:
        path = steps[state]
        total = len(path)
        done = sum(1 for step in path if step["is_completed"])
        lessons = [step for step in path if step["type"] == "lesson"]
        cards.append({
            "id": course_id,
            "etat": state,
            "titre": title,
            "categorie": category,
            "description": description,
            "couleur": color,
            "icone": icon,
            "total_lecons": len(lessons),
            "lecons_terminees": sum(
                1 for step in lessons if step["is_completed"]
            ),
            "total_etapes": total,
            "etapes_terminees": done,
            "progression": round(done / total * 100),
            "parcours": path,
        })
    logger.debug("%d preview course(s) built", len(cards))
    return cards


def _next_step_of(course: dict) -> dict | None:
    """Donne la prochaine étape d'un cours fictif, sans adresse.

    Args:
        course: Carte d'un cours fictif.

    Returns:
        Sa première étape ouverte et non terminée, ou None si tout est fait.
    """
    next_step = None
    for step in course["parcours"]:
        if step["is_open"] and not step["is_completed"]:
            next_step = {
                "titre": step["title"],
                "cours": course["titre"],
                "type": step["type"],
                "genre": "bloc",
                "url": None,
            }
            break
        else:
            logger.debug("Preview step %d skipped", step["position"])
    logger.debug("Preview next step of course %d computed", course["id"])
    return next_step


def build_preview_courses_page() -> dict:
    """Prépare les variables du gabarit « Mes cours » en aperçu.

    Returns:
        La liste `cours` des trois cours fictifs, avec leur parcours et leur
        bouton de reprise sans adresse (`url_reprise` à None).
    """
    courses = _course_cards()
    for course in courses:
        next_step = _next_step_of(course)
        course["url_reprise"] = None
        if next_step is None:
            course["type_reprise"] = "course"
        else:
            course["type_reprise"] = next_step["type"]
    logger.info("Student preview: courses page data built")
    return {"cours": courses}


def build_preview_dashboard_page() -> dict:
    """Prépare les variables du gabarit « Tableau de bord » en aperçu.

    La carte de reprise porte sur le cours en cours ; le cours terminé a un
    certificat fictif. Les activités récentes sont inventées.

    Returns:
        Les variables du tableau de bord de l'élève fictif.
    """
    courses = _course_cards()
    for course in courses:
        course["prochaine_etape"] = _next_step_of(course)
        course["certificat_id"] = 1 if course["etat"] == "completed" else None
        course["lecons_terminees"] = course["etapes_terminees"]
        course["total_lecons"] = course["total_etapes"]
    resumed = next(c for c in courses if c["etat"] == "in_progress")
    logger.info("Student preview: dashboard data built")
    return {
        "prenom": PREVIEW_STUDENT_FIRST_NAME,
        "dernier_cours": resumed["titre"],
        "derniere_lecon": resumed["parcours"][0]["title"],
        "lecons_terminees": resumed["etapes_terminees"],
        "total_lecons": resumed["total_etapes"],
        "prochaine_etape": resumed["prochaine_etape"],
        "cours": courses,
        "activites": [
            {
                "icone": "circle-check",
                "texte": "Leçon terminée : Structure d'une page "
                "— Exemple — Développement web",
            },
            {
                "icone": "checklist",
                "texte": "QCM terminé : QCM final — 90 % · Réussi",
            },
        ],
    }
