"""Diagrammes des User Stories Jira qui n'avaient pas de fichier : seuil, progression, tableaux de bord, reprise, activation, retour valorisant, mode sombre."""

from __future__ import annotations

from story import Story, functional_lanes


def pass_threshold() -> Story:
    """SCRUM-21 · US08 : seuil de réussite d'un QCM.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-21",
        story_id="US08",
        slug="seuil-reussite",
        title="Définir le seuil de réussite",
        roles="Administrateur (import) ; étudiant (affichage)",
        status="Partielle",
        status_detail=(
            "Seuil validé (0 à 100, 70 par défaut), enregistré, comparé au score en SQL, figé à la soumission et affiché "
            "à l'élève avant le QCM. Écart Jira : seuil réglable seulement dans le JSON d'import, aucun écran pour le modifier "
            "(requête qcm/update_quiz_pass_threshold jamais appelée)"
        ),
        routes="/admin/qcm/import (POST) ; /qcm/<id>, /qcm/tentatives/<id>",
        identification="SCRUM-21 ↔ US08 (Jira, 29/11)",
        sources="services/quiz_import.py (_pass_threshold) ; qcm/update_attempt_submission ; templates qcm.html, qcm_resultat.html",
    )
    page = story.page("Vue fonctionnelle", "Champ pass_threshold du JSON (doc technique §6.6) · seuil figé dans attempts.pass_threshold_at_submission")
    functional_lanes(page, "Administrateur, puis étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("json", "user", "L'admin écrit pass_threshold dans le JSON du QCM (absent = 70)", 1, 0)
    page.add("valid", "decision", "Entier JSON de 0 à 100 ?", 2, 1)
    page.add("invalid", "fail", "Import refusé avec l'emplacement de l'erreur", 2, 2)
    page.add("store", "server", "Enregistre le seuil avec le QCM", 3, 1)
    page.add("quiz_db", "db", "quizzes.pass_threshold", 3, 3)
    page.add("show", "ui", "Avant de commencer : « Seuil de réussite : 70 % · sans limite de temps »", 4, 1)
    page.add("submit", "user", "L'élève répond puis soumet", 5, 0)
    page.add("compare", "server", "Score calculé en SQL et comparé au seuil ; seuil figé avec la tentative", 6, 1)
    page.add("attempt_db", "db", "attempts.passed, pass_threshold_at_submission", 6, 3)
    page.add("result", "success", "Résultat « Réussi » ou « Échoué », avec le seuil appliqué", 7, 1)
    page.add("end", "end", "Fin", 8, 0)
    page.link("start", "json")
    page.link("json", "valid")
    page.link("valid", "invalid", "Non")
    page.link("valid", "store", "Oui")
    page.link("store", "quiz_db", "écrit", style="data")
    page.link("store", "show")
    page.link("show", "submit")
    page.link("submit", "compare")
    page.link("compare", "attempt_db", "écrit", style="data")
    page.link("compare", "result")
    page.link("result", "end")
    page.notes = [
        "Écart Jira : aucun écran ne modifie le seuil après l'import ; il faut réimporter le QCM (impossible si le cours est commencé).",
        "Changer le seuil ne modifie pas les tentatives déjà soumises : la réussite et le seuil y sont figés.",
        "Le seuil est visible avant le QCM, sur chaque question et sur le résultat (demande de la soutenance intermédiaire).",
    ]
    return story


def progress() -> Story:
    """SCRUM-22 · US09 : consulter sa progression.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-22",
        story_id="US09",
        slug="consulter-progression",
        title="Consulter sa progression",
        roles="Étudiant",
        status="Implémentée",
        status_detail="Avancement enregistré (leçons terminées, tentatives) et recalculé par la vue student_course_progress ; affiché par cours, étapes faites et restantes",
        routes="/progression, /mes-cours, /cours/<id>, /tableau-de-bord",
        identification="SCRUM-22 ↔ US09 (Jira, 29/11)",
        sources="vues student_course_steps, student_course_progress ; routes/student.py ; services/lesson_reading.py",
    )
    page = story.page("Vue fonctionnelle", "Pages : Ma progression, Mes cours, page d'un cours · vue SQL student_course_progress (doc technique §6.3)")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("act", "user", "Termine une leçon ou réussit un QCM", 1, 0)
    page.add("save", "server", "Enregistre la leçon terminée ou la tentative", 2, 1)
    page.add("save_db", "db", "lesson_completions, attempts", 2, 3)
    page.add("open", "user", "Ouvre « Ma progression », « Mes cours » ou la page du cours", 3, 0)
    page.add("student", "decision", "Étudiant connecté ?", 4, 1)
    page.add("denied", "fail", "403 ou /login", 4, 2)
    page.add("compute", "server", "Recalcule pour ses seuls cours accessibles : blocs faits ÷ blocs du cours", 5, 1)
    page.add("view_db", "db", "vues student_course_steps, student_course_progress", 5, 3)
    page.add("show", "success", "Par cours : pourcentage, étapes Validée / En cours / Verrouillée, certificat", 6, 1)
    page.add("end", "end", "Fin", 7, 0)
    page.link("start", "act")
    page.link("act", "save")
    page.link("save", "save_db", "écrit", style="data")
    page.link("save", "open")
    page.link("open", "student")
    page.link("student", "denied", "Non")
    page.link("student", "compute", "Oui")
    page.link("view_db", "compute", "lit", style="data")
    page.link("compute", "show")
    page.link("show", "end")
    page.notes = [
        "Rien n'est stocké en plus : la progression est recalculée à chaque affichage, donc toujours cohérente.",
        "Même pourcentage sur toutes les pages de l'élève ; les leçons de rattrapage et bonus ne comptent pas.",
        "Un élève ne voit que sa progression ; le professeur voit celle de ses groupes (ROLE-02).",
    ]
    return story


def admin_dashboard() -> Story:
    """SCRUM-24 · US16 : tableau de bord administrateur (SCRUM-64 à 67 pour les graphiques et statistiques).

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-24",
        story_id="US16",
        slug="tableau-de-bord-administrateur",
        title="Tableau de bord administrateur",
        roles="Administrateur",
        status="Implémentée",
        status_detail="Statistiques utilisateurs, groupes, cours, QCM et tickets, graphiques et listes récentes, toutes lues en base (8 requêtes) ; réservé à l'administrateur",
        routes="/admin/tableau-de-bord",
        identification="SCRUM-24 ↔ US16 (Jira, 29/11) ; graphiques et statistiques : SCRUM-64, 65, 66, 67",
        sources="routes/admin.py (admin_dashboard) ; queries/dashboard/*.sql ; templates/admin/dashboard.html",
    )
    page = story.page("Vue fonctionnelle", "Route : GET /admin/tableau-de-bord · requêtes dashboard/get_dashboard_summary, get_admin_dashboard_statistics, get_admin_quiz_outcomes, list_admin_quiz_score_bands…")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Se connecte ou ouvre « Vue d'ensemble »", 1, 0)
    page.add("admin", "decision", "Administrateur ?", 2, 1)
    page.add("denied", "fail", "403 ou /login", 2, 2)
    page.add("stats", "server", "Compte apprenants, professeurs, cours publiés et brouillons, groupes, QCM soumis, tickets actifs", 3, 1)
    page.add("charts", "server", "Prépare les graphiques : réussis / échoués, répartition des notes par tranche", 4, 1)
    page.add("lists", "server", "Prépare la progression des leçons par groupe, les derniers inscrits, résultats et tickets", 5, 1)
    page.add("read_db", "db", "users, user_groups, courses, attempts, tickets (vues de progression)", 4, 3)
    page.add("show", "success", "Cartes d'indicateurs, graphiques et listes récentes", 6, 1)
    page.add("end", "end", "Fin", 7, 0)
    page.link("start", "open")
    page.link("open", "admin")
    page.link("admin", "denied", "Non")
    page.link("admin", "stats", "Oui")
    page.link("stats", "charts")
    page.link("read_db", "charts", "lit", style="data")
    page.link("charts", "lists")
    page.link("lists", "show")
    page.link("show", "end")
    page.notes = [
        "Toutes les valeurs viennent de la base, aucune donnée de démonstration (SCRUM-58, 64, 65).",
        "Lecture seule : aucune action n'est faite depuis cette page.",
        "Audit UI/UX : neuf cartes d'indicateurs avant les graphiques, hiérarchie à revoir (P2).",
    ]
    return story


def student_dashboard() -> Story:
    """SCRUM-25 · US17 : tableau de bord étudiant.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-25",
        story_id="US17",
        slug="tableau-de-bord-etudiant",
        title="Tableau de bord étudiant",
        roles="Étudiant",
        status="Implémentée (défaut connu)",
        status_detail="Cours accessibles, progression, prochaine étape, activité récente avec les scores, accès rapides, données de l'élève connecté seulement. Défaut P1 : la carte « Continue sur ta lancée » peut mêler deux cours",
        routes="/tableau-de-bord",
        identification="SCRUM-25 ↔ US17 (Jira, 29/11) ; interface : SCRUM-49",
        sources="routes/student.py (_get_student_dashboard_data) ; queries/dashboard/*_by_student.sql ; templates/tableau_de_bord.html",
    )
    page = story.page("Vue fonctionnelle", "Route : GET /tableau-de-bord · requêtes dashboard/list_student_courses, list_next_steps_by_student, get_last_completed_lesson_by_student, list_recent_activities_by_student")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Se connecte : arrive sur son tableau de bord", 1, 0)
    page.add("student", "decision", "Étudiant ?", 2, 1)
    page.add("denied", "fail", "403 ou /login", 2, 2)
    page.add("announce", "server", "Annonce d'abord les cours dont l'ouverture est arrivée (SCRUM-31)", 3, 1)
    page.add("read", "server", "Lit ses cours accessibles, leur progression et leur prochaine étape, sa dernière leçon et son activité", 4, 1)
    page.add("read_db", "db", "vues student_courses, student_course_steps, student_course_progress ; attempts", 4, 3)
    page.add("cards", "success", "« Continue sur ta lancée », cartes « Mes cours », activité récente, aide", 5, 1)
    page.add("go", "user", "Clique « Commencer le cours », « Reprendre la leçon » ou « Passer le QCM »", 6, 0)
    page.add("end", "end", "Fin : ouvre directement la prochaine étape (SCRUM-26)", 7, 0)
    page.link("start", "open")
    page.link("open", "student")
    page.link("student", "denied", "Non")
    page.link("student", "announce", "Oui")
    page.link("announce", "read")
    page.link("read_db", "read", "lit", style="data")
    page.link("read", "cards")
    page.link("cards", "go")
    page.link("go", "end")
    page.notes = [
        "Les données sont celles de l'élève de la session, jamais d'un paramètre de l'adresse.",
        "Défaut (audit P1) : si le cours de la dernière leçon terminée est fini, la carte affiche la prochaine étape d'un autre cours sous le titre du premier, avec « 100 % ».",
    ]
    return story


def resume_course() -> Story:
    """SCRUM-26 · US19 : reprendre un cours.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-26",
        story_id="US19",
        slug="reprendre-cours",
        title="Reprendre un cours",
        roles="Étudiant",
        status="Partielle",
        status_detail=(
            "La reprise ouvre la prochaine étape à faire, recalculée depuis la progression enregistrée : elle survit à la "
            "déconnexion et respecte les accès. Écart Jira : la dernière étape consultée n'est pas enregistrée "
            "(ouvrir une leçon sans la terminer n'est pas mémorisé)"
        ),
        routes="/tableau-de-bord, /mes-cours (boutons « Commencer le cours », « Reprendre la leçon », « Passer le QCM »)",
        identification="SCRUM-26 ↔ US19 (Jira, 29/11)",
        sources="queries/dashboard/list_next_steps_by_student.sql ; routes/student.py (_get_course_resume_target)",
    )
    page = story.page("Vue fonctionnelle", "Requêtes dashboard/list_next_steps_by_student, get_last_completed_lesson_by_student · vues student_course_steps, student_special_lessons")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début : l'élève revient, même après déconnexion", 0, 0)
    page.add("open", "user", "Ouvre son tableau de bord ou « Mes cours »", 1, 0)
    page.add("compute", "server", "Pour chaque cours : premier bloc ouvert et non fait, sinon leçon spéciale débloquée non faite", 2, 1)
    page.add("read_db", "db", "lesson_completions, attempts (via les vues élève)", 2, 3)
    page.add("has_step", "decision", "Reste-t-il une étape ?", 3, 1)
    page.add("done", "end", "Fin : cours terminé, pas de bouton de reprise", 3, 2)
    page.add("button", "ui", "Bouton « Commencer le cours » (rien de fait), « Reprendre la leçon » ou « Passer le QCM » vers cette étape", 4, 1)
    page.add("click", "user", "Clique le bouton", 5, 0)
    page.add("access", "decision", "Étape toujours ouverte pour lui ? (contrôle dans le SQL)", 6, 1)
    page.add("denied", "fail", "404 : cours retiré de son groupe ou dépublié entre-temps", 6, 2)
    page.add("show", "success", "La leçon ou le QCM s'ouvre là où il en était", 7, 1)
    page.add("end", "end", "Fin", 8, 0)
    page.link("start", "open")
    page.link("open", "compute")
    page.link("read_db", "compute", "lit", style="data")
    page.link("compute", "has_step")
    page.link("has_step", "done", "Non")
    page.link("has_step", "button", "Oui")
    page.link("button", "click")
    page.link("click", "access")
    page.link("access", "denied", "Non")
    page.link("access", "show", "Oui")
    page.link("show", "end")
    page.notes = [
        "Écart Jira : « dernière étape consultée » n'est pas stockée ; c'est la prochaine étape à faire qui est proposée.",
        "Une tentative de QCM en cours est reprise avec ses réponses enregistrées (SCRUM-16).",
        "Défaut P1 connu sur la carte du tableau de bord (voir SCRUM-25).",
    ]
    return story


def account_activation() -> Story:
    """SCRUM-27 · US24 : activer un compte importé (articulation de SCRUM-9 et SCRUM-12).

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-27",
        story_id="US24",
        slug="activer-compte-importe",
        title="Activer un compte importé",
        roles="Administrateur (import) ; étudiant ou professeur (activation)",
        status="Implémentée par SCRUM-9 et SCRUM-12 (écart)",
        status_detail=(
            "Compte créé par CSV avec un rôle imposé et un mot de passe temporaire, activé au choix du premier mot de passe. "
            "Écart : une page publique /inscription (provisoire, répond 501) existe encore, avec un lien « Créer un compte » sur la connexion"
        ),
        routes="/admin/utilisateurs/import ; /login ; /premier-mot-de-passe ; /inscription (provisoire)",
        identification="SCRUM-27 ↔ US24 (Jira, 29/11 : « Revue en cours », fusion possible avec SCRUM-9 et SCRUM-12)",
        sources="services/user_import.py ; routes/auth.py (first_password, show_registration_form) ; templates/login.html",
    )
    page = story.page("Vue fonctionnelle", "Parcours détaillés : SCRUM-9 (import) et SCRUM-12 (premier mot de passe)")
    functional_lanes(page, "Utilisateur importé")
    page.add("start", "start", "Début", 0, 0)
    page.add("import", "server", "L'admin importe le CSV : compte créé, rôle 0 ou 1 imposé par le fichier, mot de passe temporaire (SCRUM-9)", 1, 1)
    page.add("users_db", "db", "users (must_change_password = 1)", 1, 3)
    page.add("receive", "user", "Reçoit son mot de passe temporaire de l'admin, hors plateforme", 2, 0)
    page.add("login", "user", "Se connecte avec ce mot de passe", 3, 0)
    page.add("must", "decision", "Mot de passe encore à choisir ?", 4, 1)
    page.add("ready", "end", "Fin : compte déjà actif, tableau de bord", 4, 2)
    page.add("choose", "ui", "Seule page ouverte : « Premier mot de passe » (SCRUM-12)", 5, 1)
    page.add("set", "server", "Enregistre le hash et lève l'obligation : le compte est actif", 6, 1)
    page.add("active", "success", "Accès à son espace, selon le rôle reçu à l'import", 7, 1)
    page.add("end", "end", "Fin", 8, 0)
    page.link("start", "import")
    page.link("import", "users_db", "écrit", style="data")
    page.link("import", "receive")
    page.link("receive", "login")
    page.link("login", "must")
    page.link("must", "ready", "Non")
    page.link("must", "choose", "Oui")
    page.link("choose", "set")
    page.link("set", "active")
    page.link("active", "end")
    page.notes = [
        "Aucun choix de rôle par l'utilisateur ; le niveau administrateur est refusé à l'import.",
        "Écart : /inscription reste publique (formulaire provisoire qui répond 501) et la connexion propose « Créer un compte ».",
        "SCRUM-27 recouvre SCRUM-9 et SCRUM-12 : fusion à décider par l'équipe.",
    ]
    return story


def positive_feedback() -> Story:
    """SCRUM-32 · US14 : retour valorisant après un test réussi.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-32",
        story_id="US14",
        slug="retour-valorisant",
        title="Retour valorisant après un test réussi",
        roles="Étudiant",
        status="Implémentée",
        status_detail="Message « Bravo, vous avez réussi ce test ! » affiché avec le score, le seuil, le statut et la correction (commit f375db3)",
        routes="/qcm/tentatives/<id>",
        identification="SCRUM-32 ↔ US14 (Jira, 29/11)",
        sources="templates/qcm_resultat.html ; routes/student.py (show_quiz_result)",
    )
    page = story.page("Vue fonctionnelle", "Page résultat d'une tentative (no-store)")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début : soumet un QCM (SCRUM-16)", 0, 0)
    page.add("own", "decision", "Tentative à lui et soumise ?", 1, 1)
    page.add("denied", "fail", "404", 1, 2)
    page.add("result", "ui", "Score, statut, seuil appliqué, questions réussies, correction détaillée", 2, 1)
    page.add("passed", "decision", "Réussi ?", 3, 1)
    page.add("bravo", "success", "Message positif : « Bravo, vous avez réussi ce test ! Continuez sur cette belle lancée. »", 4, 1)
    page.add("failed", "ui", "Pas de message positif ; statut « Échoué » (voir SCRUM-23)", 4, 2)
    page.add("end", "end", "Fin : retour au QCM ou à « Mes cours »", 5, 0)
    page.link("start", "own")
    page.link("own", "denied", "Non")
    page.link("own", "result", "Oui")
    page.link("result", "passed")
    page.link("passed", "bravo", "Oui")
    page.link("passed", "failed", "Non")
    page.link("bravo", "end")
    page.link("failed", "end", style="alt")
    page.notes = [
        "Le message s'ajoute aux informations objectives du résultat, il ne les remplace pas.",
        "Annoncé aux lecteurs d'écran (role=status).",
    ]
    return story


def dark_mode() -> Story:
    """SCRUM-35 · US21 : mode sombre.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-35",
        story_id="US21",
        slug="mode-sombre",
        title="Ajouter un mode sombre",
        roles="Étudiant, professeur, administrateur",
        status="Partielle",
        status_detail=(
            "Bouton « Mode sombre » dans les trois espaces, choix gardé dans le navigateur (localStorage). Écarts : les contrôles "
            "natifs restent clairs (boutons radio du QCM peu lisibles, P1), choix non lié au compte, pages publiques non concernées"
        ),
        routes="Toutes les pages privées (bouton de la barre latérale)",
        identification="SCRUM-35 ↔ US21 (Jira, 29/11)",
        sources="templates/base.html ; static/js/theme.js ; static/css/ui.css (règle color-scheme) ; audit UI/UX",
    )
    page = story.page("Vue fonctionnelle", "base.html et static/js/theme.js · clé localStorage epidev-theme · classe body.dashboard-dark")
    functional_lanes(page, "Utilisateur connecté", "Navigateur (localStorage)")
    page.add("start", "start", "Début", 0, 0)
    page.add("click", "user", "Clique « Mode sombre » dans la barre latérale", 1, 0)
    page.add("toggle", "server", "Le script bascule la classe dashboard-dark du corps de page", 2, 1)
    page.add("save", "db", "localStorage : epidev-theme = dark ou light", 2, 3)
    page.add("next", "user", "Ouvre une autre page, ou revient plus tard sur ce navigateur", 3, 0)
    page.add("saved", "decision", "Préférence enregistrée sur ce navigateur ?", 4, 1)
    page.add("light", "end", "Fin : mode clair (par défaut)", 4, 2)
    page.add("dark", "success", "Page en mode sombre : fonds, cartes, tableaux et formulaires adaptés", 5, 1)
    page.add("native", "error", "Contrôles natifs (boutons radio, cases) restés clairs : règle color-scheme jamais appliquée", 6, 1)
    page.add("end", "end", "Fin", 7, 0)
    page.link("start", "click")
    page.link("click", "toggle")
    page.link("toggle", "save", "écrit", style="data")
    page.link("toggle", "next")
    page.link("next", "saved")
    page.link("save", "saved", "lit", style="data")
    page.link("saved", "light", "Non")
    page.link("saved", "dark", "Oui")
    page.link("dark", "native")
    page.link("native", "end")
    page.notes = [
        "Cause du défaut : ui.css applique color-scheme: dark à html[data-theme=\"dark\"], attribut que le script ne pose jamais.",
        "Préférence par navigateur, pas par compte ; les pages publiques (connexion, informations) restent claires.",
        "Contrastes et tableaux en sombre : voir l'audit UI/UX (captures *-sombre.png).",
    ]
    return story


STORIES = [pass_threshold, progress, admin_dashboard, student_dashboard, resume_course, account_activation, positive_feedback, dark_mode]
