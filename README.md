# EpiDev

Plateforme LMS (Learning Management System) avec un espace **étudiant**, un espace **professeur** et un espace **administrateur**.

> **État : version finale.** Les modules communs (`src/common/` : logs, chargement des requêtes SQL, connexion SQLite), l'application Flask (fabrique `create_app`, commandes `init-db` et `create-admin`), le schéma de la base (19 tables) et les requêtes des utilisateurs, des groupes, des cours, des leçons, des QCM, de l'avancement, des notes, des tableaux de bord, des certificats, des notifications et des tickets sont écrits et testés. Les pages lisent les données de la base. La connexion ouvre la session et chaque page privée n'est ouverte qu'à son rôle (contrôle côté serveur, niveau relu en base à chaque requête). L'administrateur crée les comptes étudiants et professeurs par import CSV, avec un bilan ligne par ligne (format : [documentation technique, §6.6](docs/documentation-technique.md#66-imports)). Un compte importé se connecte avec son mot de passe temporaire, puis doit choisir un mot de passe personnel (`/premier-mot-de-passe`) avant d'ouvrir une autre page. L'administrateur importe un cours depuis « Cours & groupes » : un fichier HTML et ses images PNG et vidéos MP4, contrôlés et assainis côté serveur, enregistrés en brouillon. Il importe ses QCM depuis un fichier JSON, dans un cours en brouillon ou publié qu'aucun élève n'a commencé ; les élèves qui ont accès à un cours publié sont notifiés (format et règles : [documentation technique, §6.6](docs/documentation-technique.md#66-imports)). L'administrateur attribue à chaque professeur ses groupes depuis « Cours & groupes », et toutes ses actions sont protégées par un jeton anti-CSRF (matrice des permissions : [documentation technique, §6.4](docs/documentation-technique.md#64-niveaux-daccès)). Un « Aperçu étudiant » en lecture seule, avec des données fictives (tableau de bord et « Mes cours », trois cours dans trois états), lui montre l'interface de l'élève sans changer de compte (`/admin/apercu-etudiant`). Il traite les tickets des étudiants et professeurs : répond, résout, puis peut archiver les tickets résolus sans en supprimer l'historique. Le professeur suit les seuls groupes qui lui sont attribués (élèves, cours, résultats), importe un cours pour ses groupes et suit ses propres demandes d'assistance (matrice : [documentation technique, §6.4](docs/documentation-technique.md#64-niveaux-daccès)). L'étudiant ne voit que ses cours, ses résultats, ses notifications et ses tickets, dont il lit les réponses de l'administrateur (matrice : [documentation technique, §6.4](docs/documentation-technique.md#64-niveaux-daccès)). L'étudiant passe les QCM ouverts de ses cours depuis « Mes cours » : une question par page, réponses enregistrées à chaque étape, score calculé par le serveur, correction détaillée après la soumission (règles : [documentation technique, §6.3](docs/documentation-technique.md#63-règles-métier)). Le tableau de bord étudiant affiche la prochaine étape de chaque cours et les résultats des QCM terminés. L'étudiant ouvre la page d'un cours (`/cours/<id>`) ou une leçon (`/lecons/<id>`) depuis le tableau de bord ou « Mes cours », lit son contenu (texte, images, vidéos) et la marque comme terminée : l'étape suivante, puis le QCM, s'ouvrent dans l'ordre du parcours (SCRUM-15, règles : [documentation technique, §6.3](docs/documentation-technique.md#63-règles-métier)).

## Fonctionnalités

| Espace | Ce qu'on peut y faire |
|---|---|
| Étudiant | Suivre des cours et des leçons, passer des QCM, consulter sa progression, obtenir et télécharger ses certificats en PDF (cours terminé à 100 % avec un QCM final réussi), recevoir des notifications, contacter l'assistance |
| Professeur | Suivre les groupes qui lui sont attribués par l'administrateur, consulter les résultats et la progression de ses élèves, importer des cours pour ses groupes, ouvrir et suivre ses tickets d'assistance |
| Administrateur | Gérer les utilisateurs (import CSV, réinitialisation du mot de passe d'un étudiant ou d'un professeur), les cours et groupes, importer un cours (un fichier HTML et ses médias PNG et MP4, créé en brouillon) et ses QCM (JSON, dans un cours brouillon ou publié qu'aucun élève n'a commencé, avec notification des élèves concernés), suivre les notes, répondre aux tickets, les archiver et les restaurer |

## Stack

| Couche | Technologie |
|---|---|
| Backend | Python ≥ 3.10, Flask |
| Templates | Jinja2 |
| Base de données | SQLite |
| Frontend | HTML, CSS, JavaScript (vanilla, sans librairie) |
| Tests et contrôles | pytest ; pip-audit, bandit et trivy en CI (voir « Contrôles de sécurité ») |

Détails et décisions en cours : [documentation technique, §2](docs/documentation-technique.md#2-stack-et-décisions).

## Arborescence

```
.
├── README.md
├── CLAUDE.md                  # consignes pour l'assistant IA
├── ai.yaml                    # contexte du projet pour les outils IA
├── requirements.txt           # dépendances d'exécution (seules installées dans l'image Docker)
├── requirements-dev.txt       # requirements.txt + outils de test (pytest, pytest-cov)
├── requirements-ci.txt        # requirements-dev.txt + outils de contrôle de la CI (pip-audit, bandit)
├── scripts/security-checks.sh # contrôles de sécurité : tests, dépendances, secrets, analyse statique, image Docker
├── .github/workflows/ci.yml   # workflow de CI (GitHub Actions) qui appelle ce script
├── pytest.ini                 # configuration de pytest
├── epidev-flow.drawio         # diagrammes de flux (architecture, requête HTTP, démarrage, parcours par rôle), à ouvrir avec draw.io
├── .env.example               # modèle du fichier .env (variables d'environnement, sans valeur)
├── .gitignore                 # fichiers ignorés par git (base, logs, .env…)
├── Dockerfile                 # image de l'application (Python 3.12, utilisateur non root, HEALTHCHECK)
├── .dockerignore              # fichiers exclus du contexte de build Docker (secrets, .git, .venv…)
├── compose.yaml               # lancement avec Docker (base et médias des cours dans ./data)
├── uploads/                   # médias des cours importés (créé au premier import, ignoré par git ; UPLOADS_PATH le déplace)
├── docs/
│   ├── documentation-technique.md
│   ├── documentation-utilisateur.md
│   ├── diagrammes/            # diagrammes draw.io des user stories (correspondance Jira)
│   └── rapport-ux-ui-lot3.md
├── src/
│   ├── backend/               # application Flask (fabrique, routes, contrôle d'accès, nettoyage HTML des leçons, commandes)
│   ├── common/                # code Python (logs, requêtes SQL, connexion SQLite)
│   ├── wsgi.py                # point d'entrée WSGI
│   └── frontend/              # interface rendue côté serveur (SSR)
│       ├── static/            # fichiers servis tels quels
│       │   ├── css/           # feuilles de style
│       │   ├── js/            # scripts JavaScript (navigation.js, theme.js, password-toggle.js, lecon.js, qcm.js)
│       │   ├── vendor/        # Basecoat UI 1.4.6 (CSS précompilé non modifié, licence MIT) et licence ISC de Lucide 1.93.0 (icônes de templates/components/icons.html)
│       │   └── img/           # logos et images
│       └── templates/         # pages HTML (Jinja2), dont la page d'un cours (cours.html) et la lecture d'une leçon (lecon.html)
│           └── components/    # composants réutilisables (menu, carte, badge…)
├── queries/                   # fichiers .sql appelés par le backend
│   ├── schema/                # création des tables (create_tables.sql)
│   ├── users/                 # requêtes sur les utilisateurs
│   ├── groups/                # requêtes sur les groupes
│   ├── courses/               # requêtes sur les cours
│   ├── assets/                # requêtes sur les médias des cours
│   ├── lessons/               # requêtes sur les leçons
│   ├── qcm/                   # requêtes sur les QCM et les tentatives
│   ├── progress/              # requêtes sur l'avancement des élèves
│   ├── results/               # requêtes sur les notes
│   ├── dashboard/             # requêtes des tableaux de bord (étudiant, professeur, administrateur)
│   ├── certificates/          # requêtes sur les certificats
│   ├── notifications/         # requêtes sur les notifications
│   └── tickets/               # requêtes sur les tickets d'assistance
└── tests/                     # tests pytest, rangés comme le code testé
    ├── common/                # tests de src/common/
    ├── backend/               # tests de src/backend/
    ├── queries/               # tests des requêtes (un fichier par dossier de queries/)
    ├── test_docker.py         # test de Dockerfile, compose.yaml et .dockerignore
    ├── test_ci.py             # test du workflow de CI et de scripts/security-checks.sh
    └── test_wsgi.py           # test de src/wsgi.py
```

`src/frontend/static/js/` contient les scripts du site : `navigation.js` (menu adaptatif des petits écrans, lien « Aller au contenu », confirmations `data-confirm`, état d'envoi `data-pending-label` des formulaires sensibles, tableaux défilants atteignables au clavier), `theme.js` (mode sombre des pages dont la CSP interdit les scripts en ligne), `password-toggle.js` (bouton « Afficher / Masquer » d'un mot de passe), `lecon.js` (lecture d'une leçon : focus sur la prochaine action après la validation) et `qcm.js` (focus sur la question affichée, choix gardés entièrement visibles au-dessus de la barre collée). L'interface utilise **Basecoat UI 1.4.6** (CSS précompilé, licence MIT, validé par l'équipe), copié sans modification dans `static/vendor/basecoat/1.4.6/` : ni React, ni Tailwind à compiler, ni CDN à l'exécution, et aucun script de Basecoat n'est chargé. `base.html` charge, dans l'ordre : `login.css` (réinitialisation et pied de page), la feuille de l'espace (`workspace.css` commune aux trois espaces, puis `student.css`, `teacher.css` ou `admin.css`), `ui.css` (menu adaptatif, focus, contrastes), Basecoat, `components.css` (extensions EpiDev des composants), la feuille d'une page publique, `theme.css` (couleurs, clair et sombre) puis `shell.css` (barre latérale, contenu, pied de page). Les modèles Jinja des composants sont dans `templates/components/ui.html`. Chaque espace a son gabarit (`layouts/student.html`, `teacher.html`, `admin.html`, `auth.html`) et sa feuille (`student.css`, `teacher.css`, `admin.css`, `auth.css`, `public.css`, après `workspace.css` pour les trois espaces connectés). Git ne suit pas les dossiers vides : c'est pour cela que `data/` contient un fichier vide `.gitkeep`, qui fait exister le dossier dès le clone. `epidev.db` (la base SQLite) et `data/epidev.db` (celle de Docker) ne sont pas dans le dépôt : elles sont créées en local et ignorées par git.

## Démarrage

Prérequis : Python ≥ 3.10 (vérifier avec `python3 --version`). Si le `python3` de la machine est plus ancien (Debian 11 : 3.9), installer une version récente (pyenv, par exemple, ou `uv venv --python 3.12` à la place de `python3 -m venv .venv`).

Linux / macOS :

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

Windows (PowerShell) :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
```

Si PowerShell refuse d'exécuter le script d'activation, lancer une fois :
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Lancer l'application en développement. La clé secrète de Flask se met dans un fichier `.env`, ignoré par git, que `flask` lit tout seul (à ne faire qu'une fois) :

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # à coller après SECRET_KEY= dans .env (32 caractères au moins : une clé plus courte empêche le démarrage)
flask --app src/wsgi init-db
flask --app src/wsgi create-admin
flask --app src/wsgi run --debug
```

Sous PowerShell : `Copy-Item .env.example .env` à la place de `cp`. Les deux premières commandes ne se font qu'une fois. `init-db` crée les tables de la base `epidev.db` (ignorée par git) : à relancer après un clonage, après avoir supprimé le fichier, ou après une mise à jour qui ajoute des tables (comme celles du limiteur de connexion) : elle ajoute les tables manquantes sans toucher aux données. `create-admin` crée le premier compte administrateur : elle demande l'e-mail, le prénom, le nom et le mot de passe (ou les lit dans les variables `ADMIN_*` du `.env`, pour le développement seulement). Comme tout compte à `must_change_password = 1`, cet administrateur devra choisir un nouveau mot de passe à sa première connexion (le mot de passe saisi ici sert de mot de passe temporaire). Détails : [documentation technique, §4.3](docs/documentation-technique.md#43-application-flask).

Les commandes `flask` et `pytest` se lancent avec l'environnement virtuel activé (`source .venv/bin/activate`). Une erreur `TypeError: unsupported operand type(s) for |` signifie que le Python utilisé est inférieur à 3.10 : l'environnement n'est pas activé, ou il a été créé avec un Python trop ancien.

Pour qu'aucun dossier `__pycache__` ne reste dans le dépôt après `pytest` ou `flask`, définir une fois la variable `PYTHONDONTWRITEBYTECODE=1` : `echo 'export PYTHONDONTWRITEBYTECODE=1' >> ~/.bashrc` (Linux / macOS, pour les nouveaux terminaux) puis `export PYTHONDONTWRITEBYTECODE=1` (pour le terminal actuel), ou `setx PYTHONDONTWRITEBYTECODE 1` (PowerShell, nouveaux terminaux). Sans elle, ces dossiers sont créés mais ignorés par git. `pytest.ini` désactive déjà `.pytest_cache`.

### Avec Docker

Docker évite les conflits de version de Python entre les membres de l'équipe : l'application tourne dans un conteneur, et sa base SQLite est dans le dossier `data/` de la machine, qui survit au conteneur. Il faut Docker Desktop (Windows, macOS) ou Docker Engine avec le plugin Compose (Linux) : la commande est `docker compose` (avec un espace). Testé sous Linux (WSL 2).

Premier lancement, depuis la racine du dépôt :

```bash
cp .env.example .env            # puis y renseigner SECRET_KEY (voir ci-dessous)
docker compose up --build -d    # construit l'image et lance l'application sur http://127.0.0.1:5000
docker compose exec epidev flask --app src/wsgi init-db        # une fois : crée les 19 tables
docker compose exec epidev flask --app src/wsgi create-admin   # une fois : premier administrateur
```

Sous PowerShell : `Copy-Item .env.example .env`, le reste est identique. Le dossier `data/`, où Docker écrit la base, est fourni par le dépôt (grâce à `data/.gitkeep`) : ne pas le supprimer, et ne jamais versionner son contenu (`.gitignore` l'ignore).

`SECRET_KEY` est une valeur secrète à générer, à coller après `SECRET_KEY=` dans `.env` (le fichier n'est jamais versionné). Sans Python installé, Docker suffit :

```bash
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_hex(32))"
```

Au quotidien :

```bash
docker compose up --build -d    # après chaque modification du code : il est copié dans l'image au build
docker compose logs -f epidev   # suivre les logs
docker compose down             # arrêter le conteneur : la base reste dans data/
```

Pour repartir d'une base vide (après un changement de schéma, `init-db` ne modifie pas les tables existantes, sauf la colonne du score des certificats qu'elle ajoute sans perte de données) : `docker compose down`, supprimer `data/epidev.db`, `docker compose up -d`, puis `init-db` et `create-admin`.

| Message ou symptôme | Cause et solution |
|---|---|
| `required variable SECRET_KEY is missing a value` | `.env` absent, ou `SECRET_KEY=` laissée vide : copier `.env.example` en `.env` et renseigner la clé. |
| `port is already allocated` ou `address already in use` | Le port 5000 est pris (c'est le cas sous macOS, où AirPlay l'utilise). Ajouter `EPIDEV_PORT=5001` dans `.env` : l'application est alors sur http://127.0.0.1:5001. |
| `Permission denied` en supprimant `data/epidev.db`, ou `unable to create file data/.gitkeep` au `git pull` (Linux ou WSL) | `data/` appartient à `root` : Docker l'avait créé avant que le dépôt ne le fournisse, ou il a été supprimé puis recréé par Docker. Le `chown` se fait **avant** le pull : `sudo chown "$(id -u):$(id -g)" data`, puis `git pull`. Si le pull a déjà échoué, git a laissé des fichiers à moitié écrits et refuse de recommencer (« Your local changes would be overwritten ») : sans modification personnelle en cours, `git reset --hard HEAD` puis `git clean -f .dockerignore`, puis le `chown`, puis `git pull`. |
| `unable to open database file`, `readonly database`, `Permission denied` ou erreur 503 à la connexion après la mise à jour | Le conteneur ne tourne plus en root : il écrit dans `data/` avec l'UID 1000. Si `data/` (ou `data/epidev.db`, `data/uploads/`) appartient à un autre compte, par exemple `root` après un ancien lancement : `sudo chown -R 1000:1000 data`, ou sans `sudo` : `docker run --rm -v "$PWD/data:/data" busybox chown -R 1000:1000 /data`. Le conteneur reste `healthy` dans ce cas (la vérification lit seulement `/login`) : tester une connexion. |
| `no such table` | La base est vide ou ancienne : lancer `init-db` (ou repartir d'une base vide, ci-dessus). |
| Tout le monde doit se reconnecter après la mise à jour | Normal, une seule fois : chaque session porte désormais une empreinte du mot de passe (révocation après une réinitialisation par l'administrateur) et les sessions ouvertes avant la mise à jour n'en ont pas. |
| Les certificats ne se délivrent pas, ou leur PDF répond 500 (`no such column: final_score_percent`) | La base a été créée avant le score figé des certificats : relancer `init-db`, qui ajoute la colonne sans toucher aux données (le message de l'erreur est dans les logs). |
| La connexion répond « La connexion est momentanément indisponible » (503) | La base n'a pas les tables du limiteur de connexion (base créée avant leur ajout) : relancer `init-db`, sans danger pour les données. |
| « Trop de tentatives de connexion » | Après 5 mauvais mots de passe pour un même compte depuis la même adresse (ou 30 pour une adresse, 10 pour un compte), la connexion attend jusqu'à 15 minutes. En Docker, toutes les connexions arrivent de la même adresse (passerelle Docker) : les limites par adresse deviennent communes à tous, sauf pour un navigateur qui s'est déjà connecté au compte (cookie d'appareil connu), qui garde son propre compteur. Les seuils se règlent dans `.env` (variables `LOGIN_*`, décrites dans `.env.example`). |
| La connexion réussit mais la page revient aussitôt à la connexion | `SESSION_COOKIE_SECURE=true` alors que l'application est servie en HTTP : le navigateur ne renvoie plus le cookie de session. Le laisser vide (ou `false`) en local ; ne le mettre à `true` qu'en HTTPS. |
| Le conteneur s'arrête tout de suite | Lire la cause avec `docker compose logs epidev`. `SECRET_KEY must be at least 32 characters long` : la clé du `.env` est trop courte (voir « Mettre à jour une installation existante »). |

La base de Docker (`data/epidev.db`) est distincte de celle du lancement local (`epidev.db`). Le conteneur lance `flask run`, le serveur de développement de Flask : c'est suffisant pour développer et pour la soutenance, mais pas pour accueillir de vrais utilisateurs. Détails et choix : [documentation technique, §4.3](docs/documentation-technique.md#43-application-flask).

## Mettre à jour une installation existante

Version du 15/12/2026 (démarche DevSecOps). Vérifié sur une copie de test, avec des données fictives et une copie de la base réelle ; la base, le `.env` et les médias existants ne sont jamais modifiés par la mise à jour elle-même, seulement par ces actions :

1. **`SECRET_KEY` : 32 caractères au moins.** Une clé plus courte arrête le démarrage (`RuntimeError`, clé jamais affichée). Mesurer la longueur sans l'afficher : `awk -F= '/^SECRET_KEY=/{print length($2)}' .env`. Si elle est trop courte, en générer une : `python -c "import secrets; print(secrets.token_hex(32))"` (64 caractères). Changer la clé déconnecte tous les utilisateurs, une fois.
2. **Docker : `data/` doit être inscriptible par l'UID 1000** (le conteneur ne tourne plus en root). Après un ancien lancement, `data/epidev.db` et `data/uploads/` appartiennent souvent à `root` : `sudo chown -R 1000:1000 data`, ou sans `sudo` : `docker run --rm -v "$PWD/data:/data" busybox chown -R 1000:1000 /data`. Sans cela : `attempt to write a readonly database`, erreur 503 à la connexion, import de cours impossible. Puis `docker compose up --build -d` : les comptes, cours et médias sont conservés (la base n'est ni recréée ni migrée ; `init-db` reste facultatif).
3. **Développeurs : `pip install -r requirements-dev.txt`** (`requirements.txt` ne contient plus pytest). Python ≥ 3.10.
4. **Sessions** : un cookie de session n'est plus accepté après 12 h ; les sessions ouvertes au moment de la mise à jour restent valides jusqu'à cette limite.
5. **Local** : `chmod 600 .env`. Le fichier `logs/epidev.log` existant passe en `0600` au prochain démarrage et garde son contenu ; l'adresse IP et la recherche de chaque requête ne sont plus journalisées.
6. **Vérifier** : une connexion réussie (le conteneur est `healthy` même si la base n'est pas inscriptible) et `docker compose logs epidev` sans erreur.

Retour arrière : relancer l'ancienne image ; un `data/` au nom de l'UID 1000 reste lisible et inscriptible par un conteneur root.

## Contrôles de sécurité

`scripts/security-checks.sh` lance les contrôles de la CI en local (bash : Linux ou WSL) : `tests`, `dependencies` (pip-audit), `secrets` (trivy), `sast` (bandit), `docker` (Dockerfile, image, démarrage du conteneur) ou `all`. Il faut `pip install -r requirements-ci.txt`, [trivy](https://trivy.dev) et Docker. Conditions d'échec, exceptions justifiées, outils à valider par l'équipe et réglages à faire sur le dépôt distant : [documentation technique, §9](docs/documentation-technique.md#9-sécurité-et-intégration-continue).

```bash
pip install -r requirements-ci.txt
scripts/security-checks.sh all
```

## Contribuer

Les commits sont **en anglais**, au format `type(portée): description`.

```
feat(qcm): add per-question timer
fix(auth): reject emails without a domain
```

Types : `feat`, `fix`, `refactor`, `docs`, `test`, `style`, `perf`, `chore`, `ci`, `revert`. Branches : `type/description-en-kebab-case`. Toutes les règles de code (docstrings, erreurs, logs) sont dans la [documentation technique, §7](docs/documentation-technique.md#7-conventions).

## Documentation

| Document | Contenu |
|---|---|
| [Documentation technique](docs/documentation-technique.md) | Stack, architecture, modèle de données, mots de passe et sécurité, conventions |
| [Documentation utilisateur](docs/documentation-utilisateur.md) | Guide d'utilisation des espaces étudiant, professeur et administrateur |
| [Rapport UX/UI du lot 3](docs/rapport-ux-ui-lot3.md) | Audit responsive, accessibilité et ergonomie : problèmes, corrections, mesures et limites |
| [queries/README.md](queries/README.md) | Règles d'écriture des fichiers `.sql`, schéma et requêtes existantes |
| [CLAUDE.md](CLAUDE.md) | Consignes pour l'assistant IA |
