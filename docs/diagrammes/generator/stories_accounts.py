"""Diagrammes des User Stories liées aux comptes : import CSV, premier mot de passe, connexion, réinitialisation."""

from __future__ import annotations

from story import Story, functional_lanes, technical_lanes


def import_users() -> Story:
    """SCRUM-9 · US01 : l'administrateur crée des comptes à partir d'un fichier CSV.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-9",
        story_id="US01",
        slug="import-utilisateurs",
        title="Importer des utilisateurs par CSV",
        roles="Administrateur",
        status="Implémentée",
        status_detail="Implémentée et testée (PR #12) ; aucun jeton CSRF à l'origine, ajouté par SCRUM-36",
        routes="/admin/utilisateurs/import (GET, POST)",
        identification="SCRUM-9 ↔ US01 confirmé par le prompt du ticket (historique de sessions)",
        sources="doc technique §2.2, §6.6 ; services/user_import.py ; routes/admin.py ; tests/backend/services/test_user_import.py",
    )

    page = story.page("Vue fonctionnelle", "Route : /admin/utilisateurs/import · Code : services/user_import.py · Doc technique §6.6")
    functional_lanes(page, "Administrateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre « Utilisateurs » puis « Importer un CSV »", 1, 0)
    page.add("allowed", "decision", "Administrateur connecté ?", 2, 1)
    page.add("denied", "fail", "Refus : page de connexion (sans session) ou page 403 (autre rôle)", 2, 2)
    page.add("form", "ui", "Formulaire d'import affiché, avec le format attendu", 3, 1)
    page.add("choose", "user", "Choisit le fichier CSV et clique « Importer »", 4, 0)
    page.add("csv", "io", "Fichier CSV : email, prenom, nom, groupe, niveau (facultatif)", 5, 0)
    page.add("file_check", "server", "Contrôle le fichier : .csv, UTF-8, 256 Ko et 200 lignes au plus, colonnes attendues", 5, 1)
    page.add("file_ok", "decision", "Fichier valide ?", 6, 1)
    page.add("file_ko", "fail", "Fichier refusé en entier : motif affiché, aucun compte créé", 6, 2)
    page.add("lines", "server", "Analyse chaque ligne : e-mail, prénom, nom, groupe existant, niveau 0 ou 1", 7, 1)
    page.add("read_db", "db", "users, user_groups (lecture)", 7, 3)
    page.add("line_ok", "decision", "Ligne valide et adresse unique ?", 8, 1)
    page.add("line_ko", "error", "Ligne refusée, motifs notés au bilan (doublon, compte existant, groupe inconnu, niveau 2…)", 8, 2)
    page.add("keep", "server", "Ligne retenue : mot de passe temporaire généré puis haché", 9, 1)
    page.add("create", "server", "Crée tous les comptes retenus en une seule transaction (must_change_password = 1)", 10, 1)
    page.add("write_db", "db", "users (écriture)", 10, 3)
    page.add("report", "success", "Bilan : comptes créés avec leur mot de passe temporaire (affiché une seule fois) et lignes refusées", 11, 1)
    page.add("hand_over", "user", "Remet chaque mot de passe temporaire à son titulaire, hors de la plateforme", 12, 0)
    page.add("end", "end", "Fin : à sa 1re connexion, l'utilisateur choisit son mot de passe (SCRUM-12)", 13, 0)
    page.chain("start", "open")
    page.link("open", "allowed")
    page.link("allowed", "denied", "Non")
    page.link("allowed", "form", "Oui")
    page.link("form", "choose")
    page.chain("choose", "csv")
    page.link("csv", "file_check", "envoi")
    page.link("file_check", "file_ok")
    page.link("file_ok", "file_ko", "Non")
    page.link("file_ok", "lines", "Oui")
    page.link("read_db", "lines", "lit", style="data")
    page.link("lines", "line_ok")
    page.link("line_ok", "line_ko", "Non")
    page.link("line_ok", "keep", "Oui")
    page.link("keep", "create")
    page.link("line_ko", "create", style="alt")
    page.link("create", "write_db", "écrit", style="data")
    page.link("create", "report")
    page.link("report", "hand_over")
    page.link("hand_over", "end")
    page.notes = [
        "Seul moyen de créer des comptes : pas d'inscription publique.",
        "Fichier mal formé : refus total. Ligne invalide : refus de cette ligne seulement.",
        "Une adresse répétée dans le fichier fait refuser toutes ses lignes.",
        "Un étudiant doit avoir un groupe existant ; un professeur n'en a pas ; le niveau 2 (admin) est refusé.",
        "Seul le hash du mot de passe est stocké.",
    ]

    page = story.page("Flux technique", "POST /admin/utilisateurs/import · routes/admin.py → services/user_import.py → queries/users, queries/groups")
    technical_lanes(page)
    page.add("start", "start", "Envoi du formulaire (POST multipart)", 0, 0)
    page.add("access", "server", "Contrôle d'accès avant la vue", 1, 1, detail="@role_required(UserLevel.ADMIN) : compte relu en base")
    page.add("user_db", "db", "users (lecture du compte connecté)", 1, 3)
    page.add("is_admin", "decision", "Niveau administrateur ?", 2, 1)
    page.add("no_admin", "fail", "302 vers /login (sans session) ou 403", 2, 2)
    page.add("size", "decision", "Taille de la requête acceptée ?", 3, 1)
    page.add("too_big", "fail", "413 : fichier trop volumineux", 3, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 4, 1)
    page.add("bad_csrf", "fail", "400 : formulaire expiré, rien n'est lu", 4, 2)
    page.add("read", "server", "Lecture du fichier", 5, 1, detail="read_csv_lines : extension, UTF-8 (BOM accepté), séparateur , ou ;, en-tête, 1 à 200 lignes")
    page.add("read_ok", "decision", "Fichier accepté ?", 6, 1)
    page.add("read_ko", "fail", "400 : UserImportFileError, message situé (ligne du CSV)", 6, 2)
    page.add("validate", "server", "Validation ligne par ligne", 7, 1, detail="_validate_lines : doublons du fichier, users/get_user_by_email, groups/get_group_by_name")
    page.add("lookup_db", "db", "users, user_groups (lecture)", 7, 3)
    page.add("hash", "server", "Mots de passe temporaires", 8, 1, detail="secrets.token_urlsafe(12) puis generate_password_hash, avant la transaction")
    page.add("insert", "server", "Insertion des comptes valides", 9, 1, detail="_create_accounts : with connection → users/insert_user")
    page.add("insert_db", "db", "users (écriture, must_change_password = 1)", 9, 3)
    page.add("committed", "decision", "Transaction validée ?", 10, 1)
    page.add("rollback", "fail", "500 : erreur de la base, transaction annulée, aucun compte créé", 10, 2)
    page.add("report", "ui", "Page bilan (200, Cache-Control: no-store)", 11, 0)
    page.add("end", "end", "Fin", 12, 0)
    page.link("start", "access")
    page.link("user_db", "access", "lit", style="data")
    page.link("access", "is_admin")
    page.link("is_admin", "no_admin", "Non")
    page.link("is_admin", "size", "Oui")
    page.link("size", "too_big", "Non")
    page.link("size", "csrf", "Oui")
    page.link("csrf", "bad_csrf", "Non")
    page.link("csrf", "read", "Oui")
    page.link("read", "read_ok")
    page.link("read_ok", "read_ko", "Non")
    page.link("read_ok", "validate", "Oui")
    page.link("lookup_db", "validate", "lit", style="data")
    page.link("validate", "hash")
    page.link("hash", "insert")
    page.link("insert", "insert_db", "écrit", style="data")
    page.link("insert", "committed")
    page.link("committed", "rollback", "Non")
    page.link("committed", "report", "Oui")
    page.link("report", "end")
    page.notes = [
        "Contrôles dans l'ordre : rôle, taille, jeton CSRF, puis fichier.",
        "La contrainte UNIQUE de users.email reste le dernier garde-fou (compte créé entre la vérification et l'écriture).",
        "Le mot de passe en clair n'est jamais journalisé ni stocké.",
    ]
    return story



def first_password() -> Story:
    """SCRUM-12 · US03 : un compte importé doit choisir son mot de passe avant tout.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-12",
        story_id="US03",
        slug="premier-mot-de-passe",
        title="Définir le premier mot de passe",
        roles="Étudiant, professeur, administrateur",
        status="Implémentée",
        status_detail="Implémentée et testée (PR #13) ; révocation des autres sessions ajoutée au lot 2 (A09)",
        routes="/premier-mot-de-passe (GET, POST)",
        identification="SCRUM-12 ↔ US03 confirmé par le prompt du ticket (historique de sessions)",
        sources="doc technique §2.2, §4.4, §6.7 ; routes/auth.py ; password_policy.py ; services/users.py ; security.py",
    )

    page = story.page("Vue fonctionnelle", "Route : /premier-mot-de-passe · Règles : backend/password_policy.py · Doc technique §4.4")
    functional_lanes(page, "Utilisateur (compte importé)")
    page.add("start", "start", "Début", 0, 0)
    page.add("login", "user", "Se connecte avec le mot de passe temporaire reçu de l'administrateur", 1, 0)
    page.add("pending", "decision", "Mot de passe encore à choisir ?", 2, 1)
    page.add("normal", "end", "Fin : accès normal à son tableau de bord", 2, 2)
    page.add("form", "ui", "Page « Premier mot de passe » ; toute autre page privée y renvoie", 3, 1)
    page.add("type", "user", "Saisit le nouveau mot de passe et sa confirmation", 4, 0)
    page.add("rules", "server", "Vérifie : confirmation identique, 10 à 128 caractères, une lettre et un chiffre, différent du temporaire", 5, 1)
    page.add("rules_ok", "decision", "Mot de passe accepté ?", 6, 1)
    page.add("rules_ko", "error", "Formulaire réaffiché avec le motif de la 1re règle non respectée (400)", 6, 2)
    page.add("save", "server", "Enregistre le hash et lève l'obligation, en une seule opération", 7, 1)
    page.add("users_db", "db", "users : password_hash, must_change_password = 0", 7, 3)
    page.add("revoke", "success", "Les autres sessions ouvertes avec l'ancien mot de passe sont fermées", 8, 1)
    page.add("end", "end", "Fin : tableau de bord de son espace", 9, 0)
    page.link("start", "login")
    page.link("login", "pending")
    page.link("pending", "normal", "Non")
    page.link("pending", "form", "Oui")
    page.link("form", "type")
    page.link("type", "rules")
    page.link("rules", "rules_ok")
    page.link("rules_ok", "rules_ko", "Non")
    page.link("rules_ko", "type", "corrige", style="alt")
    page.link("rules_ok", "save", "Oui")
    page.link("save", "users_db", "écrit", style="data")
    page.link("save", "revoke")
    page.link("revoke", "end")
    page.notes = [
        "Aucune page privée ne s'ouvre avant ce choix, quel que soit le rôle ; seule la déconnexion reste possible.",
        "L'état est relu en base à chaque requête, jamais dans le cookie de session.",
        "Le compte modifié est toujours celui de la session, jamais un identifiant du formulaire.",
        "Ni majuscule ni symbole imposés ; une phrase de passe est acceptée.",
    ]

    page = story.page("Flux technique", "POST /premier-mot-de-passe · routes/auth.py → password_policy.check_new_password → services/users.set_first_password")
    technical_lanes(page)
    page.add("start", "start", "Envoi du formulaire (new_password, confirm_password, csrf_token)", 0, 0, width=250)
    page.add("access", "server", "Contrôle d'accès", 1, 1, detail="role_required (3 rôles) ; la page fait partie de FIRST_PASSWORD_ENDPOINTS")
    page.add("session_db", "db", "users (compte et empreinte du hash)", 1, 3)
    page.add("session_ok", "decision", "Session valide ?", 2, 1)
    page.add("session_ko", "fail", "302 vers /login (sans session ou session révoquée)", 2, 2)
    page.add("still", "decision", "must_change_password = 1 ?", 3, 1)
    page.add("nothing", "end", "302 vers le tableau de bord, rien n'est écrit", 3, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 4, 1)
    page.add("csrf_ko", "fail", "403 : formulaire réaffiché, rien n'est écrit", 4, 2)
    page.add("policy", "server", "check_new_password", 5, 1, detail="champs remplis, confirmation, MIN 10 / MAX 128, lettre + chiffre")
    page.add("policy_ok", "decision", "Règles respectées ?", 6, 1)
    page.add("policy_ko", "fail", "400 : message de la règle en échec", 6, 2)
    page.add("same", "decision", "Différent du mot de passe temporaire ?", 7, 1)
    page.add("same_ko", "fail", "400 : doit différer du temporaire (check_password_hash)", 7, 2)
    page.add("write", "server", "users/update_user_first_password", 8, 1, detail="nouveau hash + must_change_password = 0, si le hash lu n'a pas changé")
    page.add("write_db", "db", "users (une instruction conditionnelle)", 8, 3)
    page.add("written", "decision", "1 ligne modifiée ?", 9, 1)
    page.add("revoked", "fail", "Réinitialisation concurrente : session fermée, 302 vers /login", 9, 2)
    page.add("renew", "server", "Session rattachée au nouveau hash, jeton CSRF retiré", 10, 1, detail="renewed_session_credential, discard_csrf_token")
    page.add("redirect", "ui", "302 vers le tableau de bord du rôle", 11, 0)
    page.add("end", "end", "Fin", 12, 0)
    page.link("start", "access")
    page.link("session_db", "access", "lit", style="data")
    page.link("access", "session_ok")
    page.link("session_ok", "session_ko", "Non")
    page.link("session_ok", "still", "Oui")
    page.link("still", "nothing", "Non")
    page.link("still", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "policy", "Oui")
    page.link("policy", "policy_ok")
    page.link("policy_ok", "policy_ko", "Non")
    page.link("policy_ok", "same", "Oui")
    page.link("same", "same_ko", "Non")
    page.link("same", "write", "Oui")
    page.link("write", "write_db", "écrit", style="data")
    page.link("write", "written")
    page.link("written", "revoked", "Non")
    page.link("written", "renew", "Oui")
    page.link("renew", "redirect")
    page.link("redirect", "end")
    page.notes = [
        "Le changement de hash change l'empreinte HMAC gardée en session : les autres navigateurs du compte sont déconnectés à leur requête suivante.",
        "Les cookies d'appareil connu émis avant le changement ne valent plus rien.",
        "Limite connue : un double clic peut déconnecter ce navigateur ; le nouveau mot de passe reste valable.",
    ]
    return story


def password_reset() -> Story:
    """SCRUM-18 : réinitialisation autonome non réalisée ; repli par l'administrateur (A09).

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-18",
        story_id="US18",
        slug="reinitialisation-mot-de-passe",
        title="Réinitialiser son mot de passe (lien sécurisé)",
        roles="Utilisateur, administrateur",
        status="Non réalisée ; repli par l'administrateur",
        status_detail=(
            "Lien par e-mail avec jeton : non réalisé (aucun canal d'envoi choisi). "
            "Repli implémenté au lot 2 (A09) : l'administrateur réinitialise le mot de passe"
        ),
        routes="/mot-de-passe-oublie (GET, POST) ; /admin/utilisateurs/reinitialiser-mot-de-passe (POST)",
        identification="SCRUM-18 ↔ US18 (Jira, 29/11 : ticket « À faire »)",
        sources="doc technique §2.2 (A09), §4.4 ; routes/auth.py ; routes/admin.py ; services/password_reset.py ; ai.yaml (undecided)",
    )

    page = story.page("Ce qui existe réellement", "Pages : /mot-de-passe-oublie (message seulement) puis réinitialisation par l'administrateur (A09)")
    page.lane("Utilisateur", "user", 0).lane("EpiDev (serveur)", "server", 1, 2).lane("Administrateur", "user", 3)
    page.add("start", "start", "Début : mot de passe oublié", 0, 0)
    page.add("open", "user", "Clique « Mot de passe oublié ? » sur la page de connexion", 1, 0)
    page.add("email", "user", "Saisit son adresse e-mail et valide", 2, 0)
    page.add("has_email", "decision", "Adresse saisie ?", 3, 1)
    page.add("no_email", "fail", "400 : « Veuillez renseigner votre adresse e-mail. »", 3, 2)
    page.add("message", "ui", "Message : aucun lien n'est envoyé, demandez à votre administrateur", 4, 1)
    page.add("token", "disabled", "Envoi d'un lien sécurisé par e-mail (SCRUM-18) : non réalisé", 4, 2)
    page.add("contact", "user", "Contacte l'administrateur, hors de la plateforme", 5, 0)
    page.add("admin_click", "user", "Dans « Utilisateurs », clique « Réinitialiser le mot de passe » du compte", 6, 3)
    page.add("resettable", "decision", "Compte élève ou professeur ?", 7, 1)
    page.add("not_resettable", "fail", "Refus : un compte administrateur n'est jamais réinitialisé", 7, 2)
    page.add("generate", "server", "Génère un mot de passe temporaire, enregistre son hash et l'obligation de le changer", 8, 1)
    page.add("revoke", "success", "Toutes les sessions ouvertes du compte sont fermées", 9, 1)
    page.add("show", "ui", "Mot de passe temporaire affiché une seule fois à l'administrateur", 10, 3)
    page.add("give", "user", "Le transmet à l'utilisateur, hors de la plateforme", 11, 3)
    page.add("relogin", "user", "Se connecte avec le mot de passe temporaire", 12, 0)
    page.add("end", "end", "Fin : choisit un nouveau mot de passe (SCRUM-12)", 13, 0)
    page.link("start", "open")
    page.link("open", "email")
    page.link("email", "has_email")
    page.link("has_email", "no_email", "Non")
    page.link("has_email", "message", "Oui")
    page.link("message", "token", "non réalisé", style="off")
    page.link("message", "contact")
    page.link("contact", "admin_click")
    page.link("admin_click", "resettable")
    page.link("resettable", "not_resettable", "Non")
    page.link("resettable", "generate", "Oui")
    page.link("generate", "revoke")
    page.link("revoke", "show")
    page.link("show", "give")
    page.link("give", "relogin")
    page.link("relogin", "end")
    page.notes = [
        "SCRUM-18 (lien sécurisé envoyé par e-mail) reste ouverte : aucun canal d'envoi n'est choisi.",
        "La page publique n'envoie rien et ne révèle pas si le compte existe.",
        "Le repli A09 ne clôt pas SCRUM-18 : c'est une solution de contournement.",
    ]

    page = story.page("Flux technique du repli (A09)", "POST /admin/utilisateurs/reinitialiser-mot-de-passe · routes/admin.py → services/password_reset.py")
    technical_lanes(page)
    page.add("start", "start", "Envoi du formulaire (user_public_id, csrf_token)", 0, 0, width=240)
    page.add("is_admin", "decision", "Administrateur ?", 1, 1)
    page.add("no_admin", "fail", "302 vers /login ou 403", 1, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 2, 1)
    page.add("csrf_ko", "fail", "400 : rien n'est écrit", 2, 2)
    page.add("public_id", "decision", "public_id de 32 caractères hexadécimaux ?", 3, 1)
    page.add("public_id_ko", "fail", "Flash d'erreur, retour à « Utilisateurs »", 3, 2)
    page.add("read", "server", "Relit le compte", 4, 1, detail="users/get_user_by_public_id")
    page.add("read_db", "db", "users (lecture)", 4, 3)
    page.add("allowed", "decision", "Élève ou professeur existant ?", 5, 1)
    page.add("refused", "fail", "Flash : introuvable ou non réinitialisable, rien n'est écrit", 5, 2)
    page.add("generate", "server", "Mot de passe temporaire", 6, 1, detail="secrets.token_urlsafe(12) puis generate_password_hash")
    page.add("store", "server", "Écriture", 7, 1, detail="users/update_user_temporary_password : hash + must_change_password = 1")
    page.add("store_db", "db", "users (écriture)", 7, 3)
    page.add("stored", "decision", "Écriture réussie ?", 8, 1)
    page.add("storage_ko", "fail", "Flash « enregistrement impossible », rien n'est changé", 8, 2)
    page.add("revoke", "success", "Empreinte du hash changée : sessions et cookies d'appareil du compte révoqués", 9, 1, detail="find_session_user compare l'empreinte HMAC à chaque requête")
    page.add("page", "ui", "200 : page du mot de passe temporaire (no-store), jamais en flash, adresse ou journal", 10, 0)
    page.add("end", "end", "Fin", 11, 0)
    page.link("start", "is_admin")
    page.link("is_admin", "no_admin", "Non")
    page.link("is_admin", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "public_id", "Oui")
    page.link("public_id", "public_id_ko", "Non")
    page.link("public_id", "read", "Oui")
    page.link("read_db", "read", "lit", style="data")
    page.link("read", "allowed")
    page.link("allowed", "refused", "Non")
    page.link("allowed", "generate", "Oui")
    page.link("generate", "store")
    page.link("store", "store_db", "écrit", style="data")
    page.link("store", "stored")
    page.link("stored", "storage_ko", "Non")
    page.link("stored", "revoke", "Oui")
    page.link("revoke", "page")
    page.link("page", "end")
    page.notes = [
        "Le compte retombe dans le parcours du premier mot de passe (SCRUM-12).",
        "Il n'existe pas de désactivation de compte : réinitialiser est le seul moyen de couper un accès.",
    ]
    return story


def login_logout() -> Story:
    """US23 : connexion (avec limitation des essais) et déconnexion.

    Returns:
        La story et ses pages.
    """
    story = Story(
        jira="SCRUM-19",
        story_id="US23",
        slug="connexion-deconnexion",
        title="Connexion et déconnexion",
        roles="Étudiant, professeur, administrateur",
        status="Implémentée",
        status_detail="Implémentée ; limitation des essais ajoutée par B-18 (PR #21), déconnexion en POST avec CSRF ; audit DevSecOps du 15/12 (hors Jira) : cookie de session limité à 12 h, sans e-mail ni nom de famille, corps de requête limité à 128 Kio",
        routes="/login (GET, POST) ; /logout (POST)",
        identification="SCRUM-19 ↔ US23 (Jira, 29/11)",
        sources="doc technique §4.4, §6.7 ; routes/auth.py ; services/users.py ; services/login_throttle.py",
    )

    page = story.page("Vue fonctionnelle : connexion", "Route : /login · Code : routes/auth.py, services/login_throttle.py, services/users.py")
    functional_lanes(page, "Utilisateur")
    page.add("start", "start", "Début", 0, 0)
    page.add("open", "user", "Ouvre la page de connexion", 1, 0)
    page.add("type", "user", "Saisit son e-mail et son mot de passe, clique « Se connecter »", 2, 0)
    page.add("form_ok", "decision", "Formulaire complet et authentique ?", 3, 1)
    page.add("form_ko", "fail", "400 : message, aucun essai compté", 3, 2)
    page.add("throttle", "decision", "Trop d'échecs récents (15 min) ?", 4, 1)
    page.add("throttled", "fail", "429 : « Trop de tentatives… réessayez dans N min »", 4, 2)
    page.add("failures_db", "db", "login_failures", 4, 3)
    page.add("credentials", "decision", "Identifiants corrects ?", 5, 1)
    page.add("bad", "fail", "401 : « Adresse e-mail ou mot de passe incorrect. » (même message si le compte n'existe pas)", 5, 2)
    page.add("users_db", "db", "users", 5, 3)
    page.add("session", "server", "Ouvre une session neuve (cookie signé, 12 h au plus, sans e-mail) et pose le cookie d'appareil connu", 6, 1)
    page.add("first", "decision", "Mot de passe à choisir ?", 7, 1)
    page.add("first_yes", "end", "Fin : page « Premier mot de passe » (SCRUM-12)", 7, 2)
    page.add("dashboard", "ui", "Redirection vers le tableau de bord de son rôle", 8, 1)
    page.add("end", "end", "Fin : utilisateur connecté", 9, 0)
    page.link("start", "open")
    page.link("open", "type")
    page.link("type", "form_ok")
    page.link("form_ok", "form_ko", "Non")
    page.link("form_ok", "throttle", "Oui")
    page.link("throttle", "throttled", "Oui")
    page.link("failures_db", "throttle", "lit", style="data")
    page.link("throttle", "credentials", "Non")
    page.link("credentials", "bad", "Non")
    page.link("users_db", "credentials", "lit", style="data")
    page.link("credentials", "session", "Oui")
    page.link("session", "first")
    page.link("first", "first_yes", "Oui")
    page.link("first", "dashboard", "Non")
    page.link("dashboard", "end")
    page.notes = [
        "Limites : 5 échecs par source et compte, 30 par adresse IP, 10 par compte, sur 15 minutes.",
        "Le navigateur habituel du titulaire (cookie d'appareil connu) n'a que sa propre limite : un tiers ne peut pas le bloquer.",
        "La réponse ne révèle jamais si un compte existe.",
        "Le cookie de session est refusé après 12 h. La déconnexion le supprime du navigateur ; sans stockage côté serveur, une copie volée reste valable jusqu'à ce délai, sauf changement du mot de passe.",
    ]

    page = story.page("Flux technique : connexion", "POST /login · routes/auth.py → login_throttle.reserve_login_attempt → users.authenticate_user")
    technical_lanes(page)
    page.add("start", "start", "POST /login (email, password, csrf_token)", 0, 0)
    page.add("csrf", "decision", "Corps de 128 Kio au plus et jeton CSRF valide ?", 1, 1)
    page.add("csrf_ko", "fail", "413 (corps trop gros) ou 400 (formulaire invalide) : aucun échec compté", 1, 2)
    page.add("fields", "decision", "E-mail et mot de passe présents ?", 2, 1)
    page.add("fields_ko", "fail", "400 : champs manquants", 2, 2)
    page.add("reserve", "server", "reserve_login_attempt", 3, 1, detail="BEGIN IMMEDIATE : purge, calcule l'attente, compte l'essai comme un échec")
    page.add("reserve_db", "db", "login_failures (clés HMAC, jamais l'IP ni l'e-mail en clair)", 3, 3)
    page.add("allowed", "decision", "Essai autorisé ?", 4, 1)
    page.add("refused", "fail", "429 + Retry-After, mot de passe non vérifié", 4, 2)
    page.add("auth", "server", "authenticate_user", 5, 1, detail="un hash toujours vérifié : celui du compte ou un hash factice")
    page.add("auth_db", "db", "users (lecture)", 5, 3)
    page.add("valid", "decision", "Mot de passe correct ?", 6, 1)
    page.add("invalid", "fail", "401, même réponse qu'un compte inconnu", 6, 2)
    page.add("success", "server", "record_successful_login", 7, 1, detail="efface les échecs du couple, signe le cookie epidev_known_device")
    page.add("success_db", "db", "login_failures (suppression)", 7, 3)
    page.add("write", "server", "Écriture de la session", 8, 1, detail="session.clear() puis id, niveau, prénom, empreinte HMAC du hash (credential) ; cookie refusé après 12 h")
    page.add("must", "decision", "must_change_password = 1 ?", 9, 1)
    page.add("must_yes", "end", "302 vers /premier-mot-de-passe", 9, 2)
    page.add("redirect", "ui", "302 vers le tableau de bord du rôle + cookies", 10, 0)
    page.add("end", "end", "Fin", 11, 0)
    page.link("start", "csrf")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "fields", "Oui")
    page.link("fields", "fields_ko", "Non")
    page.link("fields", "reserve", "Oui")
    page.link("reserve", "reserve_db", "écrit", style="data")
    page.link("reserve", "allowed")
    page.link("allowed", "refused", "Non")
    page.link("allowed", "auth", "Oui")
    page.link("auth_db", "auth", "lit", style="data")
    page.link("auth", "valid")
    page.link("valid", "invalid", "Non")
    page.link("valid", "success", "Oui")
    page.link("success", "success_db", "écrit", style="data")
    page.link("success", "write")
    page.link("write", "must")
    page.link("must", "must_yes", "Oui")
    page.link("must", "redirect", "Non")
    page.link("redirect", "end")
    page.notes = [
        "La transaction du limiteur est refermée avant le hachage (scrypt, environ 0,1 s).",
        "Base indisponible : 503, aucune session ouverte (la protection ne s'ouvre jamais en cas de panne).",
        "Le niveau copié dans la session n'est jamais utilisé pour décider : il est relu en base à chaque requête (ROLE-04).",
    ]

    page = story.page("Vue fonctionnelle : déconnexion", "Route : POST /logout · Code : routes/auth.py (logout)")
    functional_lanes(page, "Utilisateur")
    page.add("start", "start", "Début : utilisateur connecté", 0, 0)
    page.add("click", "user", "Clique « Déconnexion » dans le menu (formulaire POST)", 1, 0)
    page.add("has_account", "decision", "Un compte est-il en session ?", 2, 1)
    page.add("no_account", "end", "Fin : session vidée, retour à la connexion", 2, 2)
    page.add("csrf", "decision", "Jeton CSRF valide ?", 3, 1)
    page.add("csrf_ko", "fail", "400 : la session est conservée", 3, 2)
    page.add("clear", "server", "Vide la session (session.clear)", 4, 1)
    page.add("redirect", "ui", "Redirection vers la page de connexion", 5, 1)
    page.add("end", "end", "Fin : utilisateur déconnecté", 6, 0)
    page.link("start", "click")
    page.link("click", "has_account")
    page.link("has_account", "no_account", "Non")
    page.link("has_account", "csrf", "Oui")
    page.link("csrf", "csrf_ko", "Non")
    page.link("csrf", "clear", "Oui")
    page.link("clear", "redirect")
    page.link("redirect", "end")
    page.notes = [
        "GET /logout répond 405 : un lien ou une image d'un autre site ne déconnecte personne.",
        "Le cookie d'appareil connu est gardé : il protège le titulaire à sa prochaine connexion.",
        "Un changement de mot de passe ferme les autres sessions à leur requête suivante.",
    ]
    return story


STORIES = [import_users, first_password, password_reset, login_logout]
