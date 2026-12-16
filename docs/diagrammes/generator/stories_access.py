"""Diagrammes des User Stories de permissions (ROLE-01 à ROLE-04) et de l'archivage des tickets (US27)."""

from __future__ import annotations

from story import Story, functional_lanes


def access_control() -> Story:
    """SCRUM-39 · ROLE-04 : contrôle d'accès central, exécuté avant chaque vue.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-39",
        story_id="ROLE-04",
        slug="controle-acces",
        title="Mettre en place le contrôle des accès",
        roles="Visiteur, étudiant, professeur, administrateur",
        status="Implémentée",
        status_detail="Implémentée (PR #11) ; balayage E2E de 616 requêtes sans erreur (audit du 29/11) ; audit DevSecOps du 15/12 (hors Jira) : aucune faille d'autorisation trouvée, en-têtes et cache des pages privées ajoutés",
        routes="Toutes les routes : before_request (classement) puis @role_required",
        identification="« SCRUM-39 — ROLE-04 — Mettre en place le contrôle des accès » (prompt du ticket) ; story de permissions, pas une US numérotée",
        sources="doc technique §2.2, §6.4, §6.7, §9 ; backend/security.py ; services/users.py (find_session_user) ; tests/backend/routes/test_routes.py (ACCESS_RULES) ; tests/backend/routes/test_access_boundaries.py",
    )

    page = story.page("Vue fonctionnelle", "Code : backend/security.py (PUBLIC_ENDPOINTS, role_required, FIRST_PASSWORD_ENDPOINTS) · Doc technique §6.4")
    functional_lanes(page, "Visiteur ou utilisateur")
    page.add("start", "start", "Début : une page est demandée", 0, 0)
    page.add("public", "decision", "Page publique ? (connexion, mot de passe oublié, informations…)", 1, 1)
    page.add("public_yes", "end", "Fin : page affichée sans contrôle de rôle", 1, 2)
    page.add("protected", "decision", "Vue protégée par @role_required ?", 2, 1)
    page.add("unclassified", "fail", "403 : une route oubliée n'est jamais ouverte", 2, 2)
    page.add("reload", "server", "Relit en base le compte de la session : niveau, premier mot de passe, empreinte du mot de passe", 3, 1)
    page.add("users_db", "db", "users", 3, 3)
    page.add("session", "decision", "Session valide ? (compte existant, mot de passe inchangé)", 4, 1)
    page.add("session_ko", "fail", "Session vidée, redirection vers /login", 4, 2)
    page.add("first", "decision", "Premier mot de passe à choisir ?", 5, 1)
    page.add("first_yes", "fail", "Redirection vers /premier-mot-de-passe (seule la déconnexion reste ouverte)", 5, 2)
    page.add("level", "decision", "Niveau autorisé pour cette page ?", 6, 1)
    page.add("level_ko", "fail", "403 : page « Accès refusé » avec un lien vers son tableau de bord", 6, 2)
    page.add("view", "success", "La vue s'exécute : aucune lecture ni écriture n'a eu lieu avant ce point", 7, 1)
    page.add("headers", "server", "Réponse : Cache-Control no-store sur une page privée, nosniff, Referrer-Policy, interdiction d'affichage dans un cadre", 8, 1)
    page.add("end", "end", "Fin : page de son espace affichée", 9, 0)
    page.link("start", "public")
    page.link("public", "public_yes", "Oui")
    page.link("public", "protected", "Non")
    page.link("protected", "unclassified", "Non")
    page.link("protected", "reload", "Oui")
    page.link("users_db", "reload", "lit", style="data")
    page.link("reload", "session")
    page.link("session", "session_ko", "Non")
    page.link("session", "first", "Oui")
    page.link("first", "first_yes", "Oui")
    page.link("first", "level", "Non")
    page.link("level", "level_ko", "Non")
    page.link("level", "view", "Oui")
    page.link("view", "headers")
    page.link("headers", "end")
    page.notes = [
        "Niveaux : 0 étudiant, 1 professeur, 2 administrateur ; chaque espace n'est ouvert qu'à son rôle, administrateur compris.",
        "Le niveau n'est jamais lu dans le cookie : un compte rétrogradé l'est dès la requête suivante.",
        "Masquer un lien ne suffit jamais : le serveur refuse l'adresse tapée à la main.",
        "Chaque route est classée dans ACCESS_RULES et testée pour les 4 profils.",
        "Un élève ne lit que ses résultats, certificats et tickets (404 pour ceux d'un autre, même du même groupe) ; un professeur que ses groupes : test_access_boundaries.py, six comptes fictifs.",
        "Tout corps de requête est limité à 128 Kio (413) ; les vues d'envoi de fichier relèvent leur propre limite avant de lire le formulaire.",
    ]
    return story


def admin_permissions() -> Story:
    """SCRUM-36 · ROLE-01 : permissions de l'administrateur et ses mutations protégées.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-36",
        story_id="ROLE-01",
        slug="permissions-administrateur",
        title="Définir les permissions de l'administrateur",
        roles="Administrateur",
        status="Implémentée",
        status_detail="Implémentée (PR #17) : CSRF sur toutes les mutations, messages par flash, attribution des groupes des professeurs",
        routes="Routes /admin/… (matrice : doc technique §6.4)",
        identification="« ROLE-01 — Définir les permissions de l'administrateur » (historique) ; story de permissions, pas une US numérotée",
        sources="doc technique §2.2, §6.4, §6.7 ; routes/admin.py ; services/administration.py ; security.py (csrf_protected)",
    )

    page = story.page("Modèle commun d'une action administrateur", "Toute route POST /admin/… : @role_required(ADMIN) puis @csrf_protected, service administration.py, message flash")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("submit", "user", "Envoie un formulaire d'administration (publier, créer un groupe, répondre à un ticket…)", 1, 0)
    page.add("is_admin", "decision", "Administrateur ? (niveau relu en base)", 2, 1)
    page.add("not_admin", "fail", "403 (professeur, élève) ou /login, avant toute lecture ou écriture", 2, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 3, 1)
    page.add("csrf_ko", "fail", "400 : rien n'est écrit", 3, 2)
    page.add("fields", "decision", "Identifiants et champs valides ? (18 chiffres au plus, public_id, longueurs)", 4, 1)
    page.add("fields_ko", "fail", "Message flash d'erreur, retour à la page", 4, 2)
    page.add("service", "server", "Service administration.py : une transaction, requêtes de queries/", 5, 1)
    page.add("service_db", "db", "tables concernées", 5, 3)
    page.add("stored", "decision", "Écriture acceptée par la base ?", 6, 1)
    page.add("stored_ko", "fail", "Message « enregistrement impossible », transaction annulée", 6, 2)
    page.add("done", "success", "Message flash de résultat (jamais dans l'adresse) et redirection", 7, 1)
    page.add("end", "end", "Fin", 8, 0)
    page.link("start", "submit")
    page.link("submit", "is_admin")
    page.link("is_admin", "not_admin", "Non")
    page.link("is_admin", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "fields", "Oui")
    page.link("fields", "fields_ko", "Non")
    page.link("fields", "service", "Oui")
    page.link("service", "service_db", "écrit", style="data")
    page.link("service", "stored")
    page.link("stored", "stored_ko", "Non")
    page.link("stored", "done", "Oui")
    page.link("done", "end")
    page.notes = [
        "L'administrateur gère comptes, groupes, cours, QCM, résultats et tickets, sans limite de groupe.",
        "Il ne passe pas les QCM et n'ouvre pas les espaces élève et professeur (403).",
        "Non fourni : modifier ou supprimer un compte, modifier un QCM, rouvrir un ticket.",
        "Tickets : réponse dans SCRUM-29 (US26), résolution, archivage et restauration dans SCRUM-30 (US27).",
    ]

    page = story.page("Attribuer un groupe à un professeur", "Routes : POST /admin/groupes/attribuer-professeur, /admin/groupes/retirer-professeur · Code : administration.assign_teacher_to_group")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("choose", "user", "Dans « Cours & groupes », choisit un professeur et un groupe", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("exists", "decision", "Professeur (niveau 1, désigné par son public_id) et groupe existants ?", 3, 1)
    page.add("missing", "fail", "Message « professeur ou groupe introuvable »", 3, 2)
    page.add("read_db", "db", "users, user_groups (lecture)", 3, 3)
    page.add("duplicate", "decision", "Déjà attribué ?", 4, 1)
    page.add("duplicate_yes", "fail", "Message « groupe déjà attribué »", 4, 2)
    page.add("assign", "server", "Enregistre l'attribution", 5, 1)
    page.add("assign_db", "db", "teacher_groups", 5, 3)
    page.add("done", "success", "Le professeur voit ce groupe, ses élèves, ses cours et leurs résultats", 6, 1)
    page.add("end", "end", "Fin (le retrait suit les mêmes contrôles)", 7, 0)
    page.link("start", "choose")
    page.link("choose", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "exists", "Oui")
    page.link("read_db", "exists", "lit", style="data")
    page.link("exists", "missing", "Non")
    page.link("exists", "duplicate", "Oui")
    page.link("duplicate", "duplicate_yes", "Oui")
    page.link("duplicate", "assign", "Non")
    page.link("assign", "assign_db", "écrit", style="data")
    page.link("assign", "done")
    page.link("done", "end")
    page.notes = [
        "Seul l'administrateur attribue ou retire un groupe : le professeur ne peut pas se l'attribuer.",
        "Décision confirmée par l'équipe le 27/11.",
    ]

    return story


def teacher_permissions() -> Story:
    """SCRUM-37 · ROLE-02 : le professeur ne voit que ses groupes et importe pour eux.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-37",
        story_id="ROLE-02",
        slug="permissions-professeur",
        title="Définir et tester les permissions du professeur",
        roles="Professeur",
        status="Implémentée",
        status_detail="Implémentée (PR #18) ; pages professeur sur les données de ses seuls groupes, import de cours en brouillon, tickets",
        routes="/professeur/… (tableau de bord, groupes, étudiants, cours, résultats, cours/import, assistance)",
        identification="« ROLE-02 — Définir et tester les permissions du professeur » (historique) ; story de permissions, pas une US numérotée",
        sources="doc technique §2.2, §5.4, §6.4 ; routes/teacher.py ; services/teacher_space.py ; routes/course_import_page.py",
    )

    page = story.page("Consulter ses groupes et ses élèves", "Routes : /professeur/tableau-de-bord, /groupes, /etudiants, /cours, /resultats · Code : services/teacher_space.py")
    functional_lanes(page, "Professeur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre une page de son espace (tableau de bord, groupes, élèves, cours, résultats)", 1, 0)
    page.add("is_teacher", "decision", "Professeur (niveau 1) ?", 2, 1)
    page.add("not_teacher", "fail", "403 (élève, administrateur) ou /login", 2, 2)
    page.add("identity", "server", "Son identifiant vient du compte relu en base, jamais d'un paramètre", 3, 1)
    page.add("filter", "decision", "Filtre ?groupe= fourni ?", 4, 1)
    page.add("own_group", "decision", "Un de ses groupes ?", 5, 1)
    page.add("not_own", "fail", "404 : groupe d'un autre professeur ou inconnu", 5, 2)
    page.add("read", "server", "Requêtes jointes à teacher_groups : ses groupes, leurs élèves (sans e-mail), cours et résultats", 6, 1)
    page.add("read_db", "db", "teacher_groups, users, group_courses, résultats", 6, 3)
    page.add("page", "ui", "Page affichée (état vide s'il n'a aucun groupe)", 7, 1)
    page.add("end", "end", "Fin", 8, 0)
    page.link("start", "open")
    page.link("open", "is_teacher")
    page.link("is_teacher", "not_teacher", "Non")
    page.link("is_teacher", "identity", "Oui")
    page.link("identity", "filter")
    page.link("filter", "own_group", "Oui")
    page.link("filter", "read", "Non")
    page.link("own_group", "not_own", "Non")
    page.link("own_group", "read", "Oui")
    page.link("read_db", "read", "lit", style="data")
    page.link("read", "page")
    page.link("page", "end")
    page.notes = [
        "Interdit au professeur : tout /admin/…, l'espace élève et le passage des QCM (403).",
        "Les brouillons attribués à ses groupes sont visibles (décision du 27/11, sans règle de propriété).",
        "Assistance : il crée ses tickets et lit les réponses de l'admin, sans répondre ni résoudre (SCRUM-28, US25).",
    ]

    page = story.page("Importer un cours pour ses groupes", "Route : /professeur/cours/import · page et service communs avec SCRUM-13 (routes/course_import_page.py, services/course_import.py)")
    functional_lanes(page, "Professeur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Dans « Cours suivis », clique « Importer un cours »", 1, 0)
    page.add("has_group", "decision", "A-t-il au moins un groupe attribué ?", 2, 1)
    page.add("no_group", "fail", "Page sans formulaire ; un envoi forcé répond 403", 2, 2)
    page.add("form", "ui", "Formulaire de SCRUM-13 avec ses seuls groupes (au moins un obligatoire)", 3, 1)
    page.add("send", "user", "Envoie le HTML, les médias et les groupes choisis", 4, 0)
    page.add("guards", "decision", "Taille, jeton CSRF et jeton d'envoi valides ?", 5, 1)
    page.add("guards_ko", "fail", "413, 400 ou 409 : rien n'est lu", 5, 2)
    page.add("groups", "decision", "Tous les groupes cochés sont à lui ? (relus en base)", 6, 1)
    page.add("groups_ko", "fail", "403 : tout l'import est refusé, même pour un seul groupe ajouté à la main", 6, 2)
    page.add("groups_db", "db", "teacher_groups (lecture)", 6, 3)
    page.add("store", "server", "Validation et écriture tout ou rien, identiques à SCRUM-13", 7, 1)
    page.add("store_db", "db", "courses (brouillon), lessons, course_steps, course_assets, group_courses", 7, 3)
    page.add("done", "success", "Cours créé en brouillon pour ses groupes, sans notification", 8, 1)
    page.add("end", "end", "Fin : seul un administrateur peut le publier (US15)", 9, 0)
    page.link("start", "open")
    page.link("open", "has_group")
    page.link("has_group", "no_group", "Non")
    page.link("has_group", "form", "Oui")
    page.link("form", "send")
    page.link("send", "guards")
    page.link("guards", "guards_ko", "Non")
    page.link("guards", "groups", "Oui")
    page.link("groups_db", "groups", "lit", style="data")
    page.link("groups", "groups_ko", "Non")
    page.link("groups", "store", "Oui")
    page.link("store", "store_db", "écrit", style="data")
    page.link("store", "done")
    page.link("done", "end")
    page.notes = [
        "Le professeur ne peut ni modifier, ni prévisualiser, ni publier le cours importé.",
        "Médias : il ne lit que ceux des cours de ses groupes (/medias/cours/<nom>).",
    ]
    return story


def student_permissions() -> Story:
    """SCRUM-38 · ROLE-03 : l'élève n'accède qu'à ses données ; assistance sécurisée.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-38",
        story_id="ROLE-03",
        slug="permissions-etudiant",
        title="Définir et tester les permissions de l'étudiant",
        roles="Étudiant",
        status="Implémentée",
        status_detail="Implémentée (PR #19) : contrôles dans le SQL ; l'assistance est détaillée dans SCRUM-28",
        routes="Routes de l'espace élève ; /assistance (GET, POST) ; /assistance/<id> (GET)",
        identification="« ROLE-03 — Définir et tester les permissions de l'étudiant » (historique) ; story de permissions, pas une US numérotée",
        sources="doc technique §2.2, §5.2, §6.4 ; routes/student.py ; routes/support_page.py ; services/support_tickets.py",
    )

    page = story.page("Accès de l'élève à ses données", "Vues student_courses, student_course_steps ; requêtes …_and_user (doc technique §6.4, §6.7)")
    functional_lanes(page, "Étudiant")
    page.add("start", "start", "Début", 0, 0)
    page.add("ask", "user", "Demande une ressource : cours, leçon, QCM, tentative, ticket, certificat, média", 1, 0)
    page.add("is_student", "decision", "Étudiant (niveau 0) ?", 2, 1)
    page.add("not_student", "fail", "403 (professeur, administrateur) ou /login", 2, 2)
    page.add("identity", "server", "Identifiant = compte relu en base ; un user_id ajouté à l'adresse ou au formulaire est ignoré", 3, 1)
    page.add("query", "server", "Requête « _and_user » : accès ou propriété vérifiés dans le SQL", 4, 1)
    page.add("query_db", "db", "vues student_courses, student_course_steps ; requêtes …_and_user", 4, 3)
    page.add("own", "decision", "Ressource à lui et ouverte ?", 5, 1)
    page.add("not_own", "fail", "404 : même réponse qu'une ressource inexistante", 5, 2)
    page.add("show", "success", "Ressource affichée (les bonnes réponses d'un QCM jamais avant la soumission)", 6, 1)
    page.add("end", "end", "Fin", 7, 0)
    page.link("start", "ask")
    page.link("ask", "is_student")
    page.link("is_student", "not_student", "Non")
    page.link("is_student", "identity", "Oui")
    page.link("identity", "query")
    page.link("query_db", "query", "lit", style="data")
    page.link("query", "own")
    page.link("own", "not_own", "Non")
    page.link("own", "show", "Oui")
    page.link("show", "end")
    page.notes = [
        "Interdits : espace professeur, toute route /admin/…, données des autres élèves, cours d'un autre groupe ou en brouillon.",
        "Le déverrouillage forcé d'un QCM ou d'une leçon répond 404, sans rien créer.",
        "Assistance (créer et lire ses tickets) : diagramme SCRUM-28 (US25).",
    ]

    return story


def ticket_creation() -> Story:
    """SCRUM-28 · US25 : l'élève ou le professeur crée ses tickets et ne consulte que les siens.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-28",
        story_id="US25",
        slug="creer-consulter-tickets",
        title="Créer et consulter ses tickets",
        roles="Étudiant, professeur",
        status="Implémentée",
        status_detail="Implémentée (SCRUM-37, SCRUM-38 : page commune routes/support_page.py)",
        routes="/assistance, /assistance/<id> ; /professeur/assistance, /professeur/assistance/<id>",
        identification="SCRUM-28 ↔ US25 (Jira, 29/11)",
        sources="routes/support_page.py ; services/support_tickets.py ; requêtes tickets/…_and_user",
    )

    page = story.page("Créer un ticket et lire les réponses", "Routes : /assistance, /assistance/<id> (élève) ; /professeur/assistance… (même page commune) · Code : services/support_tickets.py")
    functional_lanes(page, "Élève (ou professeur)")
    page.add("start", "start", "Début", 0, 0)
    page.add("fill", "user", "Ouvre « Assistance » et remplit sujet, catégorie, description", 1, 0)
    page.add("role", "decision", "Rôle de cet espace ? (élève : /assistance, professeur : /professeur/assistance)", 2, 1)
    page.add("role_ko", "fail", "403 ou /login", 2, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 3, 1)
    page.add("csrf_ko", "fail", "400 : rien n'est écrit", 3, 2)
    page.add("fields", "decision", "Sujet 5–150, description 10–5 000, catégorie de la liste ?", 4, 1)
    page.add("fields_ko", "fail", "400 : formulaire réaffiché avec le motif", 4, 2)
    page.add("create", "server", "Crée le ticket (Active) et son premier message dans une transaction ; auteur = compte relu", 5, 1)
    page.add("create_db", "db", "tickets, ticket_messages", 5, 3)
    page.add("list", "ui", "303 vers « Mes tickets » (TK-001…) : un rechargement ne recrée rien", 6, 1)
    page.add("detail", "user", "Ouvre le détail d'un ticket", 7, 0)
    page.add("own", "decision", "Ticket à lui ?", 8, 1)
    page.add("own_ko", "fail", "404 (ticket d'un autre ou inexistant)", 8, 2)
    page.add("read_db", "db", "tickets/get_ticket_by_id_and_user, ticket_messages", 8, 3)
    page.add("show", "success", "Messages et réponses de l'administrateur, en lecture seule", 9, 1)
    page.add("end", "end", "Fin : il ne peut ni répondre ni résoudre (seul l'administrateur écrit)", 10, 0)
    page.link("start", "fill")
    page.link("fill", "role")
    page.link("role", "role_ko", "Non")
    page.link("role", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "fields", "Oui")
    page.link("fields", "fields_ko", "Non")
    page.link("fields", "create", "Oui")
    page.link("create", "create_db", "écrit", style="data")
    page.link("create", "list")
    page.link("list", "detail")
    page.link("detail", "own")
    page.link("read_db", "own", "lit", style="data")
    page.link("own", "own_ko", "Non")
    page.link("own", "show", "Oui")
    page.link("show", "end")
    page.notes = [
        "Numéro affiché : TK- + identifiant sur 3 chiffres, calculé, jamais stocké.",
        "Le sujet et la description sont échappés à l'affichage (pas de XSS).",
        "Réponse : SCRUM-29 (US26) ; résolution et archivage : SCRUM-30 (US27), côté administrateur.",
        "L'administrateur voit tous les tickets pour les traiter ; un élève ou un professeur ne voit que les siens.",
    ]
    return story


def ticket_reply() -> Story:
    """SCRUM-29 · US26 : seul l'administrateur répond aux tickets.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-29",
        story_id="US26",
        slug="repondre-tickets",
        title="Répondre aux tickets",
        roles="Administrateur ; auteur du ticket (lecture)",
        status="Implémentée",
        status_detail="Implémentée (SCRUM-36)",
        routes="/admin/tickets, /admin/tickets/<id>, POST /admin/tickets/<id>/repondre",
        identification="SCRUM-29 ↔ US26 (Jira, 29/11)",
        sources="routes/admin.py ; services/administration.py (reply_to_ticket)",
    )

    page = story.page("Répondre à un ticket", "Routes : GET /admin/tickets, /admin/tickets/<id>, POST /admin/tickets/<id>/repondre · Code : administration.reply_to_ticket")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("write", "user", "Ouvre un ticket actif et écrit une réponse", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est écrit", 2, 2)
    page.add("length", "decision", "Réponse de 1 à 5 000 caractères ?", 3, 1)
    page.add("length_ko", "fail", "Message « réponse invalide »", 3, 2)
    page.add("active", "decision", "Ticket existant et encore actif ?", 4, 1)
    page.add("closed", "fail", "Message « ticket introuvable » ou « ticket déjà résolu »", 4, 2)
    page.add("reply", "server", "Ajoute la réponse (auteur = admin connecté) et la notification ticket_reply, même transaction", 5, 1)
    page.add("reply_db", "db", "ticket_messages, notifications", 5, 3)
    page.add("visible", "success", "L'auteur voit la réponse dans le détail de son ticket ; il est notifié", 6, 1)
    page.add("end", "end", "Fin : le ticket reste actif jusqu'à sa résolution (SCRUM-30)", 7, 0)
    page.link("start", "write")
    page.link("write", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "length", "Oui")
    page.link("length", "length_ko", "Non")
    page.link("length", "active", "Oui")
    page.link("active", "closed", "Non")
    page.link("active", "reply", "Oui")
    page.link("reply", "reply_db", "écrit", style="data")
    page.link("reply", "visible")
    page.link("visible", "end")
    page.notes = [
        "L'auteur de la réponse vient du compte relu en base, jamais d'un champ du formulaire.",
        "La notification reste interne (aucun envoi Teams).",
        "Ni l'élève ni le professeur ne peuvent répondre : POST refusé (403), quel que soit le formulaire.",
        "L'administrateur consulte tous les tickets (filtres actifs, résolus, archivés) pour les traiter.",
    ]
    return story


def ticket_archiving() -> Story:
    """US27 : archiver un ticket résolu et le restaurer (option B provisoire).

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-30",
        story_id="US27",
        slug="resolution-archivage-tickets",
        title="Résoudre, archiver et restaurer un ticket",
        roles="Administrateur",
        status="Implémentée (restauration provisoire)",
        status_detail="Résolution et archivage implémentés ; restauration ajoutée au lot 2 (option B, décision provisoire du 29/11) ; aucune suppression",
        routes="/admin/tickets/<id>/resoudre, /archiver, /restaurer (POST) ; /admin/tickets?status=…",
        identification="SCRUM-30 ↔ US27 (Jira, 29/11)",
        sources="ai.yaml (ticket_retention_policy) ; doc technique §6.1, §6.4 ; services/administration.py (archive_ticket, restore_ticket)",
    )

    page = story.page("Résoudre un ticket", "Route : POST /admin/tickets/<id>/resoudre · Code : administration.resolve_ticket")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("click", "user", "Dans le détail d'un ticket actif, clique « Marquer comme résolu »", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("exists", "decision", "Ticket existant ?", 3, 1)
    page.add("missing", "fail", "Message « ticket introuvable »", 3, 2)
    page.add("resolve", "server", "Passe le ticket à « Resolved » avec sa date (inchangée s'il l'était déjà)", 4, 1)
    page.add("resolve_db", "db", "tickets.status, resolved_at", 4, 3)
    page.add("done", "success", "Ticket résolu : plus de réponse possible ; l'auteur le voit « Résolu »", 5, 1)
    page.add("end", "end", "Fin : il peut ensuite être archivé (page 2)", 6, 0)
    page.link("start", "click")
    page.link("click", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "exists", "Oui")
    page.link("exists", "missing", "Non")
    page.link("exists", "resolve", "Oui")
    page.link("resolve", "resolve_db", "écrit", style="data")
    page.link("resolve", "done")
    page.link("done", "end")
    page.notes = [
        "Politique retenue : résoudre puis archiver ; aucune suppression de ticket.",
        "Rouvrir un ticket (repasser à Active) n'existe pas.",
    ]

    page = story.page("Archiver puis restaurer", "Routes : POST /admin/tickets/<id>/archiver, /admin/tickets/<id>/restaurer · Code : services/administration.py")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("archive_click", "user", "Dans « Tickets », ouvre un ticket résolu et clique « Archiver »", 1, 0)
    page.add("allowed", "decision", "Admin et jeton CSRF valide ?", 2, 1)
    page.add("denied", "fail", "403 ou 400 : rien n'est modifié", 2, 2)
    page.add("exists", "decision", "Ticket existant ?", 3, 1)
    page.add("missing", "fail", "Message « ticket introuvable »", 3, 2)
    page.add("resolved", "decision", "Ticket résolu ?", 4, 1)
    page.add("not_resolved", "fail", "Message : seul un ticket résolu peut être archivé", 4, 2)
    page.add("archived", "decision", "Déjà archivé ?", 5, 1)
    page.add("already", "fail", "Message « ticket déjà archivé »", 5, 2)
    page.add("archive", "server", "Renseigne la date d'archivage : rien n'est supprimé", 6, 1)
    page.add("archive_db", "db", "tickets.archived_at", 6, 3)
    page.add("listed", "ui", "Ticket visible dans le filtre « Tickets archivés », historique consultable", 7, 1)
    page.add("restore_click", "user", "Plus tard : clique « Restaurer » (mêmes contrôles d'accès et CSRF)", 8, 0)
    page.add("still", "decision", "Ticket encore archivé ?", 9, 1)
    page.add("not_archived", "fail", "Message « ticket non archivé », rien n'est écrit", 9, 2)
    page.add("restore", "server", "Vide la date d'archivage : redevient un ticket résolu (statut, dates, messages gardés, aucune notification)", 10, 1)
    page.add("restore_db", "db", "tickets.archived_at = NULL (écriture conditionnelle)", 10, 3)
    page.add("end", "end", "Fin : ticket de nouveau parmi les résolus", 11, 0)
    page.link("start", "archive_click")
    page.link("archive_click", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "exists", "Oui")
    page.link("exists", "missing", "Non")
    page.link("exists", "resolved", "Oui")
    page.link("resolved", "not_resolved", "Non")
    page.link("resolved", "archived", "Oui")
    page.link("archived", "already", "Oui")
    page.link("archived", "archive", "Non")
    page.link("archive", "archive_db", "écrit", style="data")
    page.link("archive", "listed")
    page.link("listed", "restore_click")
    page.link("restore_click", "still")
    page.link("still", "not_archived", "Non")
    page.link("still", "restore", "Oui")
    page.link("restore", "restore_db", "écrit", style="data")
    page.link("restore", "end")
    page.notes = [
        "Restauration = option B, décision provisoire du 29/11 ; critères définitifs d'US27 à confirmer.",
        "Rouvrir un ticket (repasser à Active) n'existe pas.",
        "L'élève ou le professeur voit toujours son ticket comme « Résolu ».",
        "Deux restaurations simultanées ne font qu'une écriture.",
    ]
    return story


STORIES = [access_control, admin_permissions, teacher_permissions, student_permissions, ticket_creation, ticket_reply, ticket_archiving]
