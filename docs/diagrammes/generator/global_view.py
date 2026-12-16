"""Diagramme global d'EpiDev : parcours des trois rôles et architecture, pour la soutenance."""

from __future__ import annotations

import logging

from drawio_builder import Diagram, Page

logger = logging.getLogger(__name__)


def _journey_page() -> Page:
    """Construit la page du parcours global des trois rôles.

    Returns:
        La page.
    """
    page = Page(
        name="1 — Parcours global",
        title="EpiDev — Parcours global du LMS",
        subtitle=(
            "Page 1/2 — Qui fait quoi, dans quel ordre · Identifiants des User Stories entre parenthèses (voir user-stories/README.md)\n"
            "Toutes les pages privées passent par le contrôle d'accès (ROLE-04) ; les notifications restent internes (Teams désactivé)"
        ),
    )
    page.lane("Administrateur", "user", 0).lane("Professeur", "user", 1).lane("Étudiant", "user", 2)
    page.lane("Socle EpiDev (serveur)", "server", 3).lane("Externe", "external", 4)
    page.add("start", "start", "Début : mise en service", 0, 0)
    page.add("admin_cli", "user", "Premier administrateur créé en ligne de commande (flask create-admin)", 1, 0)
    page.add("import_users", "user", "Importe les comptes élèves et professeurs par CSV (US01)", 2, 0)
    page.add("groups", "user", "Crée les groupes, y place les élèves, attribue les groupes aux professeurs (US02, ROLE-01)", 3, 0)
    page.add("import_course", "user", "Importe un cours HTML et ses médias, puis ses QCM JSON : brouillon (US04, US06)", 4, 0)
    page.add("teacher_import", "user", "Peut importer un cours pour ses groupes : brouillon (ROLE-02)", 4, 1)
    page.add("publish", "user", "Publie le cours et planifie son ouverture par groupe (US15, US07)", 5, 0)
    page.add("notify", "server", "Notifications internes : nouveau cours, date, QCM ajouté, réponse, certificat (US15)", 5, 3)
    page.add("teams", "disabled", "Microsoft Teams : envoi désactivé", 5, 4, width=200)
    page.add("login", "user", "Se connecte, puis choisit son mot de passe à la 1re connexion (US23, US03)", 6, 2)
    page.add("access", "server", "Contrôle d'accès à chaque requête : session, 1er mot de passe, rôle (ROLE-04)", 6, 3)
    page.add("follow", "user", "Suit le cours : lit et termine les leçons, étape par étape (US11, US09, US19)", 7, 2)
    page.add("quiz", "user", "Passe les QCM : score, seuil, correction (US12, US08) ; échec, rattrapage, bonus (US10)", 8, 2)
    page.add("complete", "decision", "Cours à 100 % avec QCM final réussi ?", 9, 2)
    page.add("certificate", "success", "Certificat PDF délivré une fois, téléchargeable (US20)", 10, 2)
    page.add("teacher_follow", "user", "Suit les élèves et les résultats de ses seuls groupes (ROLE-02)", 10, 1)
    page.add("admin_results", "user", "Consulte toutes les notes et résultats (US13)", 10, 0)
    page.add("ticket", "user", "Crée un ticket d'assistance et lit les réponses (US25)", 11, 2)
    page.add("teacher_ticket", "user", "Crée ses tickets et lit les réponses (US25)", 11, 1)
    page.add("answer", "user", "Répond, résout, archive ou restaure les tickets (US26, US27)", 12, 0)
    page.add("end", "end", "Fin : cycle d'un cours terminé", 13, 2)
    page.link("start", "admin_cli")
    page.link("admin_cli", "import_users")
    page.link("import_users", "groups")
    page.link("groups", "import_course")
    page.link("import_course", "publish")
    page.link("teacher_import", "publish", "l'admin publie", style="alt")
    page.link("publish", "notify", "avertit", style="data")
    page.link("notify", "teams", "désactivé", style="off")
    page.link("publish", "login")
    page.link("login", "access", style="data")
    page.link("login", "follow")
    page.link("follow", "quiz")
    page.link("quiz", "complete")
    page.link("complete", "follow", "Non : étape suivante", style="alt")
    page.link("complete", "certificate", "Oui")
    page.link("certificate", "ticket")
    page.link("ticket", "answer", "TK-001")
    page.link("teacher_ticket", "answer", style="alt")
    page.link("answer", "end")
    page.notes = [
        "Trois espaces séparés : chacun n'est ouvert qu'à son rôle, administrateur compris.",
        "Un cours n'est visible des élèves qu'une fois publié et ouvert pour leur groupe.",
        "Réinitialisation d'un mot de passe : par l'administrateur seulement (SCRUM-18 non réalisée).",
        "Diagramme détaillé de chaque étape : docs/diagrammes/user-stories/.",
    ]
    return page


def _architecture_page() -> Page:
    """Construit la page de l'architecture technique.

    Returns:
        La page.
    """
    page = Page(
        name="2 — Architecture et données",
        title="EpiDev — Architecture et circulation des données",
        subtitle=(
            "Page 2/2 — Flask, Jinja2, SQLite, JavaScript et CSS sans librairie · Dépendances : wsgi → backend → common\n"
            "Rendu côté serveur ; chaque requête privée est contrôlée avant la vue ; SQL dans queries/*.sql"
        ),
    )
    page.lane("Navigateur", "ui", 0).lane("Application Flask (src/backend)", "server", 1, 2)
    page.lane("Stockage", "db", 3).lane("Externe", "external", 4)
    page.add("user", "start", "Utilisateur : étudiant, professeur ou administrateur", 0, 0, width=220)
    page.add("pages", "ui", "Pages HTML rendues par Jinja2 (src/frontend/templates), CSS et JS vanilla", 1, 0)
    page.add("routes", "server", "routes/ : un module par espace (auth, student, teacher, admin, public, media…)", 2, 1)
    page.add("cli", "server", "Commandes flask : init-db, create-admin, create-student, announce-openings, deliver-notifications", 2, 2)
    page.add("security", "server", "security.py : classement des routes, role_required, 1er mot de passe, CSRF, taille des requêtes, en-têtes", 3, 1)
    page.add("services", "server", "services/ : imports, lecture des leçons, QCM, certificats, administration, tickets", 4, 1)
    page.add("teams", "disabled", "Microsoft Teams : envoi désactivé (deliver-notifications renvoie 0)", 4, 4, width=210)
    page.add("queries", "server", "queries/*.sql chargés par load_query (paramètres nommés), connexion get_connection", 5, 1)
    page.add("sqlite", "db", "SQLite epidev.db : 19 tables et des vues de progression", 5, 3)
    page.add("uploads", "db", "uploads/ : médias des cours, hors static/, servis par /medias/cours/<nom>", 4, 3)
    page.add("response", "ui", "Réponse : page HTML, redirection, PDF ou média", 6, 0)
    page.link("user", "pages")
    page.link("pages", "routes", "requête HTTP")
    page.link("routes", "security", "avant la vue")
    page.link("security", "services", "autorisé")
    page.link("services", "queries")
    page.link("queries", "sqlite", "lit / écrit", style="data")
    page.link("services", "uploads", "médias", style="data")
    page.link("cli", "services", style="alt")
    page.link("services", "teams", "désactivé", style="off")
    page.link("queries", "response", "résultat rendu")
    page.notes = [
        "Une seule application Flask, créée par create_app (src/wsgi.py).",
        "Aucun ORM : le SQL est écrit à la main, toujours paramétré.",
        "Le HTML des cours est assaini à l'import puis à chaque affichage.",
        "Lancement : flask --app src/wsgi run, ou docker compose up (conteneur non root, UID 1000, HEALTHCHECK sur /login).",
        "Contrôles de sécurité (hors Jira) : scripts/security-checks.sh et .github/workflows/ci.yml : tests, pip-audit, trivy, bandit, image Docker (doc technique §9).",
        "Tickets techniques : SCRUM-41 (logs), 42 et 54 (schéma), 43 et 46 (requêtes), 44 (SQLite), 47 (configuration), 50, 51 et 53 (commandes).",
    ]
    return page


def global_diagram() -> Diagram:
    """Assemble le diagramme global (parcours puis architecture).

    Returns:
        Le diagramme.
    """
    logger.debug("Global diagram assembled")
    return Diagram("parcours-global-epidev.drawio", [_journey_page(), _architecture_page()])
