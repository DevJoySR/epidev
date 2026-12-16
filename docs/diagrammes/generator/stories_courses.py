"""Diagrammes des User Stories liées aux cours : import HTML, import de QCM, publication, ouverture, groupes."""

from __future__ import annotations

from story import Story, functional_lanes, technical_lanes


def import_course() -> Story:
    """SCRUM-13 · US04 : importer un cours HTML et ses médias, en brouillon, tout ou rien.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-13",
        story_id="US04",
        slug="import-cours-html",
        title="Importer un cours HTML et ses médias",
        roles="Administrateur, professeur (ses groupes)",
        status="Implémentée",
        status_detail="Implémentée (PR #14) ; import professeur ouvert par SCRUM-37 ; envoi unique (409) après l'audit E2E",
        routes="/admin/cours/import, /professeur/cours/import (GET, POST) ; /medias/cours/<nom> (GET)",
        identification="SCRUM-13 ↔ US04 retrouvé dans l'historique (« SCRUM-13 — US04 : Importer un cours HTML et ses médias »)",
        sources="doc technique §2.2, §6.6 ; services/course_import.py ; course_html.py ; services/course_media.py ; routes/course_import_page.py",
    )

    page = story.page("Vue fonctionnelle", "Routes : /admin/cours/import, /professeur/cours/import · Code : services/course_import.py · Doc technique §6.6")
    functional_lanes(page, "Administrateur ou professeur", "Données (SQLite et disque)")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre « Importer un cours » (admin : Cours & groupes ; professeur : Cours suivis)", 1, 0)
    page.add("allowed", "decision", "Admin, ou professeur ayant au moins un groupe ?", 2, 1)
    page.add("denied", "fail", "Refus : connexion ou 403 ; professeur sans groupe : page sans formulaire", 2, 2)
    page.add("form", "ui", "Formulaire : titre, description, catégorie, groupes autorisés, fichier HTML, médias", 3, 1)
    page.add("fill", "user", "Remplit le formulaire et joint le HTML et ses images PNG / vidéos MP4", 4, 0)
    page.add("html", "io", "HTML : une leçon par <section data-lesson=\"Titre\">", 5, 0)
    page.add("unique", "decision", "Envoi authentique et pas déjà traité ?", 5, 1)
    page.add("unique_ko", "fail", "400 (CSRF) ou 409 (formulaire déjà envoyé) : rien n'est lu", 5, 2)
    page.add("check", "server", "Contrôle tout avant d'écrire : groupes relus en base, HTML (1 Mo, 50 leçons), médias (vrai type, taille, nom, cités dans le HTML)", 6, 1)
    page.add("groups_db", "db", "user_groups, teacher_groups (lecture)", 6, 3)
    page.add("valid", "decision", "Tout est valide ?", 7, 1)
    page.add("invalid", "fail", "Bilan fichier par fichier avec les motifs : rien n'est créé (403 si un groupe n'est pas autorisé)", 7, 2)
    page.add("sanitize", "server", "Assainit le HTML (liste blanche) et découpe les leçons", 8, 1)
    page.add("store", "server", "Enregistre tout ou rien : cours en brouillon, leçons, parcours, médias, groupes", 9, 1)
    page.add("store_db", "db", "courses (is_published = 0), lessons, course_steps, course_assets, group_courses", 9, 3)
    page.add("files", "server", "Range les médias sous un nom aléatoire, hors du dossier public", 10, 1)
    page.add("disk", "db", "Disque : uploads/courses/<id>/", 10, 3)
    page.add("report", "success", "Bilan : cours créé en brouillon, invisible des élèves, sans notification ; aperçu pour l'admin", 11, 1)
    page.add("end", "end", "Fin : un administrateur publiera le cours (US15)", 12, 0)
    page.link("start", "open")
    page.link("open", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "form", "Oui")
    page.link("form", "fill")
    page.link("fill", "html")
    page.link("html", "unique", "envoi")
    page.link("unique", "unique_ko", "Non")
    page.link("unique", "check", "Oui")
    page.link("groups_db", "check", "lit", style="data")
    page.link("check", "valid")
    page.link("valid", "invalid", "Non")
    page.link("valid", "sanitize", "Oui")
    page.link("sanitize", "store")
    page.link("store", "store_db", "écrit", style="data")
    page.link("store", "files")
    page.link("files", "disk", "écrit", style="data")
    page.link("files", "report")
    page.link("report", "end")
    page.notes = [
        "Tout ou rien : au moindre fichier refusé, aucun cours n'est créé.",
        "Formats acceptés : PNG (5 Mo) et MP4 (50 Mo), 20 médias et 200 Mo au plus ; JPG et WebP refusés.",
        "Aucun lien externe (YouTube, image distante) n'est accepté.",
        "Professeur : seulement ses groupes, au moins un ; le cours reste un brouillon publié par l'administrateur.",
    ]

    page = story.page("Flux technique", "POST /admin/cours/import ou /professeur/cours/import · routes/course_import_page.py → services/course_import.py")
    technical_lanes(page, "SQLite et disque")
    page.add("start", "start", "Envoi multipart (champs, html_file, media_files, csrf_token, import_token)", 0, 0, width=250)
    page.add("role", "decision", "Rôle autorisé ? (role_required)", 1, 1)
    page.add("role_ko", "fail", "302 vers /login ou 403", 1, 2)
    page.add("size", "decision", "Requête ≤ 200 Mo ?", 2, 1)
    page.add("size_ko", "fail", "413 : rien n'est lu", 2, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 3, 1)
    page.add("csrf_ko", "fail", "400 : rien n'est lu", 3, 2)
    page.add("teacher", "decision", "Professeur : au moins un groupe ?", 4, 1)
    page.add("teacher_ko", "fail", "403 : aucun import possible", 4, 2)
    page.add("token", "decision", "Jeton d'envoi connu et non consommé ?", 5, 1)
    page.add("token_ko", "fail", "409 : formulaire réaffiché avec un nouveau jeton", 5, 2)
    page.add("validate", "server", "Validation complète, sans écriture", 6, 1, detail="groupes (list_groups / list_groups_by_teacher), parse_course_html, signatures PNG et MP4, noms, HTML ↔ médias, SHA-256")
    page.add("validate_db", "db", "user_groups, teacher_groups (lecture)", 6, 3)
    page.add("valid", "decision", "Aucun refus ?", 7, 1)
    page.add("invalid", "fail", "400 (ou 403 pour un groupe interdit) : bilan détaillé, rien n'est écrit", 7, 2)
    page.add("staging", "server", "Médias écrits dans staging/<aléa>/", 8, 1, detail="noms secrets.token_hex(16), création exclusive")
    page.add("staging_disk", "db", "Disque : UPLOAD_FOLDER/staging/", 8, 3)
    page.add("transaction", "server", "Transaction SQLite", 9, 1, detail="courses/insert_course (is_published = 0), lessons/insert_lesson, steps/insert_course_step, assets/insert_course_asset, courses/insert_group_course")
    page.add("transaction_db", "db", "courses, lessons, course_steps, course_assets, group_courses", 9, 3)
    page.add("move", "server", "Déplacement des médias puis commit", 10, 1, detail="os.rename vers courses/<id>/ ; commit après le dernier déplacement")
    page.add("final_disk", "db", "Disque : UPLOAD_FOLDER/courses/<id>/", 10, 3)
    page.add("stored", "decision", "Écriture réussie ?", 11, 1)
    page.add("rollback", "fail", "500 : transaction annulée, médias déplacés effacés, staging supprimé", 11, 2)
    page.add("report", "ui", "201 : bilan + lien d'aperçu (admin)", 12, 0)
    page.add("end", "end", "Fin", 13, 0)
    page.link("start", "role")
    page.link("role", "role_ko", "Non")
    page.link("role", "size", "Oui")
    page.link("size", "size_ko", "Non")
    page.link("size", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "teacher", "Oui")
    page.link("teacher", "teacher_ko", "Non")
    page.link("teacher", "token", "Oui")
    page.link("token", "token_ko", "Non")
    page.link("token", "validate", "Oui")
    page.link("validate_db", "validate", "lit", style="data")
    page.link("validate", "valid")
    page.link("valid", "invalid", "Non")
    page.link("valid", "staging", "Oui")
    page.link("staging", "staging_disk", "écrit", style="data")
    page.link("staging", "transaction")
    page.link("transaction", "transaction_db", "écrit", style="data")
    page.link("transaction", "move")
    page.link("move", "final_disk", "déplace", style="data")
    page.link("move", "stored")
    page.link("stored", "rollback", "Non")
    page.link("stored", "report", "Oui")
    page.link("report", "end")
    page.notes = [
        "Pour l'administrateur, la question « au moins un groupe ? » est sans objet (réponse Oui).",
        "Le HTML stocké garde les noms d'origine des médias ; les adresses sont calculées à l'affichage.",
        "Limite : un arrêt brutal entre le déplacement et le commit peut laisser des fichiers orphelins, jamais servis.",
    ]

    page = story.page("Cas particuliers : affichage et médias", "GET /medias/cours/<nom> · routes/media.py → services/course_media.py (render_lesson_html, find_media_for_user)")
    technical_lanes(page, "SQLite et disque")
    page.add("start", "start", "Une leçon s'affiche : le navigateur demande /medias/cours/<nom>", 0, 0, width=250)
    page.add("render", "server", "Le HTML de la leçon est assaini une seconde fois", 1, 1, detail="render_lesson_html : chaque nom d'origine devient /medias/cours/<nom aléatoire>")
    page.add("role", "decision", "Connecté avec un des trois rôles ?", 2, 1)
    page.add("role_ko", "fail", "302 vers /login", 2, 2)
    page.add("access", "decision", "Média d'un cours visible pour ce compte ?", 3, 1)
    page.add("access_ko", "fail", "404, comme un média inexistant", 3, 2)
    page.add("access_db", "db", "course_assets + droits (élève : cours ouvert à son groupe ; professeur : ses groupes ; admin : tous)", 3, 3)
    page.add("read", "server", "Lit le fichier sur le disque (jamais dans static/)", 4, 1)
    page.add("disk", "db", "Disque : UPLOAD_FOLDER/courses/<id>/", 4, 3)
    page.add("send", "success", "Envoi avec le type enregistré, nosniff et CSP « default-src 'none'; sandbox » ; lecture par plages pour les vidéos", 5, 1)
    page.add("end", "end", "Fin : image ou vidéo affichée dans la leçon", 6, 0)
    page.link("start", "render")
    page.link("render", "role")
    page.link("role", "role_ko", "Non")
    page.link("role", "access", "Oui")
    page.link("access", "access_ko", "Non")
    page.link("access_db", "access", "lit", style="data")
    page.link("access", "read", "Oui")
    page.link("disk", "read", "lit", style="data")
    page.link("read", "send")
    page.link("send", "end")
    page.notes = [
        "Assainissement maison sur html.parser : script, style, iframe, attributs on…, CSS et liens javascript: retirés.",
        "Une vidéo reçoit toujours controls et ne démarre jamais seule.",
        "Seul le résultat de render_lesson_html est affiché avec |safe.",
    ]
    return story


def import_quiz() -> Story:
    """SCRUM-14 · US06 : importer un QCM JSON dans un cours qu'aucun élève n'a commencé.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-14",
        story_id="US06",
        slug="import-qcm",
        title="Importer un QCM",
        roles="Administrateur",
        status="Implémentée",
        status_detail="Implémentée (PR #15) ; règle du 29/11 (cours jamais commencé) et notifications SCRUM-33",
        routes="/admin/qcm/import (GET, POST) ; /admin/qcm/<id>/apercu (GET)",
        identification="SCRUM-14 ↔ US06 retrouvé dans l'historique (« US06 : Importer un QCM »)",
        sources="doc technique §2.2, §6.6 ; services/quiz_import.py ; services/quiz_preview.py ; queries/qcm",
    )

    page = story.page("Vue fonctionnelle", "Route : /admin/qcm/import · Code : services/quiz_import.py · Format JSON : doc technique §6.6")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre « Leçons et QCM » puis « Importer un QCM »", 1, 0)
    page.add("is_admin", "decision", "Administrateur ?", 2, 1)
    page.add("not_admin", "fail", "Refus : connexion ou 403 (professeur, élève)", 2, 2)
    page.add("form", "ui", "Formulaire : cours (ceux déjà commencés sont désactivés) et fichier JSON", 3, 1)
    page.add("choose", "user", "Choisit le cours et le fichier JSON", 4, 0)
    page.add("json", "io", "QCM JSON : titre, after_lesson, seuil, repassable, questions, réponses, bonnes réponses", 5, 0)
    page.add("csrf", "decision", "Formulaire authentique (jeton CSRF) ?", 5, 1)
    page.add("csrf_ko", "fail", "400 : rien n'est lu", 5, 2)
    page.add("validate", "server", "Valide strictement le JSON : champs connus, types, longueurs, 1 à 100 questions, 2 à 10 réponses", 6, 1)
    page.add("valid", "decision", "Fichier valide ?", 7, 1)
    page.add("invalid", "fail", "400 : toutes les erreurs listées avec leur emplacement (question, champ, élément)", 7, 2)
    page.add("course_ok", "decision", "Titre libre et cours jamais commencé ?", 8, 1)
    page.add("course_ko", "fail", "Refus : titre déjà utilisé ou cours déjà commencé par un élève (400 / 409)", 8, 2)
    page.add("course_db", "db", "quizzes, lesson_completions, attempts (lecture)", 8, 3)
    page.add("place", "server", "Place le QCM dans le parcours : après la leçon indiquée, sinon en dernier (QCM final)", 9, 1)
    page.add("published", "decision", "Cours publié ?", 10, 1)
    page.add("notify", "server", "Prévient les élèves qui voient le cours (quiz_added)", 10, 2)
    page.add("store", "server", "Enregistre tout en une seule transaction : QCM, questions, réponses, parcours, notifications", 11, 1)
    page.add("store_db", "db", "quizzes, questions, options, course_steps, notifications", 11, 3)
    page.add("report", "success", "Bilan : QCM créé (questions, position du bloc, final ou non), sans les bonnes réponses", 12, 1)
    page.add("end", "end", "Fin : aperçu admin avec les bonnes réponses (/admin/qcm/<id>/apercu)", 13, 0)
    page.link("start", "open")
    page.link("open", "is_admin")
    page.link("is_admin", "not_admin", "Non")
    page.link("is_admin", "form", "Oui")
    page.link("form", "choose")
    page.link("choose", "json")
    page.link("json", "csrf", "envoi")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "validate", "Oui")
    page.link("validate", "valid")
    page.link("valid", "invalid", "Non")
    page.link("valid", "course_ok", "Oui")
    page.link("course_db", "course_ok", "lit", style="data")
    page.link("course_ok", "course_ko", "Non")
    page.link("course_ok", "place", "Oui")
    page.link("place", "published")
    page.link("published", "notify", "Oui")
    page.link("published", "store", "Non")
    page.link("notify", "store", style="alt")
    page.link("store", "store_db", "écrit", style="data")
    page.link("store", "report")
    page.link("report", "end")
    page.notes = [
        "Tout ou rien : au moindre problème, aucune question n'est enregistrée.",
        "Un cours est « commencé » dès qu'un élève a terminé une leçon ou tenté un QCM (règle du 29/11).",
        "Pas de remplacement ni de modification d'un QCM existant ; pas d'import par un professeur.",
        "Les bonnes réponses n'apparaissent que dans l'aperçu administrateur.",
    ]

    page = story.page("Flux technique", "POST /admin/qcm/import · routes/admin.py → services/quiz_import.py (_store_quiz) → queries/qcm, steps, notifications")
    technical_lanes(page)
    page.add("start", "start", "POST multipart (course_id, quiz_file, csrf_token)", 0, 0, width=240)
    page.add("is_admin", "decision", "Administrateur ?", 1, 1)
    page.add("not_admin", "fail", "302 vers /login ou 403", 1, 2)
    page.add("size_csrf", "decision", "Taille acceptée et jeton CSRF valide ?", 2, 1)
    page.add("size_csrf_ko", "fail", "413 (taille) ou 400 (CSRF)", 2, 2)
    page.add("parse", "server", "Lecture du JSON", 3, 1, detail="256 Ko, UTF-8, un seul objet ; refus des clés en double, NaN, entiers de plus de 15 chiffres")
    page.add("check", "server", "Validation du contenu", 4, 1, detail="champs connus seulement, types JSON stricts, textes bornés, titres de leçons résolus")
    page.add("ok", "decision", "Aucune erreur ?", 5, 1)
    page.add("ko", "fail", "400 : bilan situé, aucune écriture", 5, 2)
    page.add("insert_quiz", "server", "Début de transaction : insertion conditionnelle du QCM", 6, 1, detail="qcm/insert_quiz_unless_title_used_or_course_started (prend le verrou d'écriture)")
    page.add("quiz_db", "db", "quizzes", 6, 3)
    page.add("inserted", "decision", "1 ligne insérée ?", 7, 1)
    page.add("conflict", "fail", "409 si un élève vient de commencer le cours ; 500 si le titre vient d'être pris : tout est annulé", 7, 2)
    page.add("steps", "server", "Leçons relues dans la transaction, placement du bloc", 8, 1, detail="steps/insert_course_step, ou delete_course_steps_by_course puis réinsertion dans le nouvel ordre")
    page.add("steps_db", "db", "course_steps", 8, 3)
    page.add("questions", "server", "Questions et réponses", 9, 1, detail="qcm/insert_question, qcm/insert_option (un trigger refuse 2 bonnes réponses en choix unique)")
    page.add("questions_db", "db", "questions, options", 9, 3)
    page.add("notify", "server", "Notifications", 10, 1, detail="notifications/insert_quiz_added_notifications_by_course (élèves de student_courses ; brouillon : aucun)")
    page.add("notify_db", "db", "notifications", 10, 3)
    page.add("commit", "decision", "Commit réussi ?", 11, 1)
    page.add("commit_ko", "fail", "500 : tout est annulé (aucun QCM, bloc ou avis partiel)", 11, 2)
    page.add("report", "ui", "201 : bilan sans les bonnes réponses + lien vers l'aperçu", 12, 0)
    page.add("end", "end", "Fin", 13, 0)
    page.link("start", "is_admin")
    page.link("is_admin", "not_admin", "Non")
    page.link("is_admin", "size_csrf", "Oui")
    page.link("size_csrf", "size_csrf_ko", "Non")
    page.link("size_csrf", "parse", "Oui")
    page.link("parse", "check")
    page.link("check", "ok")
    page.link("ok", "ko", "Non")
    page.link("ok", "insert_quiz", "Oui")
    page.link("insert_quiz", "quiz_db", "écrit", style="data")
    page.link("insert_quiz", "inserted")
    page.link("inserted", "conflict", "Non")
    page.link("inserted", "steps", "Oui")
    page.link("steps", "steps_db", "écrit", style="data")
    page.link("steps", "questions")
    page.link("questions", "questions_db", "écrit", style="data")
    page.link("questions", "notify")
    page.link("notify", "notify_db", "écrit", style="data")
    page.link("notify", "commit")
    page.link("commit", "commit_ko", "Non")
    page.link("commit", "report", "Oui")
    page.link("report", "end")
    page.notes = [
        "La 1re écriture prend le verrou de SQLite avant les contrôles : une tentative ou une leçon terminée concurrente est vue.",
        "Testé : 6 imports parallèles gardent un parcours continu ; 2 imports du même titre ne créent qu'un QCM.",
        "Côté élève, seules les requêtes qcm/…_and_user sont utilisées : elles ne renvoient jamais is_correct.",
    ]

    page = story.page("Cas particuliers : règles de placement", "Règles métier de doc technique §6.6 (décisions du 26/11 et du 29/11)")
    page.lane("Règle appliquée par le serveur", "server", 1, 2)
    page.add("start", "start", "Un QCM valide est importé dans un cours", 0, 1)
    page.add("started", "decision", "Un élève a-t-il terminé une leçon ou tenté un QCM du cours ?", 1, 1)
    page.add("started_yes", "fail", "Refus : cours déjà commencé, même s'il est dépublié", 1, 2)
    page.add("title", "decision", "Titre déjà utilisé dans ce cours ?", 2, 1)
    page.add("title_yes", "fail", "Refus : titre unique, aucun QCM n'est remplacé", 2, 2)
    page.add("after", "decision", "Champ after_lesson renseigné ?", 3, 1)
    page.add("after_yes", "server", "Bloc placé juste après cette leçon normale ; les blocs suivants sont renumérotés", 3, 2)
    page.add("last", "server", "Bloc ajouté en dernier : il devient le QCM final du cours", 4, 1)
    page.add("published", "decision", "Cours publié ?", 5, 1)
    page.add("notify", "server", "Notification quiz_added pour chaque élève qui voit le cours", 5, 2)
    page.add("silent", "server", "Brouillon : aucune notification", 6, 1)
    page.add("end", "end", "Fin : QCM enregistré, tout ou rien", 7, 1)
    page.link("start", "started")
    page.link("started", "started_yes", "Oui")
    page.link("started", "title", "Non")
    page.link("title", "title_yes", "Oui")
    page.link("title", "after", "Non")
    page.link("after", "after_yes", "Oui")
    page.link("after", "last", "Non")
    page.link("after_yes", "published", style="alt")
    page.link("last", "published")
    page.link("published", "notify", "Oui")
    page.link("published", "silent", "Non")
    page.link("notify", "end", style="alt")
    page.link("silent", "end")
    page.notes = [
        "after_lesson doit désigner une leçon normale unique du cours (ni spéciale, ni ambiguë).",
        "Un nouveau QCM final change le critère du certificat et le déblocage des leçons spéciales : d'où le refus dans un cours commencé.",
        "Pour enrichir un cours suivi : dupliquer le cours (copie en brouillon, sans élève).",
    ]
    return story


def add_publication_page(story: Story) -> None:
    """Ajoute la page « Publier un cours » (brouillon puis publication) à une story.

    Args:
        story: Story qui reçoit la page (SCRUM-33).

    Returns:
        None
    """
    page = story.page("Publier un cours", "Route : POST /admin/cours/<id>/statut · Code : services/administration.py · Doc technique §6.6")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début : un cours importé est en brouillon", 0, 0, width=220)
    page.add("click", "user", "Dans « Cours & groupes », clique « Publier » (ou « Dépublier »)", 1, 0)
    page.add("allowed", "decision", "Administrateur et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("exists", "decision", "Cours existant ?", 3, 1)
    page.add("missing", "fail", "Message « cours introuvable »", 3, 2)
    page.add("apply", "server", "Applique l'état demandé ; répéter « Publier » ne dépublie jamais", 4, 1)
    page.add("course_db", "db", "courses.is_published", 4, 3)
    page.add("publish", "decision", "Publication ?", 5, 1)
    page.add("unpublish", "end", "Fin : cours masqué aux élèves ; notifications déjà reçues gardées", 5, 2)
    page.add("announce", "server", "Annonce le cours aux groupes déjà ouverts (date vide ou passée), une fois par élève", 6, 1)
    page.add("notif_db", "db", "notifications new_course (index unique), group_courses", 6, 3)
    page.add("done", "success", "Message « Cours publié » ; les groupes à date future seront prévenus à l'ouverture (SCRUM-31)", 7, 1)
    page.add("end", "end", "Fin : les élèves des groupes ouverts voient le cours", 8, 0)
    page.link("start", "click")
    page.link("click", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "exists", "Oui")
    page.link("exists", "missing", "Non")
    page.link("exists", "apply", "Oui")
    page.link("apply", "course_db", "écrit", style="data")
    page.link("apply", "publish")
    page.link("publish", "unpublish", "Non")
    page.link("publish", "announce", "Oui")
    page.link("announce", "notif_db", "écrit", style="data")
    page.link("announce", "done")
    page.link("done", "end")
    page.notes = [
        "Un cours importé (SCRUM-13) est toujours un brouillon, invisible des élèves.",
        "Seul l'administrateur publie : le professeur ne le peut pas.",
        "Publication et notifications sont dans la même transaction : si l'avis échoue, la publication est annulée.",
        "Dépublier puis republier ne renvoie pas de 2e notification.",
    ]


def special_lessons() -> Story:
    """SCRUM-23 : leçons de rattrapage et bonus déclarées à l'import, débloquées par le score.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-23",
        story_id="US10",
        slug="etape-echouee-rattrapage-bonus",
        title="Gérer une étape échouée (nouvelle tentative, rattrapage, bonus)",
        roles="Étudiant ; administrateur ou professeur (import des leçons spéciales)",
        status="Partielle",
        status_detail="Statut Échoué conservé, nouvelle tentative si repassable, blocage sinon, leçon de rattrapage après le QCM final (PR #26). Écart Jira : aucun message explicatif après un échec ; révision seulement pour le QCM final",
        routes="/admin/cours/import, /professeur/cours/import ; /cours/<id>, /lecons/<id>",
        identification="SCRUM-23 ↔ US10 « Gérer une étape échouée » (Jira, 29/11)",
        sources="doc technique §6.2, §6.3, §6.6 ; services/course_import.py ; course_html.py ; vue student_special_lessons",
    )

    page = story.page("Étape échouée", "Routes : /qcm/<id>, /qcm/tentatives/<id> · vues student_quiz_results, student_course_steps · Code : services/quiz_attempts.py")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début : l'élève soumet un QCM", 0, 0)
    page.add("score", "server", "Score calculé en SQL et comparé au seuil, figés à la soumission", 1, 1)
    page.add("attempts_db", "db", "attempts (score, réussite, seuil)", 1, 3)
    page.add("passed", "decision", "Score ≥ seuil ?", 2, 1)
    page.add("ok", "end", "Fin : étape validée, la suivante s'ouvre", 2, 2)
    page.add("failed", "ui", "Résultat « Échoué », score, seuil et correction ; aucun message explicatif dédié", 3, 1)
    page.add("status", "server", "Statut « Échoué » conservé ; l'étape suivante reste verrouillée ; la progression ne bouge pas", 4, 1)
    page.add("final", "decision", "QCM final, avec une leçon de rattrapage dont le seuil n'est pas atteint ?", 5, 1)
    page.add("remedial", "success", "Leçon de rattrapage débloquée (page 3)", 5, 2)
    page.add("retake", "decision", "QCM repassable ?", 6, 1)
    page.add("blocked", "fail", "Bloqué : plus de tentative, l'étape reste échouée", 6, 2)
    page.add("again", "user", "Révise puis repasse le QCM : la meilleure note est retenue", 7, 0)
    page.add("end", "end", "Fin : nouvelle tentative", 8, 0)
    page.link("start", "score")
    page.link("score", "attempts_db", "écrit", style="data")
    page.link("score", "passed")
    page.link("passed", "ok", "Oui")
    page.link("passed", "failed", "Non")
    page.link("failed", "status")
    page.link("status", "final")
    page.link("final", "remedial", "Oui")
    page.link("final", "retake", "Non")
    page.link("remedial", "retake", style="alt")
    page.link("retake", "blocked", "Non")
    page.link("retake", "again", "Oui")
    page.link("again", "end")
    page.notes = [
        "Écart Jira (US10) : pas de message expliquant quoi réviser après un échec ; la page affiche seulement « Échoué », le score et le seuil.",
        "Le rattrapage se débloque selon le meilleur score au QCM final, que celui-ci soit repassable ou non.",
        "Un QCM non repassable échoué bloque définitivement la suite du cours : aucune action de l'administrateur ne le débloque.",
        "Un QCM réussi le reste, même après un échec ultérieur.",
    ]

    page = story.page("Déclaration à l'import", "Attributs data-kind et data-unlock-threshold d'une <section> (doc technique §6.6)")
    functional_lanes(page, "Administrateur ou professeur")
    page.add("start", "start", "Début", 0, 0)
    page.add("html", "io", "<section data-lesson=\"Révisions\" data-kind=\"remedial\" data-unlock-threshold=\"50\">", 1, 0, width=260)
    page.add("import", "user", "Importe le cours (parcours SCRUM-13)", 2, 0)
    page.add("kind_ok", "decision", "data-kind et seuil (entier 0 à 100) cohérents ?", 3, 1)
    page.add("kind_ko", "fail", "Fichier refusé, avec le titre de la leçon en cause", 3, 2)
    page.add("count_ok", "decision", "Au plus 1 rattrapage, 1 bonus, et au moins 1 leçon normale ?", 4, 1)
    page.add("count_ko", "fail", "Fichier refusé : rien n'est créé", 4, 2)
    page.add("split", "server", "Leçons normales → blocs du parcours ; leçons spéciales enregistrées hors parcours avec leur type et leur seuil", 5, 1)
    page.add("lessons_db", "db", "lessons (kind, unlock_threshold), course_steps", 5, 3)
    page.add("end", "end", "Fin : cours en brouillon avec ses leçons spéciales", 6, 0)
    page.link("start", "html")
    page.link("html", "import")
    page.link("import", "kind_ok")
    page.link("kind_ok", "kind_ko", "Non")
    page.link("kind_ok", "count_ok", "Oui")
    page.link("count_ok", "count_ko", "Non")
    page.link("count_ok", "split", "Oui")
    page.link("split", "lessons_db", "écrit", style="data")
    page.link("split", "end")
    page.notes = [
        "data-kind vaut remedial (rattrapage) ou bonus ; le seuil est obligatoire avec data-kind et interdit sans.",
        "Un QCM importé sans after_lesson se place après la dernière leçon normale.",
    ]

    page = story.page("Déblocage pour l'élève", "Vue SQL student_special_lessons · pages /cours/<id> et /lecons/<id> (doc technique §6.3)")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("submit", "user", "Soumet le QCM final du cours (dernier bloc)", 1, 0)
    page.add("best", "server", "Lit son meilleur score soumis au QCM final", 2, 1)
    page.add("best_db", "db", "attempts (vue student_special_lessons)", 2, 3)
    page.add("has_attempt", "decision", "Au moins une tentative soumise ?", 3, 1)
    page.add("hidden", "end", "Fin : rattrapage et bonus restent cachés (404 en accès direct)", 3, 2)
    page.add("remedial", "decision", "Meilleur score < seuil du rattrapage ?", 4, 1)
    page.add("remedial_yes", "success", "Rattrapage débloqué", 4, 2)
    page.add("bonus", "decision", "Meilleur score ≥ seuil du bonus ?", 5, 1)
    page.add("bonus_yes", "success", "Bonus débloqué", 5, 2)
    page.add("show", "ui", "Page du cours : leçons spéciales débloquées listées après le QCM final (Débloquée ou Terminée)", 6, 1)
    page.add("read", "user", "Lit et termine la leçon spéciale comme une autre leçon", 7, 0)
    page.add("end", "end", "Fin : la leçon terminée reste visible ; elle ne compte pas dans la progression", 8, 0)
    page.link("start", "submit")
    page.link("submit", "best")
    page.link("best_db", "best", "lit", style="data")
    page.link("best", "has_attempt")
    page.link("has_attempt", "hidden", "Non")
    page.link("has_attempt", "remedial", "Oui")
    page.link("remedial", "remedial_yes", "Oui")
    page.link("remedial", "bonus", "Non")
    page.link("remedial_yes", "bonus", style="alt")
    page.link("bonus", "bonus_yes", "Oui")
    page.link("bonus", "show", "Non")
    page.link("bonus_yes", "show", style="alt")
    page.link("show", "read")
    page.link("read", "end")
    page.notes = [
        "Exemple : rattrapage à 50 et bonus à 100 → score 40 % : rattrapage ; score 100 % : bonus.",
        "Le score retenu est le meilleur score soumis, recalculé à chaque affichage (rien n'est stocké en plus).",
    ]
    return story


def course_opening() -> Story:
    """SCRUM-31 : planifier l'ouverture d'un cours pour chaque groupe.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-31",
        story_id="US07",
        slug="ouverture-cours-par-groupe",
        title="Programmer la disponibilité (réalisé : ouverture d'un cours par groupe)",
        roles="Administrateur ; étudiant (visibilité)",
        status="Partielle (écart Jira)",
        status_detail="Jira demande la disponibilité d'une leçon ; le code programme l'ouverture d'un cours entier, par groupe (date et heure, contrôle avant accès, état affiché à l'admin). Aucune date par leçon",
        routes="/admin/groupes/associer-cours, /admin/groupes/horaire-cours (POST) ; flask announce-openings",
        identification="SCRUM-31 ↔ US07 « Programmer la disponibilité d'une leçon » (Jira, 29/11)",
        sources="doc technique §6.3, §6.8 ; services/administration.py ; backend/opening_dates.py",
    )

    page = story.page("Vue fonctionnelle", "Routes : /admin/groupes/associer-cours, /admin/groupes/horaire-cours · Code : services/administration.py, opening_dates.py")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("choose", "user", "Dans « Cours & groupes », associe un cours à un groupe ou change sa date d'ouverture (heure de Paris)", 1, 0)
    page.add("valid", "decision", "Admin, jeton CSRF et données valides ?", 2, 1)
    page.add("invalid", "fail", "Message d'erreur : date hors 2000–2100, groupe ou cours inconnu, association en double", 2, 2)
    page.add("store", "server", "Convertit la date en UTC et l'enregistre (vide = ouverture immédiate, « Ouvrir maintenant »)", 3, 1)
    page.add("store_db", "db", "group_courses.available_at", 3, 3)
    page.add("published", "decision", "Cours publié ?", 4, 1)
    page.add("draft", "end", "Fin : rien n'est annoncé tant que le cours est un brouillon", 4, 2)
    page.add("future", "decision", "Date dans le futur ?", 5, 1)
    page.add("schedule", "server", "Prévient les élèves du groupe : « Le cours X ouvrira le … » (schedule_change)", 5, 2)
    page.add("wait", "server", "À la date : annonce déclenchée par flask announce-openings ou par la prochaine page élève", 6, 2)
    page.add("announce", "server", "Annonce le nouveau cours aux élèves du groupe (new_course), une seule fois", 6, 1)
    page.add("notif_db", "db", "notifications, group_courses (ouverture annoncée)", 6, 3)
    page.add("visible", "success", "Le cours apparaît dans « Mes cours » des élèves du groupe", 7, 1)
    page.add("end", "end", "Fin", 8, 0)
    page.link("start", "choose")
    page.link("choose", "valid")
    page.link("valid", "invalid", "Non")
    page.link("valid", "store", "Oui")
    page.link("store", "store_db", "écrit", style="data")
    page.link("store", "published")
    page.link("published", "draft", "Non")
    page.link("published", "future", "Oui")
    page.link("future", "schedule", "Oui")
    page.link("schedule", "wait", style="alt")
    page.link("wait", "announce", "à la date", style="alt")
    page.link("future", "announce", "Non")
    page.link("announce", "notif_db", "écrit", style="data")
    page.link("announce", "visible")
    page.link("visible", "end")
    page.notes = [
        "Écart Jira (US07) : la programmation porte sur un cours entier, pour un groupe, et non sur une leçon.",
        "Une date par groupe : le groupe A peut avoir le cours à 10 h et le groupe B à 14 h.",
        "Avant la date, le cours est invisible pour l'élève (404 en accès direct).",
        "Aucun ordonnanceur intégré : sans tâche planifiée, l'annonce arrive au premier affichage d'une page élève.",
        "Annonce idempotente : jamais deux notifications new_course pour le même élève et le même cours.",
    ]
    return story


def group_management() -> Story:
    """SCRUM-10 · US02 : changer le groupe d'un élève, retirer un cours d'un groupe.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-10",
        story_id="US02",
        slug="gestion-acces-groupes",
        title="Gérer l'accès par groupe (changer un élève de groupe, retirer un cours)",
        roles="Administrateur",
        status="Implémentée",
        status_detail="Implémentée (PR #25) ; suppression d'un groupe sécurisée par l'audit du 29/11 (A02)",
        routes="/admin/utilisateurs/changer-groupe, /admin/groupes/retirer-cours, /admin/groupes/<id>/supprimer (POST)",
        identification="SCRUM-10 ↔ US02 donné par la consigne (nom de fichier) ; non vérifié dans Jira",
        sources="services/administration.py ; routes/admin.py ; tests/backend/routes/test_admin_group_management.py ; doc technique §2.2",
    )

    page = story.page("Changer le groupe d'un élève", "Route : POST /admin/utilisateurs/changer-groupe · Code : administration.change_student_group")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("choose", "user", "Dans « Utilisateurs », choisit un nouveau groupe pour un élève", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("form_ok", "decision", "Identifiants bien formés ?", 3, 1)
    page.add("form_ko", "fail", "Message « formulaire invalide »", 3, 2)
    page.add("exists", "decision", "Élève (niveau 0) et groupe existants ?", 4, 1)
    page.add("missing", "fail", "Message « élève ou groupe introuvable »", 4, 2)
    page.add("read_db", "db", "users, user_groups (lecture)", 4, 3)
    page.add("same", "decision", "Déjà dans ce groupe ?", 5, 1)
    page.add("unchanged", "end", "Fin : message « déjà dans ce groupe », rien n'est écrit", 5, 2)
    page.add("update", "server", "Met à jour son groupe", 6, 1)
    page.add("update_db", "db", "users.group_id", 6, 3)
    page.add("done", "success", "Message de succès : il voit désormais les cours de son nouveau groupe", 7, 1)
    page.add("end", "end", "Fin : tentatives, progression et notes conservées", 8, 0)
    page.link("start", "choose")
    page.link("choose", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "form_ok", "Oui")
    page.link("form_ok", "form_ko", "Non")
    page.link("form_ok", "exists", "Oui")
    page.link("read_db", "exists", "lit", style="data")
    page.link("exists", "missing", "Non")
    page.link("exists", "same", "Oui")
    page.link("same", "unchanged", "Oui")
    page.link("same", "update", "Non")
    page.link("update", "update_db", "écrit", style="data")
    page.link("update", "done")
    page.link("done", "end")
    page.notes = [
        "Un élève appartient à un seul groupe ; un professeur n'a pas de groupe propre (attribution : ROLE-01).",
        "L'élève est désigné par son identifiant public, jamais par son id interne.",
    ]

    page = story.page("Retirer un cours d'un groupe", "Route : POST /admin/groupes/retirer-cours · Code : administration.remove_course_from_group")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("choose", "user", "Dans « Cours & groupes », clique « Retirer » sur une association cours ↔ groupe", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("form_ok", "decision", "Identifiants valides ?", 3, 1)
    page.add("form_ko", "fail", "Message « formulaire invalide »", 3, 2)
    page.add("delete", "server", "Supprime seulement l'association (courses/delete_group_course)", 4, 1)
    page.add("delete_db", "db", "group_courses", 4, 3)
    page.add("found", "decision", "Association trouvée ?", 5, 1)
    page.add("not_found", "fail", "Message « association introuvable »", 5, 2)
    page.add("done", "success", "Les élèves du groupe n'ont plus accès au cours (404)", 6, 1)
    page.add("end", "end", "Fin : leurs validations, tentatives et notes restent en base", 7, 0)
    page.link("start", "choose")
    page.link("choose", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "form_ok", "Oui")
    page.link("form_ok", "form_ko", "Non")
    page.link("form_ok", "delete", "Oui")
    page.link("delete", "delete_db", "supprime", style="data")
    page.link("delete", "found")
    page.link("found", "not_found", "Non")
    page.link("found", "done", "Oui")
    page.link("done", "end")
    page.notes = [
        "Réassocier le cours plus tard rend l'accès, sans nouvelle notification « nouveau cours » pour un élève déjà prévenu.",
    ]

    page = story.page("Cas particulier : supprimer un groupe", "Route : POST /admin/groupes/<id>/supprimer · règle A02 de l'audit du 29/11 (hors périmètre initial de SCRUM-10)")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("click", "user", "Dans « Cours & groupes », clique « Supprimer » sur un groupe", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("lock", "server", "Prend le verrou d'écriture : retire ses professeurs seulement si le groupe n'a aucun élève", 3, 1)
    page.add("lock_db", "db", "teacher_groups", 3, 3)
    page.add("exists", "decision", "Groupe existant ?", 4, 1)
    page.add("missing", "fail", "Message « groupe introuvable »", 4, 2)
    page.add("students", "decision", "Au moins un élève dans le groupe ?", 5, 1)
    page.add("not_empty", "fail", "Refus : « N élève(s) à changer de groupe d'abord », rien n'est modifié", 5, 2)
    page.add("delete", "server", "Retire ses cours puis supprime le groupe, dans la même transaction", 6, 1)
    page.add("delete_db", "db", "group_courses, user_groups", 6, 3)
    page.add("done", "success", "Message « groupe supprimé »", 7, 1)
    page.add("end", "end", "Fin : aucun élève n'a été détaché", 8, 0)
    page.link("start", "click")
    page.link("click", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "lock", "Oui")
    page.link("lock", "lock_db", "écrit", style="data")
    page.link("lock", "exists")
    page.link("exists", "missing", "Non")
    page.link("exists", "students", "Oui")
    page.link("students", "not_empty", "Oui")
    page.link("students", "delete", "Non")
    page.link("delete", "delete_db", "supprime", style="data")
    page.link("delete", "done")
    page.link("done", "end")
    page.notes = [
        "Le nombre d'élèves est relu sous le verrou : un changement de groupe concurrent ne contourne pas le contrôle.",
        "Pour vider un groupe : changer d'abord ses élèves de groupe (page 1).",
    ]
    return story


STORIES = [import_course, import_quiz, special_lessons, course_opening, group_management]
