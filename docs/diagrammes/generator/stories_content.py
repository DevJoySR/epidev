"""Diagrammes des fonctionnalités de contenu sans User Story identifiée : modifier et dupliquer un cours ou une leçon."""

from __future__ import annotations

from story import Story, functional_lanes


def edit_content() -> Story:
    """Modifier un cours (titre, catégorie, description) et le contenu d'une leçon.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-20",
        story_id="US05",
        slug="modifier-lecon",
        title="Modifier une leçon (titre, contenu, médias)",
        roles="Administrateur",
        status="Implémentée",
        status_detail=(
            "Implémentée (commit d6fa91f) : titre, HTML assaini et nouveaux médias, administrateur seulement. "
            "Le formulaire de cours (titre, catégorie, description) est un complément hors US05. "
            "Audit DevSecOps du 15/12 (hors Jira) : la limite de taille est posée avant la lecture du formulaire et le texte de la leçon peut atteindre 1 Mo"
        ),
        routes="/admin/cours/<id>/modifier (POST), /admin/lecons/<id>/modifier (GET, POST), /admin/lecons/<id>/apercu (GET)",
        identification="SCRUM-20 ↔ US05 (Jira, 29/11)",
        sources="doc technique §6.4 ; services/lesson_edit.py ; services/administration.py (update_course_details) ; routes/admin.py",
    )

    page = story.page(
        "Modifier une leçon",
        "Routes : GET et POST /admin/lecons/<id>/modifier · Code : services/lesson_edit.py · Doc technique §6.4",
    )
    functional_lanes(page, "Administrateur", "Données (SQLite et disque)")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Dans l'aperçu d'un cours, clique « Modifier » sur une leçon", 1, 0)
    page.add("allowed", "decision", "Administrateur ?", 2, 1)
    page.add("denied", "fail", "Refus : connexion ou 403", 2, 2)
    page.add("form", "ui", "Formulaire : titre, HTML de la leçon, médias déjà associés au cours", 3, 1)
    page.add("submit", "user", "Modifie le titre ou le HTML, ajoute des médias PNG ou MP4, enregistre", 4, 0)
    page.add("checks", "decision", "Envoi de 200 Mo au plus (texte de la leçon : 1 Mo) et jeton CSRF valide ?", 5, 1)
    page.add("rejected", "fail", "413 (taille) ou 400 (jeton) : rien n'est lu ni écrit", 5, 2)
    page.add("validate", "decision", "Titre et HTML valides, médias réels au nom nouveau, chaque média cité existe ?", 6, 1)
    page.add("invalid", "error", "Message d'erreur, formulaire réaffiché : rien n'est écrit", 6, 2)
    page.add("store", "server", "Assainit le HTML puis enregistre la leçon et les nouveaux médias, tout ou rien", 7, 1)
    page.add("lesson_db", "db", "lessons (titre, html_content), course_assets, fichiers des médias", 7, 3)
    page.add("done", "success", "Message « La leçon a été modifiée » et retour à l'aperçu du cours", 8, 1)
    page.add("end", "end", "Fin : les élèves voient la nouvelle version à leur prochain affichage", 9, 0)
    page.link("start", "open")
    page.link("open", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "form", "Oui")
    page.link("form", "submit")
    page.link("submit", "checks")
    page.link("checks", "rejected", "Non")
    page.link("checks", "validate", "Oui")
    page.link("validate", "invalid", "Non")
    page.link("validate", "store", "Oui")
    page.link("store", "lesson_db", "écrit", style="data")
    page.link("store", "done")
    page.link("done", "end")
    page.notes = [
        "Un média existant n'est jamais remplacé : un nouveau fichier doit porter un nom inédit dans le cours.",
        "Aucune restriction de publication : modifier une leçon d'un cours publié change ce que voient les élèves, sans notification.",
        "Les validations, tentatives et notes des élèves ne changent pas.",
        "La limite de l'envoi (max_request_bytes) est posée avant que le jeton CSRF ne lise le formulaire ; le champ de texte de la leçon est limité à 1 Mo + 64 Kio (Werkzeug le limite à 500 Ko par défaut).",
        "Le titre, la catégorie et la description d'un cours se modifient aussi (POST /admin/cours/<id>/modifier, titre obligatoire).",
        "Professeur : aucun droit de modification (ROLE-02).",
    ]
    return story


def duplicate_content() -> Story:
    """Dupliquer un cours entier, ou une leçon dans un brouillon jamais commencé.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="HORS-JIRA",
        story_id="SANS-US",
        slug="duplication-cours-lecons",
        title="Dupliquer un cours ou une leçon",
        roles="Administrateur",
        status="Implémentée",
        status_detail=(
            "Implémentée (commit 5252b8e, copie de leçon sécurisée par l'audit du 29/11, A01) ; "
            "aucune User Story Jira ne la décrit"
        ),
        routes="/admin/cours/<id>/dupliquer (POST), /admin/lecons/<id>/dupliquer (POST)",
        identification="Hors Jira : fonctionnalité réelle sans ticket (aucun identifiant inventé)",
        sources="doc technique §2.2 (A01), §6.4 ; services/course_duplication.py ; routes/admin.py",
    )

    page = story.page(
        "Dupliquer un cours",
        "Route : POST /admin/cours/<id>/dupliquer · Code : services/course_duplication.py (duplicate_course)",
    )
    functional_lanes(page, "Administrateur", "Données (SQLite et disque)")
    page.add("start", "start", "Début", 0, 0)
    page.add("click", "user", "Dans « Cours & groupes », clique « Dupliquer » sur un cours", 1, 0)
    page.add("allowed", "decision", "Administrateur et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est copié", 2, 2)
    page.add("exists", "decision", "Cours existant ?", 3, 1)
    page.add("missing", "fail", "404", 3, 2)
    page.add("copy", "server", "Copie dans une transaction : cours, leçons, parcours, QCM, questions, réponses", 4, 1)
    page.add("copy_db", "db", "courses (brouillon), lessons, course_steps, quizzes, questions, options", 4, 3)
    page.add("media", "server", "Copie chaque média sous un nouveau nom opaque", 5, 1)
    page.add("media_db", "db", "course_assets, fichiers des médias", 5, 3)
    page.add("written", "decision", "Copie enregistrée ?", 6, 1)
    page.add("storage", "error", "Message « enregistrement impossible » : copie annulée, médias copiés effacés", 6, 2)
    page.add("done", "success", "Message « Le cours a été copié en brouillon », aperçu de la copie", 7, 1)
    page.add("end", "end", "Fin : nouveau brouillon, attribué à aucun groupe, invisible des élèves", 8, 0)
    page.link("start", "click")
    page.link("click", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "exists", "Oui")
    page.link("exists", "missing", "Non")
    page.link("exists", "copy", "Oui")
    page.link("copy", "copy_db", "écrit", style="data")
    page.link("copy", "media")
    page.link("media", "media_db", "écrit", style="data")
    page.link("media", "written")
    page.link("written", "storage", "Non")
    page.link("written", "done", "Oui")
    page.link("done", "end")
    page.notes = [
        "Ne sont jamais copiés : groupes, tentatives, validations, notes, certificats.",
        "La copie est la façon prévue d'enrichir un cours déjà suivi : on modifie le brouillon puis on le publie.",
    ]

    page = story.page(
        "Dupliquer une leçon",
        "Route : POST /admin/lecons/<id>/dupliquer · Code : services/course_duplication.py (duplicate_lesson)",
    )
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("click", "user", "Dans l'aperçu d'un cours, clique « Dupliquer » sur une leçon", 1, 0)
    page.add("allowed", "decision", "Administrateur et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est copié", 2, 2)
    page.add("normal", "decision", "Leçon existante et du parcours (ni rattrapage ni bonus) ?", 3, 1)
    page.add("special", "error", "404 si inconnue ; message « seules les leçons du parcours peuvent être copiées »", 3, 2)
    page.add("draft", "decision", "Cours en brouillon et jamais commencé par un élève ? (relu sous le verrou d'écriture)", 4, 1)
    page.add("refused", "error", "Refus : cours publié, ou déjà commencé ; conseil : dupliquer le cours entier", 4, 2)
    page.add("insert", "server", "Insère la copie, avec un titre distinct, juste après la leçon source", 5, 1)
    page.add("lesson_db", "db", "lessons, course_steps (positions suivantes décalées)", 5, 3)
    page.add("done", "success", "Message « La leçon a été copiée dans son cours », retour à l'aperçu", 6, 1)
    page.add("end", "end", "Fin : le QCM final reste le dernier bloc", 7, 0)
    page.link("start", "click")
    page.link("click", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "normal", "Oui")
    page.link("normal", "special", "Non")
    page.link("normal", "draft", "Oui")
    page.link("draft", "refused", "Non")
    page.link("draft", "insert", "Oui")
    page.link("insert", "lesson_db", "écrit", style="data")
    page.link("insert", "done")
    page.link("done", "end")
    page.notes = [
        "Un cours est « commencé » dès qu'un élève a terminé une leçon ou tenté un QCM, même s'il est repassé en brouillon.",
        "Insérer un bloc dans un parcours suivi ferait baisser la progression et reverrouillerait des étapes déjà faites : d'où le refus.",
        "Masquer le bouton ne suffit pas : le POST est contrôlé côté serveur.",
    ]
    return story


STORIES = [edit_content, duplicate_content]
