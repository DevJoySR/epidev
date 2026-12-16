"""Diagrammes des User Stories de l'apprentissage : leçons, QCM, résultats, certificats, notifications."""

from __future__ import annotations

from stories_courses import add_publication_page
from story import Story, functional_lanes, technical_lanes


def lesson_reading() -> Story:
    """SCRUM-15 : lire une leçon, la terminer et déverrouiller l'étape suivante.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-15",
        story_id="US11",
        slug="lecture-validation-lecons",
        title="Lire et terminer une leçon (progression et déverrouillage)",
        roles="Étudiant",
        status="Implémentée",
        status_detail="Implémentée (PR #27, réunion des deux versions le 29/11) ; Jira inaccessible pendant le développement",
        routes="/cours/<id>, /lecons/<id> (GET) ; /lecons/<id>/terminer (POST) ; /etudiante/lecons/… (308)",
        identification="SCRUM-15 ↔ US11 (Jira, 29/11)",
        sources="doc technique §2.2, §6.2, §6.3 ; services/lesson_reading.py ; routes/student.py ; vues student_course_steps et student_course_progress",
    )

    page = story.page("Vue fonctionnelle", "Routes : /cours/<id>, /lecons/<id>, POST /lecons/<id>/terminer · Code : services/lesson_reading.py")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre un cours depuis « Mes cours » ou le tableau de bord", 1, 0)
    page.add("course_ok", "decision", "Cours accessible ? (publié, de son groupe, ouvert)", 2, 1)
    page.add("course_ko", "fail", "404 : l'existence du cours n'est pas révélée", 2, 2)
    page.add("course_page", "ui", "Page du cours : étapes dans l'ordre (Validée, En cours, Verrouillée) et progression", 3, 1)
    page.add("click", "user", "Ouvre la leçon « En cours » (prochaine étape)", 4, 0)
    page.add("lesson_ok", "decision", "Leçon ouverte ? (tous les blocs précédents faits)", 5, 1)
    page.add("lesson_ko", "fail", "404 : leçon verrouillée ou d'un autre groupe", 5, 2)
    page.add("lesson_page", "ui", "Leçon affichée : HTML assaini, médias contrôlés, sommaire du cours (prochaine étape signalée)", 6, 1)
    page.add("finish", "user", "Lit puis clique « Terminer la leçon »", 7, 0)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 8, 1)
    page.add("csrf_ko", "fail", "400 : leçon réaffichée avec le motif, rien n'est écrit", 8, 2)
    page.add("save", "server", "Enregistre la leçon terminée, sans doublon (double clic, deux onglets)", 9, 1)
    page.add("save_db", "db", "lesson_completions", 9, 3)
    page.add("unlock", "server", "Le bloc suivant (leçon ou QCM) s'ouvre ; la progression est recalculée", 10, 1)
    page.add("views_db", "db", "vues student_course_steps, student_course_progress", 10, 3)
    page.add("complete", "decision", "Cours à 100 % ?", 11, 1)
    page.add("complete_yes", "end", "Fin : « Cours terminé » ; certificat si le QCM final est réussi (SCRUM-34)", 11, 2)
    page.add("next", "success", "Message « Leçon enregistrée comme terminée » et lien vers l'étape suivante", 12, 1)
    page.add("end", "end", "Fin : l'élève poursuit avec la prochaine étape", 13, 0)
    page.link("start", "open")
    page.link("open", "course_ok")
    page.link("course_ok", "course_ko", "Non")
    page.link("course_ok", "course_page", "Oui")
    page.link("course_page", "click")
    page.link("click", "lesson_ok")
    page.link("lesson_ok", "lesson_ko", "Non")
    page.link("lesson_ok", "lesson_page", "Oui")
    page.link("lesson_page", "finish")
    page.link("finish", "csrf")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "save", "Oui")
    page.link("save", "save_db", "écrit", style="data")
    page.link("save", "unlock")
    page.link("views_db", "unlock", "calcule", style="data")
    page.link("unlock", "complete")
    page.link("complete", "complete_yes", "Oui")
    page.link("complete", "next", "Non")
    page.link("next", "end")
    page.notes = [
        "Ouvrir une leçon ne la termine pas : la validation est manuelle et déclarative.",
        "Aucune route ne supprime une validation.",
        "Le contrôle est dans le SQL : une adresse tapée à la main ne contourne rien.",
        "Même pourcentage partout : page du cours, Mes cours, Ma progression, tableau de bord.",
    ]

    page = story.page("Flux technique", "POST /lecons/<id>/terminer · routes/student.py (submit_lesson_completion) → services/lesson_reading.py")
    technical_lanes(page)
    page.add("start", "start", "POST /lecons/<id>/terminer (csrf_token)", 0, 0)
    page.add("role", "decision", "Étudiant connecté ? (role_required)", 1, 1)
    page.add("role_ko", "fail", "302 vers /login ou 403", 1, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 2, 1)
    page.add("csrf_ko", "fail", "400 + page de la leçon", 2, 2)
    page.add("insert", "server", "lessons/insert_lesson_completion", 3, 1, detail="INSERT … SELECT seulement si la leçon est ouverte à l'élève ; ON CONFLICT DO NOTHING")
    page.add("insert_db", "db", "lesson_completions (clé primaire user_id, lesson_id)", 3, 3)
    page.add("inserted", "decision", "1 ligne insérée ?", 4, 1)
    page.add("reread", "server", "Relit la leçon dans la transaction", 4, 2, detail="lessons/get_lesson_by_id_and_user")
    page.add("already", "decision", "Déjà terminée ?", 5, 2)
    page.add("certificates", "server", "Délivre le certificat si le cours devient certifiable", 5, 1, detail="award_certificates ; un échec est journalisé sans annuler la validation")
    page.add("closed", "fail", "404 : leçon fermée ou inconnue, rien n'est écrit", 6, 2)
    page.add("redirect", "ui", "303 vers /lecons/<id> + message flash affiché une fois", 7, 0)
    page.add("end", "end", "Fin : statuts recalculés par les vues à l'affichage", 8, 0)
    page.link("start", "role")
    page.link("role", "role_ko", "Non")
    page.link("role", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "insert", "Oui")
    page.link("insert", "insert_db", "écrit", style="data")
    page.link("insert", "inserted")
    page.link("inserted", "reread", "Non")
    page.link("inserted", "certificates", "Oui")
    page.link("reread", "already")
    page.link("already", "certificates", "Oui")
    page.link("already", "closed", "Non")
    page.link("certificates", "redirect")
    page.link("redirect", "end")
    page.notes = [
        "L'élève est toujours celui de la session : un champ user_id ajouté au formulaire est ignoré.",
        "Testé avec 8 requêtes simultanées : une seule ligne en base.",
        "Erreur SQLite : transaction annulée, 500 avec un message sans détail technique.",
        "Anciennes adresses /etudiante/lecons/… : 308 vers les routes canoniques.",
    ]

    page = story.page("Règles : statut d'un bloc et progression", "Vues SQL student_course_steps, student_course_progress ; requête dashboard/list_next_steps_by_student (doc technique §6.2, §6.3)")
    page.lane("Règle calculée par les vues SQL (rien n'est stocké en plus)", "server", 0, 1, 2)
    page.add("start", "start", "Pour chaque bloc du cours, dans l'ordre", 0, 1)
    page.add("done", "decision", "Bloc fait ? (leçon terminée ou QCM réussi au seuil)", 1, 1)
    page.add("validated", "success", "Statut « Validée »", 1, 2)
    page.add("open", "decision", "Tous les blocs précédents faits ?", 2, 1)
    page.add("in_progress", "ui", "Statut « En cours » : bloc ouvert, lien actif", 2, 2)
    page.add("locked", "disabled", "Statut « Verrouillée » : cadenas, accès direct = 404", 2, 0)
    page.add("progress", "server", "Progression = blocs faits ÷ blocs du cours, arrondie au pourcentage", 3, 1)
    page.add("full", "decision", "100 % ?", 4, 1)
    page.add("finished", "end", "Cours terminé (is_completed)", 4, 2)
    page.add("next", "end", "Prochaine étape : 1er bloc ouvert non fait, sinon leçon spéciale débloquée", 5, 1)
    page.link("start", "done")
    page.link("done", "validated", "Oui")
    page.link("done", "open", "Non")
    page.link("open", "in_progress", "Oui")
    page.link("open", "locked", "Non")
    page.link("validated", "progress", style="alt")
    page.link("in_progress", "progress", style="alt")
    page.link("locked", "progress", style="alt")
    page.link("progress", "full")
    page.link("full", "finished", "Oui")
    page.link("full", "next", "Non")
    page.notes = [
        "Un échec au QCM ne retire rien et n'ouvre rien.",
        "Une leçon placée après un QCM ne s'ouvre qu'une fois ce QCM réussi.",
        "Les leçons spéciales (SCRUM-23) ne comptent pas dans la progression.",
        "Un cours sans bloc affiche 0 % et « Ce cours ne contient encore aucune leçon. »",
    ]
    return story


def take_quiz() -> Story:
    """SCRUM-16 · US12 : passer un QCM, une question par page, correction après soumission.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-16",
        story_id="US12",
        slug="passer-qcm",
        title="Passer un QCM",
        roles="Étudiant",
        status="Implémentée",
        status_detail="Implémentée (PR #16) ; seuil affiché avant le QCM, sans limite de temps, correction après soumission",
        routes="/qcm/<id>, /qcm/<id>/questions/<n>, /qcm/<id>/terminer (GET, POST) ; /qcm/tentatives/<id> (GET)",
        identification="SCRUM-16 ↔ US12 retrouvé dans l'historique (« US12 — Passer un QCM »)",
        sources="doc technique §2.2, §6.3, §6.7 ; services/quiz_attempts.py ; routes/student.py ; queries/qcm (…_and_user)",
    )

    page = story.page("Vue fonctionnelle", "Routes : /qcm/<id>, /qcm/<id>/questions/<n>, /qcm/<id>/terminer, /qcm/tentatives/<id> · Code : services/quiz_attempts.py")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre le QCM depuis la page du cours ou « Mes cours »", 1, 0)
    page.add("access", "decision", "QCM accessible ? (bloc ouvert d'un cours de son groupe)", 2, 1)
    page.add("access_ko", "fail", "404 : QCM verrouillé ou inconnu (existence non révélée)", 2, 2)
    page.add("intro", "ui", "Présentation : seuil de réussite, nombre de questions, repassable, meilleur score, historique", 3, 1)
    page.add("begin", "user", "Clique « Commencer » (ou reprend sa tentative en cours)", 4, 0)
    page.add("can_start", "decision", "Peut commencer ? (repassable, ou jamais soumis)", 5, 1)
    page.add("cannot", "fail", "409 : QCM non repassable déjà soumis", 5, 2)
    page.add("attempt", "server", "Crée la tentative, ou reprend celle en cours (jamais deux à la fois)", 6, 1)
    page.add("attempt_db", "db", "attempts", 6, 3)
    page.add("answer", "user", "Répond à une question (Précédent / Suivant), sans limite de temps", 7, 0)
    page.add("answer_ok", "decision", "Réponse valide ? (choix de cette question, un seul en choix unique)", 8, 1)
    page.add("answer_ko", "error", "400 : réponse refusée, l'ancienne est gardée", 8, 2)
    page.add("save", "server", "Enregistre la réponse en base (reprise possible après rechargement)", 9, 1)
    page.add("answers_db", "db", "attempt_answers", 9, 3)
    page.add("submit", "user", "Clique « Terminer » : récapitulatif des questions sans réponse, puis « Soumettre »", 10, 0)
    page.add("score", "server", "Calcule le score en SQL : question réussie si toutes les bonnes réponses et aucune mauvaise", 11, 1)
    page.add("score_db", "db", "attempts (score, réussite, seuil figés)", 11, 3)
    page.add("passed", "decision", "Score ≥ seuil ?", 12, 1)
    page.add("success", "success", "Réussi : bloc validé, étape suivante déverrouillée, certificat possible", 12, 2)
    page.add("failure", "error", "Échoué : rien ne se déverrouille ; nouvelle tentative si repassable", 13, 1)
    page.add("result", "ui", "Résultat : score, statut, correction détaillée question par question", 14, 1)
    page.add("end", "end", "Fin : la meilleure note est retenue", 15, 0)
    page.link("start", "open")
    page.link("open", "access")
    page.link("access", "access_ko", "Non")
    page.link("access", "intro", "Oui")
    page.link("intro", "begin")
    page.link("begin", "can_start")
    page.link("can_start", "cannot", "Non")
    page.link("can_start", "attempt", "Oui")
    page.link("attempt", "attempt_db", "écrit", style="data")
    page.link("attempt", "answer")
    page.link("answer", "answer_ok")
    page.link("answer_ok", "answer_ko", "Non")
    page.link("answer_ok", "save", "Oui")
    page.link("save", "answers_db", "écrit", style="data")
    page.link("save", "answer", "question suivante", style="alt")
    page.link("save", "submit", "dernière question")
    page.link("submit", "score")
    page.link("score", "score_db", "écrit", style="data")
    page.link("score", "passed")
    page.link("passed", "success", "Oui")
    page.link("passed", "failure", "Non")
    page.link("success", "result", style="alt")
    page.link("failure", "result")
    page.link("result", "end")
    page.notes = [
        "Seuil par défaut : 70 %, figé au moment de la soumission.",
        "Repassable par défaut : tentatives illimitées, meilleure note retenue ; un QCM réussi le reste.",
        "Une question sans réponse compte comme ratée.",
        "Les bonnes réponses ne sont jamais envoyées au navigateur avant la soumission.",
    ]

    page = story.page("Flux technique", "routes/student.py (submit_qcm_start, submit_qcm_answer, submit_qcm_attempt) → services/quiz_attempts.py → queries/qcm")
    technical_lanes(page)
    page.add("start", "start", "POST /qcm/<id> (démarrer)", 0, 0)
    page.add("guard", "decision", "Étudiant et jeton CSRF valide ?", 1, 1)
    page.add("guard_ko", "fail", "302 vers /login, 403 ou 400", 1, 2)
    page.add("insert", "server", "qcm/insert_attempt si can_start_attempt", 2, 1, detail="index unique partiel : une seule tentative en cours par élève et par QCM")
    page.add("insert_db", "db", "attempts", 2, 3)
    page.add("started", "decision", "Tentative obtenue ?", 3, 1)
    page.add("started_ko", "fail", "404 (QCM fermé) ou 409 (non repassable déjà soumis)", 3, 2)
    page.add("answer_post", "ui", "POST /qcm/<id>/questions/<n> (attempt_id, option_id…, action)", 4, 0)
    page.add("answer_tx", "server", "Transaction de la réponse", 5, 1, detail="delete_attempt_answers_by_attempt_and_question (verrou), relecture, insert_attempt_answer par choix")
    page.add("answer_db", "db", "attempt_answers", 5, 3)
    page.add("answer_ok", "decision", "Choix valides et tentative encore en cours ?", 6, 1)
    page.add("answer_ko", "fail", "400 (choix invalides) ou 409 (déjà soumise) : transaction annulée", 6, 2)
    page.add("submit_post", "ui", "303 vers la question suivante… puis POST /qcm/<id>/terminer (attempt_id)", 7, 0)
    page.add("submit_tx", "server", "qcm/update_attempt_submission", 8, 1, detail="score, passed et pass_threshold_at_submission calculés et figés en une instruction ; un score envoyé est ignoré")
    page.add("submit_db", "db", "attempts (vue attempt_question_results)", 8, 3)
    page.add("owner", "decision", "Tentative de cet élève et de ce QCM ?", 9, 1)
    page.add("owner_ko", "fail", "404 : annulée", 9, 2)
    page.add("award", "server", "award_certificates", 10, 1, detail="certificat si le cours devient certifiable ; échec journalisé seulement")
    page.add("result", "ui", "303 vers /qcm/tentatives/<id> : résultat et correction (no-store)", 11, 0)
    page.add("end", "end", "Fin", 12, 0)
    page.link("start", "guard")
    page.link("guard", "guard_ko", "Non")
    page.link("guard", "insert", "Oui")
    page.link("insert", "insert_db", "écrit", style="data")
    page.link("insert", "started")
    page.link("started", "started_ko", "Non")
    page.link("started", "answer_post", "Oui")
    page.link("answer_post", "answer_tx")
    page.link("answer_tx", "answer_db", "écrit", style="data")
    page.link("answer_tx", "answer_ok")
    page.link("answer_ok", "answer_ko", "Non")
    page.link("answer_ok", "submit_post", "Oui")
    page.link("submit_post", "submit_tx")
    page.link("submit_tx", "submit_db", "écrit", style="data")
    page.link("submit_tx", "owner")
    page.link("owner", "owner_ko", "Non")
    page.link("owner", "award", "Oui")
    page.link("award", "result")
    page.link("result", "end")
    page.notes = [
        "Chaque POST porte le jeton CSRF ; il reste en session pour que plusieurs onglets fonctionnent.",
        "Double soumission : la tentative déjà soumise n'est pas modifiée et renvoie au même résultat.",
        "La correction (qcm/list_corrections_by_attempt_and_user) est la seule lecture élève de is_correct.",
        "Identifiant inconnu ou démesuré : 404, jamais 403.",
    ]
    return story


def admin_results() -> Story:
    """SCRUM-17 : l'administrateur consulte les notes avec le meilleur score par QCM.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-17",
        story_id="US13",
        slug="notes-resultats-admin",
        title="Consulter les notes et résultats (meilleur score par QCM)",
        roles="Administrateur",
        status="Implémentée",
        status_detail="Implémentée (PR #24) : statut et meilleur score par QCM, recherche, filtre. Écart Jira : date des tentatives non affichée ; compteurs non affichés",
        routes="/admin/notes-resultats (GET, ?status=, ?q=)",
        identification="SCRUM-17 ↔ US13 (Jira, 29/11)",
        sources="routes/admin.py (admin_results) ; administration.list_quiz_results ; queries/results/list_results.sql ; vue student_quiz_results",
    )

    page = story.page("Vue fonctionnelle", "Route : GET /admin/notes-resultats · Requête : results/list_results (vue student_quiz_results)")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre « Notes et résultats »", 1, 0)
    page.add("is_admin", "decision", "Administrateur ?", 2, 1)
    page.add("not_admin", "fail", "Refus : connexion ou 403", 2, 2)
    page.add("read", "server", "Lit une ligne par élève et par QCM de ses cours accessibles", 3, 1)
    page.add("read_db", "db", "vue student_quiz_results", 3, 3)
    page.add("status", "server", "Statut : Réussi, Échoué, En cours ou Non commencé ; score = meilleur score soumis", 4, 1)
    page.add("table", "ui", "Tableau et compteurs : résultats, réussis, échoués, en cours", 5, 1)
    page.add("filter", "user", "Filtre par statut ou cherche un nom, un e-mail, un groupe, un cours, un QCM", 6, 0)
    page.add("known", "decision", "Filtre de statut connu ?", 7, 1)
    page.add("unknown", "ui", "Filtre ignoré : tous les résultats sont affichés", 7, 2)
    page.add("filtered", "success", "Résultats filtrés (recherche paramétrée, 100 caractères au plus)", 8, 1)
    page.add("end", "end", "Fin", 9, 0)
    page.link("start", "open")
    page.link("open", "is_admin")
    page.link("is_admin", "not_admin", "Non")
    page.link("is_admin", "read", "Oui")
    page.link("read_db", "read", "lit", style="data")
    page.link("read", "status")
    page.link("status", "table")
    page.link("table", "filter")
    page.link("filter", "known")
    page.link("known", "unknown", "Non")
    page.link("known", "filtered", "Oui")
    page.link("unknown", "filtered", style="alt")
    page.link("filtered", "end")
    page.notes = [
        "Réussi dès qu'une tentative soumise est réussie, même après un échec ultérieur.",
        "Les tentatives en cours ne donnent pas de score.",
        "Le professeur a une page équivalente limitée à ses groupes (/professeur/resultats, ROLE-02).",
        "Lecture seule : aucune note n'est modifiable.",
    ]
    return story


def certificates() -> Story:
    """SCRUM-34 : certificat PDF délivré une fois pour un cours terminé avec un QCM final réussi.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-34",
        story_id="US20",
        slug="certificats-pdf",
        title="Obtenir et télécharger un certificat PDF",
        roles="Étudiant (administrateur : lecture)",
        status="Implémentée",
        status_detail="Implémentée au lot 2 (PR #29, A03) : éligibilité = 100 % et QCM final réussi (règle à confirmer par l'équipe pour un cours qui finit par une leçon)",
        routes="/certificats, /progression (GET) ; /certificats/<id>/telecharger (GET) ; /admin/certificats/<id>/telecharger (GET)",
        identification="SCRUM-34 ↔ US20 (Jira, 29/11)",
        sources="doc technique §2.2, §6.3 ; services/certificates.py ; certificate_pdf.py ; routes/certificate_download.py ; queries/certificates",
    )

    page = story.page("Vue fonctionnelle", "Pages : Ma progression, Mes certificats, tableau de bord · Code : services/certificates.py")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("trigger", "user", "Termine la dernière étape d'un cours, ou ouvre tableau de bord, Ma progression ou Mes certificats", 1, 0)
    page.add("full", "decision", "Cours terminé à 100 % ?", 2, 1)
    page.add("not_full", "end", "Fin : statut « En cours », pas de certificat", 2, 2)
    page.add("final", "decision", "Dernier bloc = QCM final réussi ?", 3, 1)
    page.add("no_final", "end", "Fin : statut « Terminé », sans certificat", 3, 2)
    page.add("exists", "decision", "Certificat déjà délivré ?", 4, 1)
    page.add("exists_yes", "end", "Fin : rien n'est écrit (un seul certificat par élève et par cours)", 4, 2)
    page.add("award", "server", "Délivre le certificat (score du QCM final figé) et la notification « Certificat obtenu »", 5, 1)
    page.add("award_db", "db", "certificates, notifications", 5, 3)
    page.add("shown", "ui", "« Certificat obtenu » dans Ma progression, Mes certificats et le tableau de bord", 6, 1)
    page.add("download", "user", "Clique « Télécharger PDF »", 7, 0)
    page.add("owner", "decision", "Certificat de cet élève ?", 8, 1)
    page.add("owner_ko", "fail", "404 (certificat d'un autre élève ou inconnu)", 8, 2)
    page.add("pdf", "success", "PDF A4 paysage : CERT-001, élève, cours, date, meilleur score au QCM final", 9, 1)
    page.add("end", "end", "Fin : fichier certificat-CERT-001.pdf téléchargé", 10, 0)
    page.link("start", "trigger")
    page.link("trigger", "full")
    page.link("full", "not_full", "Non")
    page.link("full", "final", "Oui")
    page.link("final", "no_final", "Non")
    page.link("final", "exists", "Oui")
    page.link("exists", "exists_yes", "Oui")
    page.link("exists", "award", "Non")
    page.link("award", "award_db", "écrit", style="data")
    page.link("award", "shown")
    page.link("shown", "download")
    page.link("download", "owner")
    page.link("owner", "owner_ko", "Non")
    page.link("owner", "pdf", "Oui")
    page.link("pdf", "end")
    page.notes = [
        "Règle appliquée : 100 % ET QCM final réussi ; un cours qui finit par une leçon ne délivre rien (décision à trancher, A03).",
        "Un certificat n'est jamais retiré : nouvelle tentative, modification ou dépublication du cours n'y changent rien.",
        "Critères Jira de SCRUM-34 non relus : règle à confirmer avec l'équipe.",
    ]

    page = story.page("Flux technique", "services/certificates.py (award_certificates, load_student_certificate) → certificate_pdf.py → queries/certificates")
    technical_lanes(page)
    page.add("start", "start", "Leçon terminée, QCM soumis, ou affichage d'une page élève", 0, 0, width=230)
    page.add("award", "server", "award_certificates(user_id)", 1, 1, detail="cours certifiables (is_certifiable) et sans certificat seulement")
    page.add("award_db", "db", "student_course_progress, student_course_steps (is_final_quiz, is_done)", 1, 3)
    page.add("eligible", "decision", "Un cours certifiable sans certificat ?", 2, 1)
    page.add("none", "end", "Aucune écriture (page affichée plusieurs fois)", 2, 2)
    page.add("insert", "server", "Transaction : certificates/insert_certificate", 3, 1, detail="conditions relues dans le SQL ; UNIQUE (user_id, course_id) + ON CONFLICT DO NOTHING")
    page.add("insert_db", "db", "certificates", 3, 3)
    page.add("inserted", "decision", "Ligne réellement insérée ?", 4, 1)
    page.add("concurrent", "end", "Rien de plus : un appel concurrent l'a déjà délivré", 4, 2)
    page.add("notify", "server", "notifications/insert_notification (type certificate)", 5, 1)
    page.add("notify_db", "db", "notifications", 5, 3)
    page.add("db_error", "decision", "Erreur SQLite ?", 6, 1)
    page.add("logged", "error", "CertificateError journalisée : l'étape et la page restent valides ; nouvel essai au prochain affichage", 6, 2)
    page.add("download", "ui", "GET /certificats/<id>/telecharger", 7, 0)
    page.add("owner", "decision", "Certificat du compte connecté ?", 8, 1)
    page.add("owner_ko", "fail", "404 (propriété vérifiée dans le SQL)", 8, 2)
    page.add("read_db", "db", "certificates/get_certificate_by_id_and_user", 8, 3)
    page.add("pdf", "server", "certificate_pdf.py : PDF 1.4 écrit sans dépendance (Helvetica, WinAnsi)", 9, 1)
    page.add("response", "ui", "200 application/pdf en pièce jointe, Cache-Control: private, no-store", 10, 0)
    page.add("end", "end", "Fin", 11, 0)
    page.link("start", "award")
    page.link("award_db", "award", "lit", style="data")
    page.link("award", "eligible")
    page.link("eligible", "none", "Non")
    page.link("eligible", "insert", "Oui")
    page.link("insert", "insert_db", "écrit", style="data")
    page.link("insert", "inserted")
    page.link("inserted", "concurrent", "Non")
    page.link("inserted", "notify", "Oui")
    page.link("notify", "notify_db", "écrit", style="data")
    page.link("notify", "db_error")
    page.link("db_error", "logged", "Oui")
    page.link("db_error", "download", "Non")
    page.link("download", "owner")
    page.link("read_db", "owner", "lit", style="data")
    page.link("owner", "owner_ko", "Non")
    page.link("owner", "pdf", "Oui")
    page.link("pdf", "response")
    page.link("response", "end")
    page.notes = [
        "Testé avec 6 appels simultanés : un seul certificat, une seule notification.",
        "Administrateur : /admin/certificats/<id>/telecharger, lecture seule, sans lien dans l'interface.",
        "Professeur : aucun accès aux certificats.",
        "Panne SQLite ou PDF au téléchargement : 500 avec un message sans détail technique.",
    ]
    return story


def notifications() -> Story:
    """SCRUM-33 : notifications internes persistantes ; envoi externe (Teams) désactivé.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-33",
        story_id="US15",
        slug="publication-notifications",
        title="Publier un cours et notifier les élèves (notifications internes)",
        roles="Administrateur (publication) ; étudiant (destinataire)",
        status="Implémentée (interne) ; Teams désactivé",
        status_detail="Brouillon puis publication, notification new_course aux seuls groupes ouverts, sans doublon : conforme à US15. Envoi Teams désactivé (29/11) ; type quiz_passed jamais créé",
        routes="/notifications (GET) ; /notifications/<id>/lue (POST) ; flask deliver-notifications, announce-openings",
        identification="SCRUM-33 ↔ US15 « Notifier la publication d'un cours » (Jira, 29/11) ; inclut la publication (ancien fichier SCRUM-XX_US15)",
        sources="doc technique §6.6, §6.8 ; services/administration.py ; services/quiz_import.py ; services/certificates.py ; services/notification_delivery.py ; routes/student.py",
    )

    add_publication_page(story)

    page = story.page("Sources des notifications", "Table notifications · types new_course, schedule_change, quiz_added, ticket_reply, certificate (quiz_passed jamais créé)")
    page.lane("Événement déclencheur", "neutral", 0).lane("EpiDev : notification créée", "server", 1).lane("SQLite", "db", 2).lane("Service externe", "external", 3)
    page.add("publish", "user", "Publication d'un cours ou ouverture à sa date (US15, SCRUM-31)", 0, 0)
    page.add("new_course", "server", "new_course : élèves des groupes ouverts, une fois par élève et par cours", 0, 1)
    page.add("schedule", "user", "Nouvelle date d'ouverture future d'un cours publié (SCRUM-31)", 1, 0)
    page.add("schedule_change", "server", "schedule_change : « Le cours X ouvrira le … »", 1, 1)
    page.add("quiz", "user", "QCM importé dans un cours publié jamais commencé (SCRUM-14)", 2, 0)
    page.add("quiz_added", "server", "quiz_added : élèves qui voient le cours", 2, 1)
    page.add("db", "db", "notifications (persistantes, lues / non lues)", 2, 2)
    page.add("teams", "disabled", "Microsoft Teams : envoi désactivé ; deliver-notifications ne lit rien et renvoie 0", 2, 3)
    page.add("reply", "user", "Réponse de l'administrateur à un ticket (ROLE-01)", 3, 0)
    page.add("ticket_reply", "server", "ticket_reply : auteur du ticket, avec un extrait", 3, 1)
    page.add("certificate_event", "user", "L'élève termine un cours avec un QCM final réussi (SCRUM-34)", 4, 0)
    page.add("certificate", "server", "certificate : « Certificat obtenu : <cours> »", 4, 1)
    page.add("passed_event", "user", "L'élève réussit un QCM", 5, 0)
    page.add("quiz_passed", "disabled", "quiz_passed : prévu par le schéma, jamais créé par le code", 5, 1)
    page.link("publish", "new_course")
    page.link("schedule", "schedule_change")
    page.link("quiz", "quiz_added")
    page.link("reply", "ticket_reply")
    page.link("certificate_event", "certificate")
    page.link("passed_event", "quiz_passed", style="off")
    page.link("new_course", "db", "insère", style="data")
    page.link("schedule_change", "db", style="data")
    page.link("quiz_added", "db", "insère", style="data")
    page.link("ticket_reply", "db", style="data")
    page.link("certificate", "db", style="data")
    page.link("db", "teams", "désactivé", style="off")
    page.notes_title = "À retenir"
    page.notes = [
        "Chaque notification est insérée dans la même transaction que l'action qui la cause.",
        "Envoi externe désactivé le 29/11 : chaque avis vise un seul élève, un canal Teams est partagé (confidentialité).",
        "Réactiver un canal externe demande une décision (message collectif sans donnée personnelle).",
    ]

    page = story.page("Consultation par l'élève", "Routes : GET /notifications, POST /notifications/<id>/lue · Code : routes/student.py")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("bell", "user", "Voit le nombre de non lues sur la cloche (99+ au plus) et ouvre « Notifications »", 1, 0)
    page.add("is_student", "decision", "Étudiant connecté ?", 2, 1)
    page.add("not_student", "fail", "Refus : connexion ou 403", 2, 2)
    page.add("announce", "server", "Annonce d'abord les cours dont la date d'ouverture est passée (sans doublon)", 3, 1)
    page.add("announce_db", "db", "group_courses, notifications", 3, 3)
    page.add("read", "server", "Lit ses seules notifications, les plus récentes d'abord", 4, 1)
    page.add("read_db", "db", "notifications (user_id)", 4, 3)
    page.add("list", "ui", "Liste : titre, message, date ; les non lues sont mises en évidence", 5, 1)
    page.add("mark", "user", "Clique « Marquer comme lue »", 6, 0)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 7, 1)
    page.add("csrf_ko", "fail", "400 : rien n'est modifié", 7, 2)
    page.add("own", "decision", "Notification à lui ?", 8, 1)
    page.add("not_own", "end", "Fin : rien n'est modifié, retour à la liste", 8, 2)
    page.add("update", "server", "Marque la notification comme lue", 9, 1)
    page.add("update_db", "db", "notifications.is_read", 9, 3)
    page.add("back", "ui", "303 : retour à la liste, compteur mis à jour", 10, 1)
    page.add("end", "end", "Fin", 11, 0)
    page.link("start", "bell")
    page.link("bell", "is_student")
    page.link("is_student", "not_student", "Non")
    page.link("is_student", "announce", "Oui")
    page.link("announce", "announce_db", "écrit", style="data")
    page.link("announce", "read")
    page.link("read_db", "read", "lit", style="data")
    page.link("read", "list")
    page.link("list", "mark")
    page.link("mark", "csrf")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "own", "Oui")
    page.link("own", "not_own", "Non")
    page.link("own", "update", "Oui")
    page.link("update", "update_db", "écrit", style="data")
    page.link("update", "back")
    page.link("back", "end")
    page.notes = [
        "Les notifications restent visibles après déconnexion (stockées en base).",
        "La page Notifications est réservée aux étudiants.",
        "Un échec de l'annonce des ouvertures est journalisé et n'empêche pas la page de s'afficher.",
    ]
    return story


STORIES = [lesson_reading, take_quiz, admin_results, certificates, notifications]
