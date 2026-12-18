# Documentation technique — EpiDev

> Document vivant. Quand une décision change, mettre à jour ce document, `README.md`, `ai.yaml` et `CLAUDE.md` dans le même changement.

## Sommaire

1. [Présentation](#1-présentation)
2. [Stack et décisions](#2-stack-et-décisions)
3. [Arborescence](#3-arborescence)
4. [Socle technique](#4-socle-technique)
5. [Fonctionnalités](#5-fonctionnalités)
6. [Modèle de données](#6-modèle-de-données)
7. [Conventions](#7-conventions)
8. [Tests](#8-tests)
9. [Sécurité et intégration continue](#9-sécurité-et-intégration-continue)

---

## 1. Présentation

EpiDev est un LMS (Learning Management System) avec trois espaces : **étudiant**, **professeur** et **administrateur**.

Il couvre :

- l'authentification (connexion, première connexion avec changement de mot de passe, mot de passe oublié) ;
- les cours organisés en leçons, chacun validé par un QCM final obligatoire ;
- les QCM sans limite de temps, avec correction détaillée ;
- le suivi de progression et les certificats PDF ;
- les notifications ;
- l'assistance par tickets ;
- le suivi des groupes et des résultats par les professeurs ;
- l'import d'utilisateurs (CSV, seul moyen de créer des comptes) et de cours (un fichier HTML par cours et ses images PNG et vidéos MP4, créé en brouillon ; QCM final en JSON, à venir).

Source : 22 maquettes (3 authentification, 9 étudiant, 7 administrateur, 3 professeur).

---

## 2. Stack et décisions

### 2.1 Stack retenue

| Couche | Technologie | Rôle |
|---|---|---|
| Langage | Python ≥ 3.10 | 3.10 requis pour `match/case` et les annotations `X \| None` |
| Backend | Flask ≥ 3.1 | Routes et sessions (WSGI, synchrone) |
| Configuration locale | python-dotenv ≥ 1.0 | La commande `flask` lit le fichier `.env` (ignoré par git) ; `.env.example` en est le modèle |
| Templates | Jinja2 | HTML rendu côté serveur, échappement automatique (installé avec Flask) |
| Base de données | SQLite | Module `sqlite3` de la bibliothèque standard ; ouverte par `common/database.py` |
| Accès aux données | Fichiers `.sql` | Dans `queries/`, chargés par `common/data_query.py` |
| Logs | `logging` | Bibliothèque standard, configuré dans `common/logger.py` |
| Frontend | HTML, CSS, JavaScript | Rendu côté serveur (SSR) : pages Jinja2 dans `templates/`, CSS et JavaScript « vanilla » (sans librairie) servis depuis `static/` |
| Tests | pytest ≥ 9.0.3, pytest-cov | Configuré dans `pytest.ini` ; `requirements-dev.txt` (hors image Docker) |
| Contrôles de sécurité | pip-audit, bandit, trivy (outils de CI, proposés, à valider par l'équipe) | `scripts/security-checks.sh` et `.github/workflows/ci.yml` ; hors application et hors image (§9) |

### 2.2 Décisions prises

| Sujet | Choix | Date |
|---|---|---|
| Démarche DevSecOps (audit défensif, corrections, CI) | Audit du code et de la configuration : aucune faille d'autorisation, de CSRF, de SQL ni de XSS ; huit écarts corrigés (plafond de taille des requêtes, image Docker en root avec pytest vulnérable, en-têtes et cache des pages privées, durée de session, longueur de `SECRET_KEY`, journal d'accès, droits des journaux, mots de passe de `create-admin`). Dépendances séparées : `requirements.txt` (exécution, seul installé dans l'image), `requirements-dev.txt` (tests, pytest ≥ 9.0.3 : CVE-2025-71176) et `requirements-ci.txt` (outils de CI). Contrôles de CI dans `scripts/security-checks.sh`, appelé par `.github/workflows/ci.yml`. Détail et réglages du dépôt distant : §9 | 2026-12-15 |
| Framework backend | Flask | 2026-10-20 |
| Moteur de templates | Jinja2 | 2026-10-20 |
| Base de données | SQLite | 2026-10-20 |
| Fichier de la base | `epidev.db` à la racine du dépôt, créé à la première connexion et ignoré par git | 2026-10-22 |
| Chemin de la base | Variable d'environnement `DATABASE_PATH` (facultative), lue par `create_app` dans `app.config["DATABASE"]` ; vide ou absente, la base reste `epidev.db` à la racine du dépôt. Elle sert à placer la base dans un volume Docker | 2026-10-28 |
| Déploiement | Docker, pour éviter les conflits de version de Python entre les membres de l'équipe (revue de mi-parcours) : `Dockerfile` (Python 3.12, copie `src/` et `queries/`), `.dockerignore` (garde `.env`, `.git`, `.venv`, `data/`, les tests et les docs hors du contexte de build) et `compose.yaml` (service `epidev`, port publié sur `127.0.0.1` (5000 par défaut, réglable avec `EPIDEV_PORT`), `SECRET_KEY` obligatoire lue dans `.env`, base dans le dossier monté `./data`). Serveur : `flask run`, le serveur de développement de Flask | 2026-10-28 |
| Docker : rester simple | Le projet est scolaire : pas de vrais utilisateurs ni de forte charge. On garde donc le `Dockerfile` avec Flask et un seul `compose.yaml`, adaptés au développement en équipe et à la soutenance. Gunicorn, un reverse proxy HTTPS (Caddy), le mode WAL de SQLite et une configuration de production séparée ont été étudiés puis écartés pour l'instant (voir « Limites connues » en 4.3) | 2026-10-29 |
| Application Flask | Fabrique `create_app()` dans `src/backend/`, point d'entrée `src/wsgi.py`. La `SECRET_KEY` est lue dans l'environnement, sans valeur par défaut | 2026-10-23 |
| Commande `init-db` | `flask --app src/wsgi init-db` (définie dans `backend/cli.py`) crée les tables avec `create_schema()` ; elle peut être relancée sans danger | 2026-10-26 |
| Commande `create-admin` | `flask --app src/wsgi create-admin` (définie dans `backend/cli.py`) crée le premier compte administrateur : les comptes ne se créent que par import CSV, mais il faut déjà un administrateur pour importer. Valeurs lues dans les variables `ADMIN_*` du `.env` (facultatives), sinon saisies au clavier | 2026-10-26 |
| Pages (routes) | Une seule application, celle de `create_app`. Les vues sont des fonctions des modules de `backend/routes/`, ajoutées par `register_routes(app)` avec `app.add_url_rule` ; les noms de routes sont ceux qu'utilisent les gabarits dans `url_for`. Les pages d'information sont des gabarits HTML de `src/frontend/templates/informations/`. L'ancien `backend/app.py` (deuxième application Flask) est supprimé | 2026-10-27 |
| Découpage des routes | Revue de mi-parcours : `routes.py` (399 lignes) mélangeait tous les espaces. Il devient le paquet `backend/routes/`, un module par espace (`auth`, `student`, `public` ; `teacher` et `admin` s'ajouteront avec leurs pages). Les messages des formulaires passent dans `backend/messages.py` et les données de démonstration dans `backend/demo_data.py` | 2026-10-28 |
| Pages d'information | Un texte de page est du HTML, pas du Python : le dictionnaire `information_pages.py` (400 lignes de texte) est remplacé par un gabarit par page dans `templates/informations/`, sur un `layout.html` commun qui affiche enfin le titre et l'introduction. Coordonnées de l'éditeur des mentions légales : « à définir avant la mise en production » | 2026-10-28 |
| Variables d'environnement | `python-dotenv` : `flask` lit le fichier `.env` à la racine (ignoré par git). `.env.example`, versionné et sans valeur, sert de modèle | 2026-10-23 |
| JavaScript et CSS | Vanilla : aucune librairie ni étape de compilation. Les couleurs sont des variables CSS, pour le mode sombre | 2026-10-22 |
| Interface adaptative (lot UX/UI) | Aucune librairie ajoutée. `static/css/ui.css`, chargé avant le design system par `base.html`, remplace la barre latérale par une barre supérieure à menu sous 1025 px (`js/navigation.js`, repli sans JavaScript dans `ui-nojs.css`), harmonise les en-têtes, les tableaux (défilement localisé, colonnes visibles ; les tableaux marqués `table-stack` — liste des utilisateurs, bilan d'import CSV, page du mot de passe réinitialisé, notes et résultats — deviennent des fiches « libellé / valeur » (`data-label`) sous 701 px, pour que le mot de passe temporaire et les boutons d'action ne se cachent pas hors écran) et les zones tactiles (44 px), impose un focus visible et assombrit en thème clair le gris et le bleu du texte pour atteindre le contraste AA (4,5:1). Les icônes sont des SVG en ligne (`components/icons.html`). Les confirmations passent par l'attribut `data-confirm` (plus de gestionnaire `onsubmit`) et les pages à CSP stricte (aperçu d'un cours, modification d'une leçon) chargent le mode sombre par `js/theme.js` au lieu du script en ligne de `base.html`. Aucune route, requête ni règle d'accès modifiée | 2026-11-29 |
| Design system (refonte du front, validée par l'équipe) | **Basecoat UI 1.4.6** (`basecoat-css`, licence MIT, sans dépendance d'exécution), en CSS précompilé seul. Source : `https://cdn.jsdelivr.net/npm/basecoat-css@1.4.6/dist/basecoat.cdn.min.css`, copiée **sans modification** dans `src/frontend/static/vendor/basecoat/1.4.6/basecoat.cdn.min.css` (324 458 octets, SHA-256 `4f9564428a1555419a247fd73239f80da580f6ad33cb4976a3e7ea9f67f246af`, vérifié par `tests/backend/test_frontend.py`) avec sa licence (`LICENSE.txt`, en `.txt` car `.dockerignore` exclut `**/*.md`). Ni React, ni Radix, ni compilation Tailwind, ni CDN à l'exécution, et **aucun script Basecoat** n'est chargé (les composants utilisés sont de pur CSS) ; thème de la distribution : « Vega » (défaut). **Montée de version** : télécharger le nouveau fichier, créer le dossier de la nouvelle version, mettre à jour le lien de `base.html`, l'empreinte et le test, supprimer l'ancien dossier, puis revoir les pages (le préflight Tailwind de Basecoat modifie listes, titres, bordures et images). **Ordre de chargement** (`base.html`) : `login.css` (qui déclare `@layer properties, theme, base, components, utilities;` en premier et place sa réinitialisation `*`/`a` dans `@layer base`), la feuille de l'espace, `ui.css`, Basecoat, `components.css`, la feuille d'une page publique, `theme.css` puis `shell.css`. Le CSS d'EpiDev n'est dans aucune couche : il l'emporte sur Basecoat. `theme.css` surcharge les jetons de Basecoat (`--background`, `--primary`, `--muted`, `--border`, `--input`, `--ring`, `--radius`…, clair et sombre) et ajoute les jetons d'EpiDev (`--success`, `--warning`…) ; police sans empattement du système. **Mode sombre** : la classe `dark` de `<html>` (lue par Basecoat) **et** `dashboard-dark` de `<body>` (feuilles héritées) ; la clé `epidev-theme` de `localStorage` est conservée (sans choix enregistré, le thème suit `prefers-color-scheme`, le choix manuel l'emporte), les pages publiques restent claires. Les gabarits des trois espaces posent `early_theme` : un petit script en ligne (bloc `theme_early` de `base.html`, haché par `base_layout_script_hashes`) applique `dark` avant l'affichage du contenu, sans quoi une page sombre s'affichait d'abord en clair ; les deux pages dont la CSP interdit tout script en ligne (aperçu d'un cours, modification d'une leçon) vident ce bloc et gardent `js/theme.js`. Les macros Jinja (`components/ui.html`) écrivent le balisage de Basecoat sans gestionnaire en ligne ni `style=` (la CSP des pages d'une leçon, d'un aperçu et de la modification d'une leçon les interdit) : une boîte de dialogue s'ouvre par `data-dialog-open` (`navigation.js`, `<dialog>` natif, focus rendu à l'ouvreur), une progression est un `<progress>` natif. Les `url(data:…)` des icônes de Basecoat (case, bouton radio, liste déroulante) sont bloqués par ces CSP : ces pages n'ont ni liste déroulante ni case à cocher. La barre latérale de Basecoat n'est pas utilisée (celle d'EpiDev, `shell.css`). Un `form` placé directement dans une `card` n'est pas rempli par Basecoat (seuls `div` et `section` le sont) : il prend `form-grid` ou son propre retrait. Gabarits : `layouts/student.html` (`workspace.css` puis `student.css`), `teacher.html` (`workspace.css` puis `teacher.css`), `admin.html` (`workspace.css` puis `admin.css`) et `layouts/auth.html` (`auth.css`) ; les pages d'information et d'erreur étendent `base.html` avec `public.css`. Les motifs communs à l'espace connecté (cartes de cours, indicateurs, liste de tickets, barre d'outils, contenu des leçons) sont dans `workspace.css`, chargé par les trois gabarits d'espace ; `student.css` ne garde que ce qui est propre à l'élève (une règle dont les classes ne servent que dans les gabarits de l'élève y va, sinon elle va dans `workspace.css`). Les couleurs fixes des feuilles héritées `login.css` et `ui.css` passent par les variables `--palette-*` (déclarées dans `login.css`) : aucune couleur littérale hors des déclarations de variables, ce que `tests/backend/test_frontend.py` vérifie pour toutes les feuilles. Les classes d'EpiDev évitent celles de Basecoat (`card-body`, `page-heading`, `breadcrumb-current`…). Contrastes AA vérifiés (texte 4,5:1, bordures de champs 3:1). Aucune route, requête ni règle d'accès modifiée | 2026-12-14 |
| Rendu des pages | Côté serveur (SSR) avec Jinja2 ; frontend organisé en `static/` et `templates/` | 2026-10-20 |
| Niveaux d'accès | Trois niveaux : élève 0, professeur 1, administrateur 2, colonne `users.level` limitée à ces valeurs | 2026-10-20 |
| Contrôle d'accès (SCRUM-39) | Chaque vue privée porte `@role_required(UserLevel.…)` (`backend/security.py`) : sans session, redirection vers `/login` ; avec un autre niveau, erreur 403 et page `403.html`, avec un lien vers le tableau de bord de l'utilisateur. Le niveau est **relu en base à chaque requête** (`services/users.py`, `find_session_user`, qui vérifie aussi que la session a été ouverte avec le mot de passe actuel : voir « Réinitialisation du mot de passe par l'administrateur ») : la session (cookie signé) contient une copie du niveau, de l'e-mail et du nom faite à la connexion, qui n'est jamais utilisée pour décider, donc un compte rétrogradé, promu ou supprimé est pris en compte dès la requête suivante. Le contrôle précède la vue : aucune lecture ni écriture n'a lieu quand l'accès est refusé. Chaque espace n'est ouvert qu'à son rôle, administrateur compris ; l'assistance est séparée (`/assistance` pour les étudiants, `/professeur/assistance` pour les professeurs). Une route ni publique (`PUBLIC_ENDPOINTS`) ni protégée est refusée en 403 : un oubli de décorateur ne l'ouvre pas à tous | 2026-11-24 |
| Structure d'un cours | Leçons + un QCM final obligatoire ; le cours est validé par la réussite du QCM | 2026-10-20 |
| Tentatives de QCM | Illimitées, meilleure note retenue | 2026-10-20 |
| Création des comptes | Import CSV par l'administrateur uniquement, pas de création de compte libre | 2026-10-20 |
| Import CSV des utilisateurs (SCRUM-9) | Page `/admin/utilisateurs/import`, réservée aux administrateurs (`@role_required(UserLevel.ADMIN)`). Logique dans `services/user_import.py`. Import partiel : les lignes valides sont créées dans une seule transaction, les autres refusées avec leurs motifs ; un fichier mal formé est refusé en entier. Groupe d'un étudiant obligatoire et déjà existant (l'import ne crée pas de groupe), pas de groupe pour un professeur, niveau 2 refusé, toutes les lignes d'un e-mail répété dans le fichier refusées (aucune occurrence choisie arbitrairement). Ces trois règles sont validées par le responsable de SCRUM-9. Mot de passe temporaire affiché une seule fois, `must_change_password = 1` (le changement est ensuite imposé par SCRUM-12, ligne suivante). Pas de jeton CSRF sur cette page (voir 6.7). Format et limites : voir 6.6 | 2026-11-25 |
| Premier mot de passe (SCRUM-12) | Tant que `users.must_change_password = 1`, un compte, quel que soit son rôle, n'ouvre que `/premier-mot-de-passe` (vues `first_password` et `submit_first_password`, `routes/auth.py`) et `/logout` : `role_required` redirige toute autre page privée vers ce formulaire, avant la vue et même pour un rôle qui aurait reçu un 403. L'état est **relu en base à chaque requête**, jamais lu dans la session : une valeur ajoutée à la main dans le cookie ne débloque rien. La connexion redirige directement vers le formulaire. Règles du mot de passe (`backend/password_policy.py`) : confirmation identique, 10 caractères au moins et 128 au plus, au moins une lettre et un chiffre, différent du mot de passe temporaire ; aucune autre contrainte (pas de majuscule ni de symbole imposés). Enregistrement par `set_first_password` (`services/users.py`) : hash `generate_password_hash`, puis une seule requête `users/update_user_first_password` qui remplace le hash **et** met `must_change_password` à 0 (atomique ; elle ne passe que si le compte attend encore son premier mot de passe et si le hash lu n'a pas changé entre-temps). Le compte modifié est celui de la session, jamais un identifiant venu du formulaire. Un compte déjà initialisé qui ouvre l'adresse est renvoyé vers son tableau de bord, sans écriture : le formulaire ne permet pas de changer un mot de passe sans connaître l'ancien. Protection CSRF de ce formulaire par un jeton maison (`security.py`), voir 6.7. Seuils de longueur et règle lettre + chiffre choisis pour ce ticket : à valider par l'équipe | 2026-11-25 |
| Format d'import des QCM | Fichier JSON | 2026-10-20 |
| Certificats (SCRUM-34, A03, **critères Jira à vérifier**) | Règle appliquée par `services/certificates.py` ; SCRUM-34 (« génération de certificats PDF ») existe, mais ses critères d'acceptation n'ont pas pu être relus depuis le dépôt : la règle ci-dessous reste à confirmer contre eux : un certificat est délivré **une seule fois** (`UNIQUE (user_id, course_id)`) à un élève pour un cours **terminé à 100 %** (tous les blocs faits : leçons terminées, QCM réussis au seuil de chacun, meilleure note retenue) **dont le dernier bloc est un QCM final réussi** (décision du 20/10 : un cours se valide par son QCM final ; un cours sans QCM final ne délivre donc aucun certificat, point à trancher, voir 6.3). Il est délivré dès que la dernière étape est faite, sinon au prochain affichage du tableau de bord, de « Ma progression » ou de « Mes certificats » (rattrapage des cours déjà terminés), avec une notification `certificate`. Il n'est jamais retiré : une nouvelle tentative, une modification du cours ou sa dépublication n'y changent rien, et le meilleur score au QCM final est figé à la délivrance (`certificates.final_score_percent`). Contenu du PDF (contrat de `certificates/get_certificate_by_id`) : numéro `CERT-001`, élève, cours, date de délivrance (heure de Paris), meilleur score au QCM final. PDF écrit sans dépendance (`backend/certificate_pdf.py`) : aucune librairie PDF n'est choisie | 2026-11-29 |
| Réinitialisation du mot de passe par l'administrateur (A09) | Procédure déjà prévue au 4.4 (« nouveau mot de passe temporaire »), sans e-mail (aucun canal d'e-mail n'est choisi). C'est une **solution de repli** : elle ne réalise pas SCRUM-18 (réinitialisation autonome par l'utilisateur, avec jeton sécurisé), qui reste ouverte. `POST /admin/utilisateurs/reinitialiser-mot-de-passe` (administrateur, CSRF) : mot de passe aléatoire (`secrets.token_urlsafe(12)`), seul son hash est écrit avec `must_change_password = 1` (`users/update_user_temporary_password`), affiché **une seule fois** dans la réponse du POST (`no-store`), jamais par flash, adresse, journal ni notification. Seuls les comptes de la page « Utilisateurs » (élèves, professeurs) sont réinitialisables : jamais un administrateur, donc jamais le sien. Le compte retombe dans SCRUM-12 ; le changement de hash révoque ses cookies d'appareil connu. **Révocation des sessions** : à la connexion, la session reçoit `credential`, HMAC-SHA256 du `password_hash` avec une clé dérivée de `SECRET_KEY` (`services/users.session_credential`, usage `epidev-session-credential`, distinct des clés du limiteur) ; ni le hash ni le mot de passe ne sont dans le cookie. À chaque requête, `get_current_user` (`find_session_user`) compare en temps constant cette empreinte à celle du hash actuel : après une réinitialisation (ou un premier mot de passe choisi dans un autre navigateur), toutes les sessions déjà ouvertes du compte sont vidées et redirigées vers `/login`, quelle que soit l'action (lecture, formulaire avec son jeton CSRF, premier mot de passe). Une session sans empreinte (ouverte avant ce contrôle) est refusée de même : **au déploiement, chaque utilisateur se reconnecte une fois**. Le premier mot de passe n'est enregistré que si le hash remplacé est celui de la session (`set_first_password(…, expected_credential)`, issue `SESSION_REVOKED`) : une réinitialisation arrivée pendant la requête l'emporte. La session qui choisit son mot de passe est rattachée au nouveau hash (`renewed_session_credential`) ; les autres comptes ne sont pas touchés. Limite : un double clic sur « Enregistrer mon mot de passe » peut déconnecter le navigateur (le second envoi porte l'ancienne empreinte) ; rien n'est écrit et le nouveau mot de passe fonctionne | 2026-11-29 |
| Import d'un QCM (SCRUM-14) | Page `/admin/qcm/import`, réservée aux administrateurs ; logique dans `services/quiz_import.py`, aperçu dans `services/quiz_preview.py`. Le format JSON est appliqué strictement : champs inconnus, types inattendus, valeurs vides, doublons et références ambiguës sont refusés, jamais corrigés. Tout ou rien : au moindre problème, aucune question n'est enregistrée, et le bilan situe chaque erreur (question, champ, élément). **Règle du 29/11** (correction de l'intégrité pédagogique, remplace l'autorisation du 28/11 dans un cours déjà commencé) : import autorisé dans un brouillon ou un cours publié **qu'aucun élève n'a commencé** (aucune leçon terminée, aucune tentative de QCM), refusé sinon ; les élèves qui ont accès à un cours publié reçoivent une notification `quiz_added`. Le **titre reste unique** dans le cours et aucun QCM existant n'est remplacé. Pas d'écran professeur. Détails : 6.6 | 2026-11-28 |
| Passage d'un QCM (SCRUM-16) | Pages élève `/qcm/<id>` (présentation), `/qcm/<id>/questions/<n>` (une question par page), `/qcm/<id>/terminer` (récapitulatif et soumission) et `/qcm/tentatives/<id>` (résultat et correction), réservées aux étudiants ; logique dans `services/quiz_attempts.py`, sur les requêtes `qcm/*_and_user` existantes. Les réponses sont enregistrées en base à chaque question (reprise après rechargement, plusieurs onglets, retour en arrière sans perte) ; score et réussite calculés par le SQL à la soumission. Pas de page de lecture de leçon (SCRUM-15) : l'accès passe par la liste « QCM du cours » ajoutée aux cartes de « Mes cours ». Aucune migration : le schéma gérait déjà le choix multiple, `is_retakable` et le seuil figé. Détails : 6.3 | 2026-11-26 |
| Lecture et validation des leçons (SCRUM-15) | Pages élève `/cours/<id>` (parcours du cours), `/lecons/<id>` (lecture) et `POST /lecons/<id>/terminer` (validation), réservées aux étudiants ; logique dans `services/lesson_reading.py`, sur les requêtes et vues élève existantes (aucune migration, aucune nouvelle requête). Jira inaccessible : critères repris de la documentation (maquette « Lecture de leçon », règles 6.2 et 6.3, contrat SCRUM-15 de 6.6), sans critère inventé. Validation **manuelle** par le bouton « Terminer la leçon » (ouvrir une leçon ne la termine pas) ; une validation par élève et par leçon (clé primaire, `ON CONFLICT DO NOTHING`), jamais annulée par l'interface. Le bouton « Commencer le cours » ou « Reprendre la leçon » du tableau de bord et de « Mes cours » (liens `#` relevés par l'audit E2E, renommés le 16/12/2026) mènent à la prochaine étape du cours, « Revoir le cours » à la page du cours quand tout est fait (voir la ligne suivante pour la réunion avec la version de Louann). Aucune règle de certificat ajoutée. Détails : 6.3 | 2026-11-28 |
| Réunion des deux versions de SCRUM-15 | Deux implémentations coexistaient : celle de Louann, poussée sur `develop` (`2883316`, puis le parcours de « Mes cours » `e606f36` et `917f0b9`), et celle de la branche `feature/student-lesson-reading`. Décision du 2026-11-29 (option 3) : une seule implémentation par fonctionnalité. **Route canonique `/lecons/<id>`** (endpoints `lecon` et `submit_lesson_completion`) : l'espace élève n'a pas de préfixe (`/tableau-de-bord`, `/mes-cours`, `/qcm/<id>`), `/etudiante/` n'était utilisé nulle part ailleurs. Les anciennes adresses `/etudiante/lecons/<id>` (GET, endpoint `student_lesson`) et `/etudiante/lecons/<id>/terminer` (POST, `complete_student_lesson`), déjà publiées dans `master`, répondent **308** vers les routes canoniques : la méthode et le corps sont gardés, le jeton CSRF est vérifié et la leçon écrite une seule fois, par la vue canonique. **Remplacés** : les vues `show_student_lesson` et `complete_student_lesson` et le gabarit `student/lesson.html` (par `show_lesson`, `submit_lesson_completion`, `lecon.html` : CSP, sommaire, validation idempotente, PRG vers la leçon), le calcul Python `_get_course_resume_target` de « Mes cours » et le calcul `_first_step_to_do` de la page du cours (par la requête `dashboard/list_next_steps_by_student`, désormais seule règle de prochaine étape), le choix de reprise par `progress/get_step_to_resume_by_user` (requête gardée, sans consommateur, comme avant SCRUM-15). **Gardés** de Louann : le tableau de bord (requêtes `dashboard/` et `users/get_student_by_id`, prochaine étape par carte, scores dans « Activité récente »), le parcours des leçons dans « Mes cours » (`lessons/list_lesson_progress_by_user`) ; `dashboard/get_last_completed_lesson_by_student` renvoie en plus `course_id`. Le tableau de bord ne passe plus qu'une fois `prochaine_etape` au gabarit (la fusion brute la passait deux fois : `TypeError`, erreur 500) | 2026-11-29 |
| Permissions de l'administrateur (SCRUM-36) | Les droits existants sont gardés (`role_required`, `ACCESS_RULES`, SCRUM-39), sans second système. Toutes les mutations administrateur exigent le jeton CSRF (décorateur `csrf_protected`, 400 sinon) ; les messages de résultat passent par `flash` au lieu de l'adresse (plus de faux message par lien piégé) ; les identifiants d'adresse de plus de 18 chiffres répondent 404 (convertisseur `int` borné) ; les vues admin lisent la base configurée (`DATABASE_PATH`) ; les écritures passent par `services/administration.py` (requêtes dans `queries/`, une transaction). Ajout de l'attribution et du retrait des groupes d'un professeur (désigné par son `public_id`), nécessaire à la règle « un professeur ne voit que les groupes attribués par l'administrateur ». Deux décisions confirmées par l'équipe le 27/11 : l'administrateur attribue et retire les groupes d'un professeur ; ses messages passent par `flash` au lieu de `?success=` et `?error=`. Matrice : 6.4 | 2026-11-27 |
| Permissions du professeur (SCRUM-37) | Décisions Jira du 27/10/2026 : le professeur ne voit que les groupes que l'administrateur lui attribue (seul l'administrateur attribue ou retire un groupe) et leurs seuls élèves, sans e-mail ; il importe un cours HTML et ses médias pour un ou plusieurs de ses groupes, par la page et le service de SCRUM-13 (`routes/course_import_page.py`, `services/course_import.py`), le cours restant un brouillon publié par l'administrateur ; il crée ses tickets et ne lit que les siens, réponses de l'administrateur comprises, sans pouvoir y répondre en administrateur ni les résoudre (`tickets/insert_ticket` accepte désormais le niveau 1). Aucun droit de modification des cours ou des QCM. **Décisions confirmées par l'équipe le 2026-11-27** : (1) un cours importé par un professeur reste en brouillon jusqu'à sa publication par un administrateur ; (2) le professeur crée ses tickets et lit les réponses de l'administrateur, sans pouvoir répondre lui-même ; (3) la visibilité des brouillons suit pour l'instant les groupes attribués : un professeur voit tout cours, brouillon compris, attribué à l'un de ses groupes, qu'il l'ait importé ou non (aucune règle de propriété d'un cours par son importateur). Corrections issues des tests de bout en bout : redirection 303 après la création d'un ticket (plus de doublon au rechargement) et bandeau de statut du détail d'un ticket. Matrice : 6.4 | 2026-11-27 |
| Permissions de l'étudiant (SCRUM-38) | Les droits existants sont gardés (`role_required`, vues SQL `student_courses` et `student_course_steps`, contrôles de SCRUM-16), sans second système. L'assistance de l'élève rejoint celle du professeur : page commune `routes/support_page.py` (`SupportSpace`) sur le service `support_tickets.py` (requêtes de `queries/tickets/`, plus de SQL dans la vue) ; création protégée par le jeton CSRF (`csrf_protected`), catégorie limitée à celles du formulaire de l'espace, Post/Redirect/Get (303) ; détail `/assistance/<id>` avec les réponses de l'administrateur, propriété vérifiée en SQL (404 sinon). Les vues de l'élève lisent l'identifiant du compte relu par `role_required` (`_current_student_id`) au lieu de revérifier `session["user_level"]`. Matrice : 6.4 | 2026-11-27 |
| Progression des leçons | Table `lesson_completions` (leçons terminées) ; les statuts sont calculés, pas stockés | 2026-10-20 |
| Durée d'un QCM | Aucune limite de temps (pas de chronomètre) | 2026-10-22 |
| Import d'un cours (SCRUM-13) | Page `/admin/cours/import`, réservée aux administrateurs ; logique dans `services/course_import.py`. Formulaire (titre, description, catégorie, groupes) + un fichier HTML (texte du cours) + ses médias, envoyés à part (PNG et MP4 seulement). Chaque leçon est une balise `<section data-lesson="Titre">` (sans ces balises, le fichier forme une seule leçon). **Tout ou rien** : au moindre fichier refusé, rien n'est créé et le bilan donne les motifs de chaque fichier. Le cours est créé **en brouillon** (`courses.is_published = 0`), sans publication ni notification : il se publie ensuite avec le bouton existant de « Cours & groupes ». Ce ticket remplace la décision du 27/10 « pas d'étape de publication », qui contredisait déjà le schéma (`is_published`, 0 par défaut) et les §6.3 et 6.6. L'import par un professeur est ouvert par SCRUM-37 (`/professeur/cours/import`, ses groupes seulement). Détails, limites et sécurité : 6.6 | 2026-11-25 |
| Médias des cours (SCRUM-13) | Fichiers PNG (images) et MP4 (vidéos) envoyés avec le cours, jamais stockés dans SQLite : rangés sur le disque sous un nom aléatoire dans `<UPLOAD_FOLDER>/courses/<id du cours>/` et décrits dans `course_assets`. `UPLOAD_FOLDER` vient de la variable `UPLOADS_PATH` (par défaut `uploads/` à la racine du dépôt, ignoré par git ; `/app/data/uploads` avec Docker, dans le volume monté). Le dossier est hors de `static/` : un média n'est servi que par la route `/medias/cours/<nom>`, qui vérifie le droit de l'utilisateur. Aucune référence externe (lien `https://` dans `<img>`, `<iframe>` YouTube) n'est acceptée pour l'instant. JPG, JPEG et WebP ne sont pas activés (pas encore validés fonctionnellement) | 2026-10-22, revu le 2026-11-25 (SCRUM-13) |
| Assainissement du HTML des cours (SCRUM-13) | Sans nouvelle dépendance : assainisseur par **liste blanche** écrit sur `html.parser` (bibliothèque standard), dans `backend/course_html.py`. Le HTML est entièrement réécrit à partir des seules balises et attributs autorisés, avec un échappement systématique du texte et des valeurs (pas de filtrage par expression régulière). Il est assaini à l'import (stocké propre) puis une seconde fois à l'affichage. Conçu pour résister au XSS (sortie reconstruite à partir des seuls jetons autorisés, texte et valeurs ré-échappés, aucune balise de contenu brut ni étrangère autorisée) et vérifié par un audit `html5lib` en revue de code, sans faille connue ; ce n'est pas une garantie d'invulnérabilité : un assainisseur maison n'a ni l'historique ni la maintenance d'une bibliothèque spécialisée. **Décision de l'équipe (2026-11-26)** : il est conservé provisoirement, sans nouvelle dépendance. `nh3` (liaison Python d'ammonia/html5ever, analyse identique à celle des navigateurs, maintenue) est **recommandé** pour une future amélioration de sécurité, en défense en profondeur ; le découpage en leçons et le relevé des médias garderaient `html.parser` (voir 6.6) | 2026-11-25, revu le 2026-11-26 |
| Cours et utilisateurs | Pas de tags sur les cours, pas de statut Actif / Invitée sur les utilisateurs | 2026-10-22 |
| Numéro de ticket | `TK-` + `id` sur 3 chiffres (`TK-001`, `TK-002`…), calculé à l'affichage et non stocké | 2026-10-22 |
| Schéma de la base | Un seul fichier `queries/schema/create_tables.sql` (16 tables, 13 index et 2 vues), exécuté avec `executescript` | 2026-10-22 |
| Nom des fichiers `.sql` | `<domaine>/<verbe>_<entité>[_by_<critère>].sql`, avec les verbes `get`, `list`, `insert`, `update` et `delete` : le nom dit à lui seul ce que fait la requête, y compris ce qu'elle filtre ou exclut (`list_options_without_is_correct_by_quiz`, `get_user_with_password_hash_by_email`) (règles dans [queries/README.md](../queries/README.md#nommage)) | 2026-10-26 |
| Suppression | Pas de `ON DELETE` : une ligne encore référencée ne peut pas être supprimée. La suppression d'utilisateurs, de cours ou de groupes est un « Should » à définir plus tard | 2026-10-22 |
| Mots de passe | Hash salé avec `werkzeug.security` ; mot de passe temporaire généré à l'import CSV, affiché une seule fois à l'administrateur, changement obligatoire à la première connexion (écrit dans SCRUM-12, voir « Premier mot de passe » plus haut) | 2026-10-22 |
| Limitation des connexions et énumération (B-18, audit E2E du 27/11) | Échecs comptés en base (table `login_failures`, `services/login_throttle.py`), fenêtre glissante de 15 min : 5 échecs par couple source + compte, 30 par adresse IP, 10 par compte. Un navigateur qui présente le cookie signé d'« appareil connu » de ce compte (posé après une connexion réussie, 30 jours) n'a que sa propre limite de couple, comptée par appareil : un tiers ne le bloque pas et ne peut pas savoir quels comptes existent (correction de la revue de sécurité, qui avait trouvé cet oracle dans une première version fondée sur l'adresse IP). Réponse 429 avec `Retry-After`, sans vérifier le mot de passe. Une adresse inconnue est vérifiée contre un hash factice (même coût qu'un vrai compte). Réglages par variables d'environnement, aucune dépendance ajoutée (voir 6.7) | 2026-11-27 |
| Réimport | Un cours ne peut plus être réimporté dès qu'une leçon a été terminée ; un QCM ne peut plus être réimporté dès qu'une tentative existe | 2026-10-22 |
| Copie d'une leçon (audit global du 29/11, A01) | Refusée côté serveur dans un cours **publié**, et dans un brouillon **déjà commencé** par un élève (leçon terminée ou QCM tenté, cas d'un cours dépublié) : insérer un bloc dans un parcours suivi ferait régresser la progression des élèves et reverrouillerait les étapes suivantes, QCM réussis compris. Pour préparer une nouvelle version, dupliquer le cours entier (copie en brouillon, sans élève). Le masquage du bouton dans l'aperçu ne suffit pas : le POST est contrôlé | 2026-11-29 |
| Suppression d'un groupe (audit global du 29/11, A02) | Refusée tant qu'au moins un élève lui est affecté, avec le nombre d'élèves dans le message ; l'administrateur les change d'abord de groupe (page Utilisateurs). Aucun élève n'est jamais détaché par cette action. Un groupe vide perd ses professeurs et ses cours, puis est supprimé, dans une seule transaction | 2026-11-29 |
| Import d'un QCM dans un cours commencé (audit global du 29/11) | **Refusé**, que le cours soit publié ou en brouillon : un cours est commencé dès qu'un élève a terminé une de ses leçons ou tenté un de ses QCM. Un nouveau bloc s'insérerait dans un parcours suivi : progression qui baisse (100 % → 75 % mesuré), étapes suivantes reverrouillées (leçons terminées et QCM réussis en 404), nouveau « QCM final » qui change le déblocage du rattrapage et du bonus, futur critère de certificat retiré après coup. Un cours **publié jamais commencé** reste ouvert à l'import : aucune progression ne peut régresser, et ses élèves sont prévenus (`quiz_added`, SCRUM-33). Cette règle est une **décision de correction de l'intégrité pédagogique**, prise à l'audit global ; elle n'a pas été validée historiquement par toute l'équipe : elle restreint l'autorisation du 28/11 (commit direct sur `develop`, sans PR), qui avait elle-même levé l'interdiction du 26/11 (SCRUM-14, brouillon seulement). Pour enrichir un cours suivi : dupliquer le cours (copie en brouillon, sans élève) | 2026-11-29 |
| Notifications externes (Microsoft Teams, audit global du 29/11) | **Envoi désactivé.** Chaque notification vise un seul élève (cours, QCM, horaire, réponse à un ticket) et un webhook est considéré comme un canal partagé : aucune catégorie n'est autorisée à y être publiée. `deliver-notifications` ne lit aucun contenu, n'ouvre aucune connexion et répond 0 ; les notifications restent dans EpiDev. Réactiver un envoi externe demande une décision sur un message collectif sans donnée personnelle (voir 6.8) | 2026-11-29 |
| Réussite d'une tentative | Le champ `passed` est calculé à la soumission puis figé (changer le seuil plus tard ne modifie pas l'historique) | 2026-10-22 |
| Frictions du parcours étudiant (recette UI/UX Basecoat) | Fin de leçon : redirection ancrée sur « Suite du parcours », message de validation et focus sur la prochaine action. QCM : bouton par défaut caché « Question suivante » (Entrée n'active plus « Précédent »), « Terminer le QCM » qui ouvre toujours un récapitulatif avec compteurs et conséquences, barre Précédent / Suivant collée en bas sur écran ≤ 1024 px (`.quiz-card` en `overflow: clip` : la carte de Basecoat en `overflow: hidden` empêchait la barre de se fixer), radios et cases exclus de la hauteur tactile de 44 px (étiquette de 48 px comme cible). Résultat : score et statut en tête, « Voir mon certificat » seulement pour la réussite du QCM final dont le certificat est délivré. **Aucun mode chronométré** : l'application n'en a pas (règle « sans limite de temps », 6.3), il n'a donc rien à préserver ni à introduire. Soumission anticipée conservée | 2026-12-14 |
| Accessibilité : focus, contrastes, cibles tactiles (lot recette UI/UX) | **Focus** : contour plein de 3 px (`--ui-focus`, au moins 3:1 sur `--background`, `--card` et `--muted` dans les deux thèmes) et **jamais** le halo de Basecoat à 50 % de transparence (2,14:1 sur blanc, 2,46:1 en sombre) : `--tw-ring-color: transparent` sur les éléments focalisables, couleur du contour exclue des transitions, contour du groupe entier pour un champ à bouton intégré (mot de passe, recherche), couleur du texte (`--primary-foreground`) sur la carte de reprise dont le fond a la couleur du contour (`ui.css`, `components.css`). **Vignettes de certificat** : les textes « EPIDEV » et « CERTIFIÉ » suivent les jetons du thème (4,5:1 au moins dans les deux thèmes) ; les couleurs fixes héritées de `ui.css` qui les rendaient illisibles en sombre sont retirées. **Cibles tactiles de 44 px** : « Afficher le mot de passe » (le groupe de champ grandit avec lui), « Déconnexion » et les liens du menu, sujets de tickets (espacement des lignes réduit), liens isolés `.link-action`, fil d'Ariane sur écran étroit ou tactile. **QCM sur mobile** : `qcm.js` garde le choix sélectionné entièrement visible sous la barre supérieure et au-dessus de la barre collée (la barre recouvrait le dernier choix, et le choix focalisé d'une réponse longue). Le dialogue du certificat n'a pas changé : Échap et le retour du focus au bouton d'ouverture marchent (vérifiés dans un Chromium sans le harnais de la recette) | 2026-12-15 |
| Gestion des tickets administrateur (recette UI/UX) | **Recherche** (`q`) par référence (`TK-007`, avec ou sans dièse), sujet et nom du demandeur dans les deux ordres, combinée au filtre de statut (`status`) ; `LIKE` « contient » avec `%`, `_` et `\` protégés (`ESCAPE '\'`), insensible à la casse pour les lettres non accentuées seulement (limite de SQLite : « lea » ne trouve pas « Léa »). Les **compteurs sont les filtres** (liens `Actifs`, `Résolus`, `Archivés`, `Tous`, filtre actif marqué `aria-current`) et comptent ce que la recherche trouve ; l'état de la liste (`TicketListState`) reste dans l'adresse du détail, de ses formulaires et des redirections, absent quand il est par défaut. Pas de pagination (inexistante) : la recherche en tient lieu. **Mêmes mots partout** : « Actif », « Résolu », « Archivé » viennent d'un seul macro (`components/ticket_labels.html`) pour les trois espaces et le tableau de bord (remplace « Active » et « En attente de traitement ») ; catégories en badge (« Cours », « QCM », « Certificat »…, « Autre » si inconnue) ; dates en heure de Paris (`paris_date`, `paris_datetime`, comme les certificats et les ouvertures de cours) dans les trois espaces : le détail commun `ticket_detail.html` des élèves et des professeurs, `notifications.html`, l'historique des tentatives d'un QCM et le tableau « Inscription » du tableau de bord administrateur n'affichent plus la date UTC brute de la base ; `test_every_date_read_from_the_database_goes_through_a_paris_filter` (`tests/backend/test_frontend.py`) refuse tout gabarit qui afficherait une date de la base sans l'un de ces deux filtres. **Actions** : « Envoyer la réponse », « Résoudre le ticket » (remplace « Passer à Résolu »), « Archiver le ticket », « Restaurer le ticket », chacune expliquée avant sa confirmation ; titre de page selon l'état ; messages qui disent le statut obtenu. Règles de réponse, de résolution, d'archivage et d'autorisation inchangées | 2026-12-15 |
| Formulaires d'authentification (recette finale, A1 et A2) | `/login`, `/premier-mot-de-passe`, `/mot-de-passe-oublie` et `/inscription` partagent `.auth-form` (`auth.css`). **Rognage à 320 et 340 px** : la piste de grille « auto » prenait la largeur du groupe mot de passe (saisie de 20 caractères + « Afficher » : 272 px sous Chromium, 290 px sous Firefox) et la carte, en `overflow: hidden`, coupait le formulaire ; la grille a maintenant une seule colonne `minmax(0, 1fr)`. **Champs** : saisie seule et groupe « mot de passe + Afficher » ont la même hauteur de 48 px à toutes les largeurs (le bouton garde ses 44 px, le retrait vertical de son conteneur est supprimé) ; texte de 16 px sous 1025 px et sur écran tactile (pas de zoom à la saisie sur iOS, à vérifier sur appareil) ; un texte trop long finit par « … ». Les pages publiques n'ont qu'un thème clair par choix (`keepPublicPagesLight`, `navigation.js`) | 2026-12-15 |
| Passe de design : connexion, tableau de bord, « Mes cours », programme et leçon (16/12/2026) | Aucune librairie, route, requête SQL ni règle d'accès modifiée. **Palette** : `--primary` = action et « vous êtes ici », `--sidebar` et `--sidebar-accent` = navigation neutre, `--sidebar-primary` = repère de la page courante, `--tile-*` = identité d'un cours (jamais un statut), `--success`, `--warning` et `--destructive` = statuts seulement. **Connexion** : le panneau de marque passe de 42 % à 32 % de la largeur (30 % sous 900 px) et son accroche disparaît sous 650 px, où il ne reste que le logo et le nom : le titre et le formulaire tiennent dans l'écran d'un téléphone. **Menu** : la page courante (`.sidebar-link.active`, aussi `aria-current="page"`) porte un liseré et une icône aux couleurs de marque, distincts d'un simple survol. **Tableau de bord** : l'action de la carte de reprise (`.continue-cta`) est un bouton plein ; libellés « Commencer le cours » (rien de fait), « Reprendre la leçon » ou « Passer le QCM ». **Couleur d'un cours** : `COURSE_TILE_COLORS[id du cours % 5]` (`routes/student.py`), la même sur le tableau de bord et dans « Mes cours ». **« Mes cours »** : le champ `etat` (`not_started`, `in_progress`, `completed`, calculé par `_course_card_state` : aucune étape faite, entamé, terminé) donne le badge « Non commencé », « En cours » ou « Terminé » et choisit le libellé du bouton (« Commencer le cours », « Reprendre la leçon », « Passer le QCM », « Revoir le cours » ; « Voir le cours » si aucune étape n'est à faire) ; le **filtre** de la page (« Tous », « Non commencés », « En cours », « Terminés ») lit le même champ `etat` dans `data-status`, de sorte qu'un badge et un filtre ne divergent jamais (l'ancien champ `statut` est supprimé ; la recherche s'ajoute au filtre, et l'état vide dit « Aucun cours ne correspond à votre recherche ou à ce filtre. »). Une action (commencer, reprendre, passer le QCM) est un bouton plein, une simple consultation un bouton discret. **Programme et sommaire** : `journey_list` (`components/course_step.html`) reçoit la prochaine étape (`next_step`, règle unique de `list_next_steps`, ajoutée au parcours par `_with_next_step` dans `services/lesson_reading.py`, pour la page du cours **et** celle d'une leçon) et la met en évidence (`.course-step-next`, pastille « Prochaine étape »), distinctement de la leçon affichée (`.course-step-active`, `aria-current`) : une leçon spéciale débloquée est « En cours » sans être la suite à faire. **Lecture** : texte plafonné à `68ch` (images, vidéos, tableaux et code gardent toute la largeur). **Envoi unique** : un formulaire marqué `data-pending-label` désactive ses boutons d'envoi pendant la soumission et affiche l'attente sur le bouton cliqué (`navigation.js`, `bfcache` géré) : validation d'une leçon, soumission d'un QCM, création d'un ticket (élève et professeur) | 2026-12-16 |
| Icônes : Lucide 1.93.0 (validé par l'équipe) | EpiDev n'avait **aucune bibliothèque d'emojis** : ses icônes étaient des SVG en ligne dessinés à la main (`templates/components/icons.html`), mêlés à des caractères Unicode (`→`, `←`, `✓`, `★`, `↓`, `●`, `▣`, `</>`, `☀`, `◐`) dont le rendu change selon la police et la plateforme (`☀` devient un emoji en couleur sur mobile). **Lucide 1.93.0** (licence ISC, paquet npm `lucide-static`, https://lucide.dev) les remplace : ses tracés sont copiés dans la macro `icon(name, size=20)` sans changer leur géométrie (trait de 2, extrémités arrondies, `currentColor`), donc **aucun fichier chargé, aucun script, aucune police d'icônes, aucun CDN**, et rien que la CSP stricte des pages de leçon n'interdise (ni `style=` ni script). Provenance : archive npm `lucide-static-1.93.0.tgz` (empreinte sha512 du registre vérifiée à la copie) ; licence ISC, et MIT pour les icônes dérivées de Feather, dans `static/vendor/lucide/1.93.0/LICENSE.txt` (en `.txt` car `.dockerignore` exclut `**/*.md`) ; version et provenance citées dans l'en-tête de `icons.html` et vérifiées par `tests/backend/test_frontend.py`. Les noms EpiDev des gabarits sont conservés (`home`, `close`, `logout`, `help`…), la correspondance avec le nom Lucide est dans l'en-tête de `icons.html`. Les icônes sont décoratives (`aria-hidden`, `focusable="false"`) : le libellé les accompagne toujours. Les caractères sont remplacés partout : flèches des boutons et des liens (`arrow-right`, `arrow-left`), coche de « Terminer la leçon » et des badges « Bonne réponse » et « Obtenu » (`check`), « Leçon terminée » (`circle-check`), téléchargement (`download`), étoile du certificat et de l'étape QCM (`star`), vignette d'un cours (`code`), activité récente (`circle-check`, `play`, `checklist`). Le bouton de thème garde ses SVG lune et soleil : le `<span id="theme-icon" hidden>` et le code de `base.html` et `theme.js` qui y écrivaient `☀` ou `◐` (jamais affichés) sont supprimés. Le backend envoie un **nom d'icône** (`"icone": "code"`) et non plus un caractère. Le texte des messages d'alerte ne répète plus la coche (l'alerte `success` a déjà la sienne). **Ajouter une icône** : copier son tracé depuis `lucide-static` de la même version et ajouter une branche `elif` dans `icons.html` ; un test échoue si un nom utilisé n'y est pas dessiné ou si une flèche, un symbole ou un emoji réapparaît dans un gabarit, un script, une feuille de style, `routes/student.py` ou `demo_data.py`. **Montée de version** : remplacer les tracés, le dossier `vendor/lucide/<version>/`, la version de `icons.html` et du test, puis revoir les pages. Aucune route, requête SQL ni règle d'accès modifiée | 2026-12-16 |

---

## 3. Arborescence

```
.
├── README.md
├── CLAUDE.md                  # consignes pour l'assistant IA
├── ai.yaml                    # contexte du projet pour les outils IA
├── requirements.txt           # dépendances d'exécution (seules installées dans l'image Docker)
├── requirements-dev.txt       # requirements.txt + outils de test (pytest, pytest-cov)
├── requirements-ci.txt        # requirements-dev.txt + outils de contrôle de la CI (pip-audit, bandit), versions épinglées
├── scripts/
│   └── security-checks.sh     # contrôles de sécurité (tests, dépendances, secrets, analyse statique, image Docker), en local et en CI
├── .github/workflows/ci.yml   # workflow GitHub Actions qui appelle ce script (voir §9)
├── pytest.ini                 # configuration de pytest
├── epidev-flow.drawio         # diagrammes de flux (voir ci-dessous), à ouvrir avec draw.io
├── .env.example               # modèle du fichier .env (variables d'environnement, sans valeur)
├── .gitignore                 # fichiers ignorés par git (base, logs, .env…)
├── Dockerfile                 # image de l'application (Python 3.12, src/ et queries/, utilisateur non root, HEALTHCHECK)
├── .dockerignore              # fichiers exclus du contexte de build (secrets, .git, .venv, data/, tests, docs)
├── compose.yaml               # lancement avec Docker : service epidev, base dans ./data
├── epidev.db                  # base SQLite (créée à la première connexion, ignorée par git)
├── data/                      # dossier de la base SQLite de Docker (data/epidev.db, créée au premier lancement) ; seul data/.gitkeep est versionné
├── uploads/                   # médias des cours (courses/<id>/<nom aléatoire>.png|.mp4), créé au premier import, ignoré par git ; UPLOADS_PATH le déplace
├── docs/                      # documentation technique et utilisateur, rapport UX/UI du lot 3
├── src/
│   ├── wsgi.py                # point d'entrée WSGI (setup_logging, puis create_app)
│   ├── backend/               # application Flask
│   │   ├── __init__.py        # fabrique create_app
│   │   ├── cli.py             # commandes flask (init-db, create-admin, create-student, announce-openings, deliver-notifications)
│   │   ├── security.py        # contrôle d'accès : UserLevel, get_current_user, role_required (redirige le compte à initialiser vers le premier mot de passe), refus des routes non classées, jeton CSRF
│   │   ├── password_policy.py # règles de robustesse du mot de passe choisi (check_new_password)
│   │   ├── course_html.py     # assainissement du HTML des cours (liste blanche) et découpage en leçons
│   │   ├── certificate_pdf.py # PDF d'un certificat de réussite (PDF 1.4 écrit à la main, polices standard, sans dépendance)
│   │   ├── services/          # accès aux données, un module par dossier de queries/
│   │   │   ├── certificates.py # certificats (A03) : délivrance sans doublon avec notification, listes de l'élève, PDF d'un certificat (propriétaire ou administrateur)
│   │   │   ├── password_reset.py # réinitialisation du mot de passe d'un élève ou d'un professeur par l'administrateur (A09)
│   │   │   ├── users.py       # table users : connexion (authenticate_user, hash factice get_dummy_password_hash), lecture par identifiant (find_user_by_id), session liée au mot de passe (session_credential, find_session_user, renewed_session_credential), premier mot de passe (set_first_password)
│   │   │   ├── login_throttle.py # limitation des tentatives de connexion : réservation atomique, trois limites, cookie signé d'appareil connu (requêtes login_throttle/)
│   │   │   ├── user_import.py # import CSV des utilisateurs (requêtes users/ et groups/) : lecture, validation, création des comptes
│   │   │   ├── course_import.py # import d'un cours HTML et de ses médias : droits, validation, stockage tout ou rien
│   │   │   ├── course_media.py # lecture des cours importés : média selon le rôle, leçons prêtes à afficher, aperçu
│   │   │   ├── quiz_import.py # import d'un QCM (JSON) : lecture, validation située, placement dans le parcours, écriture tout ou rien
│   │   │   ├── quiz_preview.py # aperçu administrateur d'un QCM, bonnes réponses comprises (jamais pour l'élève)
│   │   │   ├── administration.py # actions de l'administrateur (cours, groupes, professeurs, tickets) : validation, transactions, issues
│   │   │   ├── quiz_attempts.py # passage d'un QCM par l'élève : tentatives, réponses, soumission, correction (jamais is_correct avant la soumission)
│   │   │   ├── lesson_reading.py # lecture des cours et des leçons par l'élève (parcours, HTML assaini, voisines), validation d'une leçon sans doublon, bloc à reprendre
│   │   │   ├── teacher_space.py # lectures de l'espace professeur, limitées à ses groupes (tableau de bord, groupes, élèves, cours, résultats)
│   │   │   └── support_tickets.py # tickets de leur auteur (élève ou professeur) : validation, création avec le premier message, liste et détail des siens
│   │   ├── routes/            # pages, un module par espace
│   │   │   ├── __init__.py    # tableau ROUTES (réunit les espaces) et register_routes
│   │   │   ├── auth.py        # connexion, premier mot de passe, mot de passe oublié, inscription
│   │   │   ├── student.py     # espace étudiant (tableau de bord, cours, lecture et validation d'une leçon, passage d'un QCM, assistance…)
│   │   │   ├── teacher.py     # espace professeur (données de ses groupes, import d'un cours, ses tickets)
│   │   │   ├── admin.py       # espace administrateur (dont l'import et l'aperçu d'un cours et d'un QCM)
│   │   │   ├── course_import_page.py # page d'import d'un cours commune à l'administrateur et au professeur (sans ROUTES)
│   │   │   ├── support_page.py # pages d'assistance communes à l'élève et au professeur : liste, création (PRG), détail d'un ticket (sans ROUTES)
│   │   │   ├── certificate_download.py # réponse HTTP du PDF d'un certificat et refus (404, 500), communes à l'élève et à l'administrateur (sans ROUTES)
│   │   │   ├── media.py       # médias des cours (/medias/cours/<nom>), communs aux trois rôles
│   │   │   └── public.py      # pages d'information (INFORMATION_TEMPLATES), pages 403 et 404
│   │   ├── messages.py        # textes des erreurs et messages des formulaires
│   │   └── demo_data.py       # données de démonstration (avant la lecture en base)
│   ├── common/                # code Python (pythonpath = src)
│   │   ├── logger.py          # configuration des logs (setup_logging)
│   │   ├── data_query.py      # chargement des fichiers .sql (load_query)
│   │   └── database.py        # connexion à la base SQLite (get_connection) et création des tables (create_schema)
│   └── frontend/              # interface rendue côté serveur (SSR)
│       ├── static/            # fichiers servis tels quels
│       │   ├── css/           # feuilles de style (login.css : couches, réinitialisation, pied de page ; ui.css : socle commun ; components.css : extensions EpiDev des composants Basecoat ; theme.css : jetons de couleur clair/sombre ; shell.css : barre latérale, contenu, pied de page ; workspace.css : motifs communs à l'espace connecté ; student.css, teacher.css, admin.css : motifs propres à chaque espace ; auth.css : pages d'accès ; public.css : pages d'information et d'erreur ; ui-nojs.css : variante sans JavaScript)
│       │   ├── js/            # scripts : navigation.js (menu adaptatif, lien d'évitement, confirmations data-confirm, état d'envoi des formulaires data-pending-label, boîtes de dialogue data-dialog-open), theme.js (mode sombre des pages à CSP stricte), password-toggle.js (afficher / masquer un mot de passe), lecon.js (focus sur la prochaine action une fois la leçon validée), qcm.js (focus sur la question affichée, choix gardés entièrement visibles au-dessus de la barre collée)
│       │   ├── vendor/        # basecoat/1.4.6/ : CSS précompilé de Basecoat UI (copie non modifiée) et sa licence MIT (LICENSE.txt) ; lucide/1.93.0/ : licence ISC des icônes Lucide dont les tracés sont dans icons.html (LICENSE.txt)
│       │   └── img/           # logos et images (logo, icône, favicon)
│       └── templates/         # pages HTML (Jinja2)
│           ├── components/    # composants réutilisables (menus, icônes Lucide en SVG en ligne de icons.html : `icon("nom", taille)`, macros du design system de ui.html : badge, progress, breadcrumbs, page_header, alert, empty_state ; ticket_labels.html : mots de statut et de catégorie des tickets), layouts/ (student.html : gabarit commun de l'espace élève)
│           └── informations/  # pages d'information : layout.html commun + une page par section
├── queries/                   # fichiers .sql (<domaine>/<verbe>_<entité>[_by_<critère>].sql)
│   ├── schema/
│   │   └── create_tables.sql  # création des 19 tables, des index, des triggers et des vues
│   ├── users/                 # utilisateurs : connexion, import CSV, mots de passe
│   ├── login_throttle/        # limiteur de la connexion : échecs récents (clés HMAC)
│   ├── groups/                # groupes et attribution aux professeurs
│   ├── courses/               # cours et accès des groupes aux cours
│   ├── assets/                # fichiers des cours (images, vidéos) et leur accès selon le rôle
│   ├── lessons/               # leçons d'un cours, leçons terminées
│   ├── qcm/                   # QCM (questions, choix), tentatives, score et correction
│   ├── progress/              # avancement d'un élève par cours, leçon à reprendre
│   ├── results/               # statut et meilleur score par élève et par cours (notes)
│   ├── dashboard/             # données des tableaux de bord étudiant, professeur et administrateur
│   ├── certificates/          # certificats délivrés
│   ├── notifications/         # notifications des utilisateurs
│   └── tickets/               # tickets d'assistance et leurs messages
└── tests/                     # tests pytest, rangés comme le code testé (pas de __init__.py)
    ├── test_wsgi.py           # wsgi.py (point d'entrée)
    ├── test_docker.py         # Dockerfile, compose.yaml et .dockerignore (cohérence avec le code, utilisateur non root, HEALTHCHECK)
    ├── test_ci.py             # .github/workflows/ci.yml, scripts/security-checks.sh et requirements-ci.txt (actions épinglées, permissions, contrôles)
    ├── common/                # tests de src/common/
    │   ├── test_logger.py     # common/logger.py
    │   ├── test_data_query.py # common/data_query.py
    │   └── test_database.py   # common/database.py
    ├── backend/               # tests de src/backend/
    │   ├── test_backend.py    # backend/__init__.py (fabrique create_app)
    │   ├── test_cli.py        # backend/cli.py (commandes flask init-db, create-admin et create-student, politique de mot de passe)
    │   ├── test_messages.py   # backend/messages.py (textes)
    │   ├── test_demo_data.py  # backend/demo_data.py (données de démonstration)
    │   ├── test_frontend.py   # gabarits et fichiers statiques de src/frontend/ (menu adaptatif, entrée de menu active, aucun gestionnaire en ligne, confirmations)
    │   ├── test_security.py   # backend/security.py (rôles, niveau relu en base, contournements, premier mot de passe, jeton CSRF, en-têtes et cache des pages privées, limite de taille des requêtes, durée de la session)
    │   ├── test_password_policy.py # backend/password_policy.py (règles de robustesse)
    │   ├── test_course_html.py # backend/course_html.py (balises, attributs, URL dangereuses, découpage en leçons)
    │   ├── test_certificate_pdf.py # backend/certificate_pdf.py (structure du fichier, contenu, encodage, mise en page, texte trop long)
    │   ├── conftest.py        # fixtures communes à tout le backend (base de test copiée d'un modèle, app, create_user, log_in, log_in_as, log_in_with_temporary_password, read_account, certificate_school, fast_reset_hash)
    │   ├── services/          # tests de src/backend/services/
    │   │   ├── test_certificates.py # services/certificates.py (délivrance, doublons, concurrence, durée de vie, PDF, erreurs)
    │   │   ├── test_password_reset.py # services/password_reset.py (niveaux, identifiants, hash, journaux, révocation du cookie d'appareil)
    │   │   ├── test_users.py  # services/users.py (dont la connexion et le hash factice)
    │   │   ├── test_login_throttle.py # services/login_throttle.py (seuils, fenêtre, appareils connus et cookie falsifié, absence d'oracle, nettoyage, horloge, clés, IPv6, concurrence threads et processus, redémarrage, erreurs SQLite)
    │   │   ├── test_user_import.py # services/user_import.py (format, validations, doublons, transaction, logs)
    │   │   ├── test_course_import.py # services/course_import.py (formats, correspondances, droits, erreurs SQL et disque, concurrence)
    │   │   ├── test_course_media.py # services/course_media.py (média selon le rôle, rendu, aperçu)
    │   │   ├── test_quiz_import.py # services/quiz_import.py (format, validation située, cours et leçons, transaction, concurrence, compatibilité avec la notation)
    │   │   ├── test_quiz_preview.py # services/quiz_preview.py (questions, choix, bonnes réponses, ordre)
    │   │   ├── test_administration.py # services/administration.py (issues, validation, transactions)
    │   │   ├── test_teacher_space.py # services/teacher_space.py (limites aux groupes du professeur, professeur sans groupe)
    │   │   ├── test_support_tickets.py # services/support_tickets.py (validation, transaction, propriété)
    │   │   ├── test_quiz_attempts.py # services/quiz_attempts.py (accès, tentatives, réponses, notation, erreurs SQLite, concurrence)
    │   │   └── test_lesson_reading.py # services/lesson_reading.py (accès, statuts, validation sans doublon, concurrence, élèves indépendants, QCM, leçons spéciales, médias, reprise, erreur SQLite)
    │   └── routes/            # tests de src/backend/routes/
    │       ├── conftest.py    # fixtures des pages (client, student_client, teacher_client, admin_client, espion de render_template, instantané de la base)
    │       ├── test_routes.py # routes/__init__.py (ROUTES, register_routes, gabarits réels, règle d'accès de chaque route)
    │       ├── test_auth.py   # routes/auth.py
    │       ├── test_student.py # routes/student.py (lecture et validation d'une leçon, passage d'un QCM, permissions de l'élève : tickets, CSRF, notifications, autres groupes)
    │       ├── test_support_page.py # routes/support_page.py (catégories de chaque espace et formulaires des gabarits)
    │       ├── test_teacher.py # routes/teacher.py (permissions du professeur : groupes, élèves, import, tickets, CSRF, identifiants)
    │       ├── test_admin.py  # routes/admin.py (imports, aperçus, permissions de l'administrateur : rôles, CSRF, identifiants, refus sans écriture)
    │       ├── test_media.py  # routes/media.py (accès par rôle, en-têtes, lecture par plages)
    │       ├── test_access_boundaries.py # frontières entre comptes du même rôle (six comptes fictifs : résultat, certificat, ticket, groupes du professeur)
    │       ├── test_request_limits.py # plafond global des requêtes face aux plus gros envois légitimes (CSV, QCM, cours, leçon, tickets)
    │       ├── test_certificate_download.py # routes/certificate_download.py (en-têtes du PDF, refus 404 et 500)
    │       └── test_public.py # routes/public.py
    └── queries/               # tests de queries/ (un fichier par dossier de requêtes)
        ├── test_schema.py     # queries/schema/ : tables, contraintes, valeurs par défaut, vues
        ├── test_users_queries.py # requêtes de queries/users/
        ├── test_login_throttle_queries.py # requêtes de queries/login_throttle/ (et ajout des tables à une base existante)
        ├── test_groups_queries.py # requêtes de queries/groups/
        ├── test_courses_queries.py # requêtes de queries/courses/
        ├── test_assets_queries.py # requêtes de queries/assets/
        ├── test_lessons_queries.py # requêtes de queries/lessons/
        ├── test_qcm_queries.py # requêtes de queries/qcm/ (contenu, tentatives, score, correction)
        ├── test_progress_queries.py # requêtes de queries/progress/
        ├── test_results_queries.py # requêtes de queries/results/
        ├── test_dashboard_queries.py # requêtes de queries/dashboard/
        ├── test_certificates_queries.py # requêtes de queries/certificates/
        ├── test_notifications_queries.py # requêtes de queries/notifications/
        └── test_tickets_queries.py # requêtes de queries/tickets/
```

**Diagrammes de flux** (`epidev-flow.drawio`, à la racine du dépôt)

Un seul fichier draw.io de 4 pages, à ouvrir avec [diagrams.net](https://app.diagrams.net) ou l'extension « Draw.io Integration » de VS Code. Chaque page répond à une question et porte sa propre légende des couleurs, sous le titre : bleu (étape ou code EpiDev), rouge (refus ou échec), vert (résultat attendu ou réponse préparée), ambre (point d'attention), gris pointillé (hors du trajet d'une requête). Toutes les pages décrites sont écrites et testées.

| Page | Question et contenu |
|---|---|
| 1 - Architecture | Quels composants font fonctionner EpiDev ? Le trajet d'une requête de gauche à droite (navigateur, Flask avec `routes/` et `security.py`, `services/`, `queries/` et `common/`, SQLite), le rendu Jinja2, les fichiers statiques et `uploads/` sous ce trajet, puis, à part, `.env`, le terminal, Docker (conteneur non root) et la CI. Trois notes : aucun ORM, rôle relu en base, sens des dépendances |
| 2 - Flux d'une requête | Que se passe-t-il entre un clic et une réponse ? Neuf étapes de haut en bas dans l'ordre du code : routage Flask (404, 405), `before_request` (route classée, sinon 403), `role_required` (302 vers `/login` ou `/premier-mot-de-passe`, 403), taille du corps (413) puis jeton CSRF (400), vue et services (400, 404), réponse, en-têtes ajoutés par `after_request` (aussi sur les refus), affichage. Chaque refus est à droite, près du contrôle qui le déclenche |
| 3 - Démarrage et commandes | Comment mettre EpiDev en route ? Deux colonnes, local et Docker, sous une préparation commune (`.env`, `SECRET_KEY` de 32 caractères au moins) : prérequis, démarrage, contrôles au démarrage (refus sans clé valide), `init-db` et `create-admin`, vérification, commandes utiles. Pour Docker, `healthy` ne suffit pas : la vérification doit inclure une opération qui écrit en base (connexion ou import) |
| 4 - Parcours fonctionnel | Que peut faire chaque rôle ? Trois couloirs (étudiant, professeur, administrateur) sur cinq colonnes (accès, contenu, apprentissage, résultats et suivi, assistance), avec les transmissions entre rôles : mot de passe temporaire, cours en brouillon puis publié, résultats d'un groupe, tickets. L'inventaire complet des pages et des droits reste dans §5 et §6.4 |

Le diagramme est mis à jour à la main (dernière mise à jour des 4 pages : 2026-12-15, avec la démarche DevSecOps) : chaque page porte sa date, à changer quand l'architecture, une route ou un parcours évolue. Les diagrammes par story (`docs/diagrammes/`) sont, eux, générés par `docs/diagrammes/generator/generate.py` : modifier la source Python d'une story puis relancer le script, jamais le `.drawio`. Draw.io crée des fichiers de sauvegarde `.$*.bkp` et `.$*.dtmp` à côté du diagramme, ignorés par git.

**Frontend (rendu côté serveur)**

- `static/` : fichiers servis tels quels, CSS dans `css/`, JavaScript dans `js/`, logo et images dans `img/` (`epidev-logo.svg`, `epidev-logo-white.svg`, `epidev-icon.svg`, `favicon.svg`).
- `templates/` : pages en HTML avec Jinja2 ; `components/` regroupe les composants réutilisables (menu, carte de cours, badge de statut…), inclus dans les pages.

---

## 4. Socle technique

### 4.1 Logs

Le module standard `logging` est utilisé, sans dépendance supplémentaire. `common/logger.py` fournit une seule fonction, `setup_logging`, qui configure les logs de toute l'application ; chaque module récupère son logger avec `logging.getLogger(__name__)`.

```python
import logging

from common.logger import setup_logging

setup_logging()                       # une seule fois, au démarrage de l'application
logger = logging.getLogger(__name__)  # dans chaque module
logger.info("Ticket %s created", ticket_id)
```

**Configuration** : `setup_logging(log_file=…, level=…)`

| Élément | Valeur |
|---|---|
| Sorties | Console (stdout) et fichier |
| Fichier | `logs/epidev.log` à la racine du dépôt par défaut (paramètre `log_file`), quel que soit le dossier d'où l'application est lancée ; le dossier est créé s'il n'existe pas (droits `0o700`) |
| Rotation | Chaque jour à minuit, 30 fichiers conservés ; chaque fichier, y compris celui d'après une rotation, est créé en `0o600` (`PrivateTimedRotatingFileHandler`) : seul son propriétaire le lit |
| Journal d'accès du serveur | Les lignes d'accès de Werkzeug (adresse IP et adresse demandée, donc `?q=` d'une recherche d'e-mail ou de nom) sont écartées par `AccessLineFilter` ; le bandeau de démarrage et les avertissements du serveur restent écrits |
| Niveau | `logging.INFO` par défaut (paramètre `level`) |
| Erreur | `OSError` si le fichier de log ne peut pas être créé |
| Appels répétés | Un nouvel appel remplace la configuration précédente (pas de lignes en double) |

Format d'une ligne : date, niveau, nom du logger, message.

```
2026-10-21 14:44:41 | WARNING | common.demo | message
```

**Niveaux**

| Niveau | Quand l'utiliser |
|---|---|
| `logger.debug` | Détail technique utile au diagnostic |
| `logger.info` | Événement métier normal (ticket créé, QCM soumis, utilisateur importé…) |
| `logger.warning` | Situation anormale non bloquante (tentative refusée, valeur de repli utilisée…) |
| `logger.error` / `logger.exception` | Échec d'une opération : dans les `except` et avant un `raise` |
| `logger.critical` | Panne qui empêche l'application de continuer |

**Règles**

- `setup_logging()` n'est appelé qu'une seule fois, au démarrage de l'application.
- Les modules ne configurent jamais les logs eux-mêmes.
- Formatage paresseux : `logger.info("… %s", valeur)`.
- Les messages de log sont **en anglais** (`logger.info("Ticket %s created", ticket_id)`), même si les commentaires du code sont en français.
- Jamais de `print` pour tracer.
- Jamais de mot de passe, de jeton ou de donnée personnelle dans les logs.
- Les fichiers de log (`logs/`, `*.log`) sont ignorés par git.

### 4.2 Requêtes SQL et SQLite

**Principe**

1. `get_connection()` (dans `common/database.py`) ouvre la base : `epidev.db` à la racine du dépôt par défaut. Le fichier est créé s'il n'existe pas (vide, sans table), les clés étrangères sont activées et les lignes se lisent par nom de colonne (`row["email"]`).
2. `load_query("<domaine>/<nom>")` (dans `common/data_query.py`) retourne le texte de `queries/<domaine>/<nom>.sql`, par exemple `users/get_user_by_id`. Les règles de nommage sont dans [queries/README.md](../queries/README.md#nommage).
3. La fonction du backend exécute la requête avec des paramètres nommés, puis ferme la connexion.

```python
from contextlib import closing

from common.data_query import load_query
from common.database import get_connection

# Lecture
with closing(get_connection()) as connection:
    sql = load_query("users/get_user_with_password_hash_by_email")
    user = connection.execute(sql, {"email": email}).fetchone()

# Écriture : `with connection` valide à la fin du bloc, annule en cas d'exception
with closing(get_connection()) as connection:
    with connection:
        sql = load_query("users/insert_user")
        connection.execute(sql, {"email": email, "group_id": group_id})
```

Ces exemples ouvrent la base par défaut (`epidev.db`). Dans le backend Flask, passer la base de l'application : `get_connection(current_app.config["DATABASE"])` (voir « Dans le backend » ci-dessous).

Aucun SQL n'est écrit en dur dans le code Python. Les règles d'écriture des fichiers (nommage, en-tête, paramètres) sont dans [queries/README.md](../queries/README.md).

**Utiliser une connexion**

| Sujet | Règle |
|---|---|
| Fermeture | L'appelant ferme la connexion : `contextlib.closing(...)` ou `connection.close()`. `with connection:` ne la ferme pas |
| Validation | Sans `commit()` ni `with connection:`, les `INSERT`, `UPDATE` et `DELETE` sont perdus à la fermeture |
| Threads | Une connexion ne se partage pas entre threads : ouvrir une connexion par requête Flask et la fermer dans la même requête. Elle ne se garde pas non plus dans une constante : calculée une seule fois à l'import, elle serait fermée après le premier usage et partagée entre les requêtes |
| Dans le backend | Toujours passer `current_app.config["DATABASE"]` à `get_connection()` (et à `create_schema()`) : sans argument, le code ouvre le vrai `epidev.db`, même dans un test qui a configuré une autre base (voir 4.3) |
| Création des tables | `create_schema()` (dans `common/database.py`) lit `queries/schema/create_tables.sql` avec `load_query("schema/create_tables")`, puis l'exécute avec `connection.executescript(sql)` (`execute()` refuse plusieurs instructions). Le fichier est lu **avant** d'ouvrir la base : s'il manque, aucun fichier `.db` vide n'est laissé. Il utilise `CREATE TABLE IF NOT EXISTS`, donc `create_schema()` se relance sans erreur. Une **nouvelle table** se crée en relançant `flask --app src/wsgi init-db`, les données sont conservées. Mais **une table déjà créée n'est jamais modifiée** : après l'ajout d'une colonne ou d'une contrainte, supprimer `epidev.db` (en développement), puis relancer `init-db` |

**Particularités de SQLite** (module `sqlite3`, aucune dépendance à ajouter)

| Sujet | Règle |
|---|---|
| Instructions | `execute()` n'accepte qu'une instruction : un fichier `.sql` = une requête (exception : le fichier de schéma, ci-dessus) |
| Paramètres | Nommés (`:nom`), passés sous forme de dictionnaire |
| Clés étrangères | Désactivées par défaut, pour chaque nouvelle connexion : `get_connection` exécute `PRAGMA foreign_keys = ON`, inutile de le refaire |
| Booléens | Pas de type booléen : `INTEGER` (0 / 1), par exemple `must_change_password`, `is_correct`, `is_read` |
| Dates | Pas de type date : `TEXT` au format `AAAA-MM-JJ HH:MM:SS`, en UTC quand c'est `CURRENT_TIMESTAMP` qui le remplit |
| Écriture | Un seul écrivain à la fois : suffisant en développement et pour une petite charge, à réévaluer si la plateforme grossit |
| Fichier de base | `epidev.db` à la racine du dépôt ; `*.sqlite3`, `*.db` et leurs fichiers annexes (`-journal`, `-wal`, `-shm`) sont ignorés par git |
| Migration | Rester sur du SQL standard quand c'est possible, pour faciliter une migration éventuelle (par exemple vers PostgreSQL) |

### 4.3 Application Flask

**Principe**

- `backend/__init__.py` contient la fabrique `create_app(test_config=None)`, qui construit l'application : rien ne se passe à l'import, et chaque appel retourne une application indépendante (les tests en créent une chacun).
- `src/wsgi.py` est le point d'entrée : il appelle `setup_logging()` une seule fois, puis crée l'objet `app`. Il est séparé de `backend/` pour que les tests puissent importer `backend` sans `SECRET_KEY` ni configuration des logs.
- Sens des dépendances : `wsgi` → `backend` → `common`. `common/` n'importe jamais `backend` ni Flask.
- `template_folder` et `static_folder` pointent vers `src/frontend/` (et non vers `src/backend/`, où Flask les cherche par défaut).

**Configuration** (`app.config`)

| Clé | Valeur par défaut | Rôle |
|---|---|---|
| `SECRET_KEY` | Variable d'environnement `SECRET_KEY` (définie dans `.env`), **sans valeur par défaut** | Signe le cookie de session. Absente, vide ou faite d'espaces : `create_app` journalise en `critical` et lève `RuntimeError`. **32 caractères au moins** pour une clé venue de l'environnement (`MIN_SECRET_KEY_LENGTH`, `token_hex(32)` en donne 64) : une clé plus courte arrête aussi le démarrage, sans être journalisée |
| `MAX_CONTENT_LENGTH` | 128 Kio (`DEFAULT_MAX_REQUEST_BYTES`) | Plafond du corps de toute requête, y compris d'un visiteur sans compte : sans lui, Flask lit en entier un corps envoyé à `/login`. Une vue qui reçoit un fichier relève sa limite avec le décorateur `max_request_bytes` (`security.py`, placé sous `role_required` et au-dessus de `csrf_protected`) ou avec `request.max_content_length` avant de lire le formulaire (imports) ; un corps trop gros répond 413. Limites explicites par route : import CSV 320 Kio, import de QCM 320 Kio, import de cours et modification d'une leçon 200 Mo (HTML 1 Mo, image 5 Mo, vidéo 50 Mo). Werkzeug borne aussi chaque champ de texte à 500 000 octets : la modification d'une leçon relève cette limite à `MAX_HTML_BYTES` + 64 Kio (`field_bytes`), sans quoi une leçon importée de plus de 500 Ko ne pouvait pas être enregistrée de nouveau |
| `PERMANENT_SESSION_LIFETIME` | 12 heures (`SESSION_LIFETIME`) | Un cookie de session plus ancien que cette durée (depuis sa dernière écriture) est refusé ; sans réglage, Flask accepte un cookie volé pendant 31 jours. Le cookie reste un cookie de navigateur (supprimé à sa fermeture) ; un QCM commencé n'est pas perdu : ses réponses sont dans la base, l'élève se reconnecte et le reprend |
| `DATABASE` | Variable d'environnement `DATABASE_PATH` (facultative) ; vide ou absente : `epidev.db` à la racine du dépôt | Chemin de la base. `get_connection` ne lit pas `app.config` : l'appelant lui passe `current_app.config["DATABASE"]`. SQLite crée le fichier mais pas son dossier : avec `DATABASE_PATH`, le dossier doit déjà exister (`init-db` échoue sinon avec `unable to open database file`) |
| `UPLOAD_FOLDER` | Variable d'environnement `UPLOADS_PATH` (facultative) ; vide ou absente : `uploads/` à la racine du dépôt | Dossier des médias des cours importés (SCRUM-13), créé au premier import. Il est hors de `static/` : Flask ne le sert jamais directement. `compose.yaml` le fixe à `/app/data/uploads`, dans le volume monté |

| `LOGIN_THROTTLE_WINDOW_SECONDS` | Variable du même nom (facultative) ; vide ou absente : 900 | Fenêtre glissante du limiteur de connexion, en secondes (au moins 1) |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT_AND_IP` | Idem ; 5 | Échecs qui bloquent un couple adresse IP + compte (au moins 1) |
| `LOGIN_MAX_FAILURES_PER_IP` | Idem ; 30 | Échecs qui bloquent une adresse IP, tous comptes confondus (au moins 1) |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` | Idem ; 10 | Échecs qui bloquent un compte, toutes adresses confondues (au moins 1) |
| `LOGIN_TRUSTED_DEVICE_DAYS` | Idem ; 30 | Durée de validité du cookie d'appareil connu (`epidev_known_device`), qui exempte son navigateur des limites par IP et par compte pour ce compte ; 0 désactive ces cookies |
| `TRUSTED_PROXY_COUNT` | Idem ; 0 | Nombre de proxys de confiance : 0, `X-Forwarded-For` est ignoré ; n > 0, `ProxyFix` (Werkzeug) lit l'adresse ajoutée par le proxy le plus proche, et rien d'autre (`x_proto=0`) |
| `SESSION_COOKIE_SECURE` | Variable du même nom (facultative) ; vide ou absente : faux | Cookies de session et d'appareil connu envoyés seulement en HTTPS (`Secure`). Faux pour le développement en HTTP local ; **vrai obligatoire en production HTTPS**, y compris derrière un reverse proxy qui termine le HTTPS. Valeurs acceptées (casse ignorée) : `true`, `false`, `1`, `0` ; toute autre valeur (`ture`, `yes`…) arrête `create_app`. Ne rend aucun proxy fiable (`TRUSTED_PROXY_COUNT` reste indépendant). `HttpOnly` (défaut de Flask) et `SameSite=Lax` restent posés dans tous les cas. À vrai en HTTP, le navigateur ne renvoie plus le cookie de session : la connexion échoue | `compose.yaml` les transmet au conteneur (vides par défaut) et `.env.example` les décrit.

Les six réglages du limiteur et des proxys sont des entiers : une valeur qui n'en est pas un, ou sous son minimum, arrête `create_app` (`critical` puis `RuntimeError`), pour qu'une limite mal écrite ne désactive pas la protection en silence.

`test_config` (un dictionnaire) remplace ces valeurs ; la clé secrète est vérifiée après ce remplacement, donc un test peut en fournir une sans variable d'environnement.

**Lancer l'application en développement** (depuis la racine du dépôt)

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # à coller après SECRET_KEY= dans .env
flask --app src/wsgi init-db
flask --app src/wsgi create-admin
flask --app src/wsgi run --debug
```

PowerShell : `Copy-Item .env.example .env` à la place de `cp`. Les deux premières commandes ne se font qu'une fois : `.env` est ensuite relu à chaque lancement de `flask`. `init-db` crée les tables dans `epidev.db` et `create-admin` le premier compte administrateur (voir « Commandes `flask` » ci-dessous).

- **Environnement virtuel** : toutes les commandes (`flask`, `pytest`) se lancent avec `.venv` activé (`source .venv/bin/activate`, le prompt affiche alors `(.venv)` ou le nom du dépôt). Sans activation, `flask` est celui du système, avec le Python du système. Pour ne laisser aucun `__pycache__` après `pytest` ou `flask`, voir [§8](#8-tests).
- **`TypeError: unsupported operand type(s) for |: 'type' and 'NoneType'`** : le Python utilisé est inférieur à 3.10 (les annotations `dict | None` et `match/case` exigent 3.10). Vérifier avec `python --version` et `which flask` (le chemin doit contenir `.venv`). Si l'activation ne suffit pas, c'est que le `.venv` a été créé avec un Python trop ancien : le supprimer et le recréer avec un Python ≥ 3.10 (installé avec pyenv, par exemple, ou `uv venv --python 3.12`), puis relancer `pip install -r requirements.txt`.

- La clé n'est jamais écrite dans le code ni dans git : `.env` est ignoré, `.env.example` reste vide. Changer la clé déconnecte tous les utilisateurs.
- Chaque développeur génère sa propre clé, il n'y a rien à partager.
- Une variable `SECRET_KEY` définie dans le terminal l'emporte sur le `.env`.
- Seule la commande `flask` lit `.env` : `pytest` ne le lit pas (les tests fournissent leur clé avec `test_config` ou `monkeypatch`), et un serveur de production devra recevoir la variable dans son environnement.
- Un `.env` laissé tel quel depuis le modèle (valeur vide) fait échouer le démarrage avec `SECRET_KEY environment variable is not set`.
- `--debug` (rechargement automatique et débogueur) est réservé au développement. Le rechargement lance le démarrage dans deux processus : `Logs configured` apparaît donc deux fois.
- `flask run` est un serveur de développement. Le serveur de production n'est pas choisi.

**Lancer avec Docker** (depuis la racine du dépôt)

```bash
cp .env.example .env            # puis y renseigner SECRET_KEY
docker compose up --build -d    # construit l'image et lance l'application sur http://127.0.0.1:5000
docker compose exec epidev flask --app src/wsgi init-db        # une fois : crée les 19 tables
docker compose exec epidev flask --app src/wsgi create-admin   # une fois : premier administrateur
docker compose logs -f epidev   # suivre les logs
docker compose down             # arrêter le conteneur : la base reste dans data/
```

Le README détaille le premier lancement (variantes PowerShell, génération de la clé sans Python, repartir d'une base vide) et un tableau de dépannage.

- Le `Dockerfile` copie seulement `src/` et `queries/` : ni `.env`, ni la base, ni les logs n'entrent dans l'image. Le `.dockerignore` va plus loin : `.env`, `.git`, `.venv`, `data/`, les bases, les logs, `tests/` et `docs/` ne sont même pas envoyés à Docker, ce qui accélère le build (environ 6,7 Mo envoyés au lieu de 29 Mo) et évite qu'un futur `COPY . .` embarque un secret. Dans ce fichier, un motif sans `**/` ne vaut qu'à la racine (`**/__pycache__` pour les dossiers imbriqués).
- La clé secrète arrive par `compose.yaml` (`SECRET_KEY` lue dans le `.env` du dossier) et elle est **obligatoire** : `${SECRET_KEY:?message}` fait refuser le démarrage à Compose, avec un message clair, si elle est absente ou vide. Sans cela, Compose affichait un simple avertissement, annonçait « Started », puis le conteneur s'arrêtait en 2 secondes sur une trace Python. Le message est entre guillemets, car un « : » dans un texte YAML non quoté est une erreur de syntaxe. `docker compose down` reste possible sans clé.
- La base est dans le dossier `./data` de la machine, monté dans `/app/data` ; `compose.yaml` fixe `DATABASE_PATH=/app/data/epidev.db`. On monte un **dossier** et non le fichier : un fichier absent de la machine serait créé comme un dossier par Docker, et SQLite échouerait. Détruire le conteneur ne supprime donc pas la base.
- Sous Linux et sous WSL, si `data/` n'existe pas, Docker le crée en tant que `root` : le conteneur y écrit sans problème, mais on ne peut plus supprimer `data/epidev.db` sans `sudo` (`Permission denied`), alors qu'il faut le faire après un changement de schéma (supprimer un fichier demande le droit d'écriture sur le **dossier**, pas sur le fichier). Pour que cela n'arrive pas, le dépôt fournit le dossier : `data/.gitkeep` est versionné, et `.gitignore` (`data/*` puis `!data/.gitkeep`) ignore tout le reste, donc les bases (`epidev.db`, `-wal`, `-journal`…). Le dossier appartient ainsi à l'utilisateur dès le clone, et le fichier créé par `root` dedans reste supprimable. Si `data/` appartient déjà à `root` (créé par Docker avant ce changement), le `git pull` qui ajoute `.gitkeep` échoue avec `unable to create file data/.gitkeep: Permission denied`. Il faut donc faire le `chown` **avant** le pull : `sudo chown "$(id -u):$(id -g)" data`, puis `git pull`. Un pull déjà échoué laisse des fichiers à moitié écrits et le suivant est refusé (`Your local changes to the following files would be overwritten by merge`) : sans modification personnelle en cours, `git reset --hard HEAD` puis `git clean -f .dockerignore`, puis le `chown`, puis `git pull`. Si `data/` n'existe pas encore (Docker jamais lancé), le pull le crée au nom de l'utilisateur : rien à faire. Sous Windows (hors WSL) et macOS, Docker Desktop ne pose pas ce problème (non testé ici).
- Cette base (`data/epidev.db`) est distincte de celle du lancement local (`epidev.db`) : les deux n'ont pas les mêmes comptes.
- Le port n'est publié que sur `127.0.0.1` : l'application n'est pas accessible depuis le réseau. Le port de la machine est `${EPIDEV_PORT:-5000}` : sous macOS, AirPlay occupe déjà le 5000, il suffit de mettre `EPIDEV_PORT=5001` dans `.env`.
- `compose.yaml` ne fixe pas de `container_name` : un nom fixe faisait échouer le lancement (`container name "/epidev" is already in use`) dès qu'un autre dossier ou un ancien conteneur portait déjà ce nom. Les commandes utilisent le nom du **service** (`epidev`), qui ne change pas.
- Le code est copié dans l'image au build : après une modification, relancer `docker compose up --build -d`.
- **Utilisateur non root (démarche DevSecOps du 15/12)** : le `Dockerfile` crée l'utilisateur `epidev` (UID et GID 1000, celui du premier compte d'une machine Linux ou WSL) et lance l'application avec lui ; `/app/logs` lui appartient. Le conteneur n'a aucune capacité Linux (`cap_drop: ALL`) et ne peut pas en gagner (`no-new-privileges`). **Conséquence** : `./data` doit être inscriptible par l'UID 1000 (c'est le cas pour le propriétaire du dépôt cloné sur Linux, WSL, macOS ou Windows) ; une base ou un dossier `data/` créé par `root` avant ce changement doit être rendu : `sudo chown -R 1000:1000 data`. L'image installe seulement `requirements.txt` (pas pytest), applique les correctifs de sécurité Debian au build et a un `HEALTHCHECK` sur `/login`.
- Un test (`tests/test_docker.py`) vérifie que la base est dans un volume monté, que le contenu de ce dossier est ignoré par git sauf `.gitkeep` (et que git le confirme pour `epidev.db`, `-wal`, `-journal`…), que la variable de `compose.yaml` est bien celle que lit le code, que la clé est obligatoire et jamais écrite dans les fichiers Docker, que le port est publié sur `127.0.0.1` et réglable, qu'aucun nom de conteneur n'est imposé, et que chaque variable lue par Compose est décrite dans `.env.example`. Il vérifie aussi, avec les règles de correspondance de Docker, que le `.dockerignore` exclut les secrets, les bases et les caches mais jamais ce que le `Dockerfile` copie.

**Limites connues de la configuration Docker** (choix assumé pour un projet scolaire, voir la décision du 29/10)

- Le conteneur lance `flask run`, le serveur de développement de Flask : un seul processus, sans supervision, pas prévu pour du trafic public. Il suffit pour développer et pour la soutenance.
- **Avant une mise en production** : servir l'application en HTTPS (reverse proxy), mettre `SESSION_COOKIE_SECURE=true` dans `.env`, ne régler `TRUSTED_PROXY_COUNT` qu'aux conditions de 6.7, et lancer `init-db` sur la base existante pour ajouter la table du limiteur. `compose.yaml` transmet ces variables vides par défaut : sans `.env`, la configuration reste celle du développement HTTP local.
- **Adresse IP vue par le limiteur de connexion** : le port est publié par Docker (`127.0.0.1:…`), et le relais de Docker présente en général toutes les connexions avec l'adresse de la passerelle du réseau Docker (non vérifié ici). Toutes les tentatives viennent alors de la même adresse : les limites « par IP » deviennent globales et celle du couple IP + compte devient une limite par compte ; seul un navigateur qui présente le cookie d'appareil connu du compte garde son propre compteur. C'est sans risque tant que l'application n'est ouverte qu'à la machine locale. Exposée derrière un reverse proxy, régler `TRUSTED_PROXY_COUNT` (voir 4.3) pour retrouver l'adresse réelle.
- `docker compose up` ne recharge pas le code tout seul (il faut `--build`).
- Gunicorn a été essayé sur une copie : `wsgi:app` démarre tel quel avec 2 workers. SQLite supporte les écritures de plusieurs processus, mais une seule à la fois : sur 8 processus qui écrivent en continu, la base reste cohérente sans erreur, avec une attente maximale d'environ 4 s ; le mode WAL la réduit de moitié, mais il demande une vraie mémoire partagée et peut mal fonctionner sur un dossier partagé Windows ou macOS. Si le projet visait un jour de vrais utilisateurs, les pistes sont : Gunicorn, les logs sur la console, un reverse proxy HTTPS et le mode WAL.

**Pages** (`backend/routes/`)

- Un module par espace : `auth.py` (connexion, premier mot de passe, mot de passe oublié, inscription), `student.py` (espace étudiant), `teacher.py` (espace professeur), `admin.py` (espace administrateur) et `public.py` (pages d'information, pages 403 et 404). Chaque module a ses vues au niveau du module, nommées en anglais (`show_dashboard`, `submit_login`…), et son propre tableau `ROUTES` (adresse, nom de la route, vue, méthodes). Une nouvelle page va dans le module de son espace.
- `routes/__init__.py` réunit ces tableaux dans `ROUTES`, et `create_app` appelle `register_routes(app)`, qui ajoute chaque vue avec `app.add_url_rule`. Les noms de routes sont ceux qu'utilisent les gabarits dans `url_for` (`login`, `tableau_de_bord`, `mes_cours`, `progression`, `notifications`, `certificats`, `assistance`, `inscription`, `informations`) : en changer un casse les gabarits. Un test vérifie qu'aucun nom ni aucun couple adresse + méthode n'est défini deux fois.
- Les textes d'erreur et d'information des formulaires sont dans `backend/messages.py`, pas en tête des modules de routes.
- Un formulaire a deux routes sur la même adresse : une vue GET qui l'affiche (`login`) et une vue POST qui le traite (`submit_login`). `url_for("login")` donne donc aussi l'adresse d'envoi du formulaire. La vue lit les champs sous les noms des attributs `name` du gabarit : renommer un champ d'un côté impose de le renommer de l'autre (un test envoie chaque formulaire avec les champs de son gabarit).
- **Parcours étudiant** : `student.py` fournit le tableau de bord personnel, la page d'un cours, la lecture et la validation d'une leçon (SCRUM-15, routes ci-dessous), les pages de QCM, la soumission de tentative et la consultation des résultats. Les requêtes du tableau de bord filtrent par l'identifiant de la session et s'appuient sur `student_courses` et `student_course_steps` ; les pages de leçon et de QCM utilisent les requêtes de `lessons/`, `steps/` et `qcm/` qui vérifient l'accès au parcours et la propriété de la tentative. La validation d'une leçon et les actions QCM nécessitent un jeton CSRF. Les contenus HTML des leçons importées sont nettoyés avant d'être rendus.
- `create_app` est le seul endroit qui construit une application Flask (un test le vérifie) : ne pas recréer de `Flask(__name__)` ailleurs.
- **Contrôle d'accès** (`backend/security.py`) : chaque vue privée porte `@role_required(UserLevel.STUDENT)` (ou `TEACHER`, `ADMIN`, ou plusieurs niveaux). Le décorateur relit l'utilisateur dans la base avec `get_current_user` (une lecture par requête, gardée dans `g`) avant d'appeler la vue : sans session, ou si le compte n'existe plus (la session est alors vidée), redirection 302 vers `/login` ; si le compte doit encore choisir son premier mot de passe (`must_change_password = 1`, lu en base comme le niveau), redirection 302 vers `/premier-mot-de-passe` pour toute page sauf les deux vues du formulaire (`FIRST_PASSWORD_ENDPOINTS`) et la déconnexion, qui est publique ; avec un niveau non autorisé, `abort(403)` puis page `403.html` (`show_forbidden_page`). Le niveau copié dans la session à la connexion (`user_level`) est remis à jour par `get_current_user`, pour que les contrôles propres à chaque page (`is_admin`, `session.get("user_level")`) restent cohérents, mais il ne décide jamais. `register_security(app)` (appelée par `create_app`) refuse en 403 toute route qui n'est ni dans `PUBLIC_ENDPOINTS` ni protégée par `role_required`. Elle ajoute aussi à chaque réponse les en-têtes qui interdisent son affichage dans un cadre (`add_frame_protection`, voir 6.7). Les pages publiques sont `/`, `/login`, `/logout`, `/mot-de-passe-oublie`, `/inscription` et `/informations/<section>`. Règles actuelles : espace étudiant et `/assistance` (GET et POST) aux étudiants, `/professeur/*` aux professeurs, `/admin/*` aux administrateurs (dont l'import CSV des utilisateurs, `/admin/utilisateurs/import`). Un test (`test_every_route_has_an_access_rule`) oblige à classer chaque nouvelle route dans `ACCESS_RULES` (`tests/backend/routes/test_routes.py`), puis vérifie pour chaque route et chaque rôle l'accès, le refus et l'absence d'écriture. Un second test (`test_forged_session_level_never_opens_a_private_route`) falsifie le niveau de la session (le rôle requis par la route) pour un compte dont la base dit autre chose, et vérifie que la route répond 403 sans appeler la vue ; un troisième couvre une session sans identifiant ou avec un identifiant sans compte.
- État actuel : les pages affichent des données de démonstration (`DEMO_DASHBOARD`, dans `backend/demo_data.py`). La connexion répond 400 si le jeton anti-CSRF manque ou est faux, ou si un champ manque (sans compter d'échec), 429 avec `Retry-After` si le limiteur bloque (avant toute vérification du mot de passe), 401 si les identifiants sont faux (même page, même message et même coût de vérification qu'il y ait un compte ou non), 503 si la base du limiteur ne répond pas (aucune session) et 400 si l'adresse du client n'est pas une adresse IP (proxy mal configuré) ; sinon elle ouvre la session et redirige vers le tableau de bord du rôle, ou vers `/premier-mot-de-passe` si le compte a `must_change_password = 1` ; `POST /logout` vide la session : c'est la cible du bouton « Déconnexion » des trois barres latérales et du lien « Se déconnecter » du premier mot de passe, deux petits formulaires qui portent le jeton anti-CSRF. Pour un compte connecté, un jeton absent ou faux répond 400 et garde la session ; sans compte connecté (session déjà vidée), la requête renvoie simplement vers `/login`. `GET /logout` répond 405 : un lien, une image ou une redirection venus d'un autre site ne peuvent plus déconnecter l'utilisateur. L'assistance (sujet, catégorie, description) répond 400 si un champ est invalide, 201 quand le ticket est créé. Le contenu d'une demande d'assistance n'est jamais journalisé. « Mot de passe oublié » affiche seulement un message, sans envoi d'e-mail. Les pages d'information (`/informations/<section>`, avec `confidentialite`, `mentions-legales`, `aide` et `securite`) sont des gabarits HTML de `src/frontend/templates/informations/`, qui étendent `layout.html` ; `public.py` associe chaque section à son gabarit dans `INFORMATION_TEMPLATES` et répond 404 pour une autre. Les coordonnées de l'éditeur des mentions légales (adresse, responsable, e-mail) sont « à définir avant la mise en production » : aucune donnée personnelle n'y est publiée, et un test le vérifie.
- **Import CSV des utilisateurs** (SCRUM-9) : `/admin/utilisateurs/import`, vue GET `admin_import_users` (formulaire et format attendu) et vue POST `submit_admin_import_users` (champ `csv_file`, envoi `multipart/form-data`), liées depuis `/admin/utilisateurs`. La vue POST répond 200 avec le bilan, 400 si le fichier est refusé en entier, 413 s'il est trop volumineux (requête annoncée trop grosse refusée avant lecture, limite posée sur `request.max_content_length` pour un envoi sans taille annoncée). Toutes ses réponses portent `Cache-Control: no-store`, car le bilan contient les mots de passe temporaires. Les logs ne contiennent que des comptes et des numéros de ligne, jamais d'e-mail, de nom ni de mot de passe. **Limite : l'import n'a pas de jeton CSRF** (le jeton n'est écrit que pour le formulaire du premier mot de passe, voir 6.7) ; comme les autres formulaires POST de l'administrateur, il n'est protégé contre une requête forgée depuis un autre site que par le cookie de session `SameSite=Lax`. Le format est en 6.6.
- **Premier mot de passe** (SCRUM-12) : `/premier-mot-de-passe`, vue GET `first_password` (formulaire : nouveau mot de passe `new_password`, confirmation `confirm_password`, jeton caché `csrf_token`) et vue POST `submit_first_password`, toutes deux ouvertes aux trois rôles par `@role_required` et réservées en pratique au compte dont `must_change_password` vaut 1 (un autre compte est renvoyé vers son tableau de bord, sans écriture). La vue POST répond 302 vers le tableau de bord du rôle quand le mot de passe est enregistré, 400 si le mot de passe est refusé (message de `messages.py`, rien de ce qui a été saisi n'est réaffiché), 403 si le jeton CSRF est absent ou faux. Les deux vues du formulaire portent `Cache-Control: no-store`. Une erreur de la base n'est pas masquée (500) : l'écriture étant une seule instruction, rien n'est enregistré à moitié. Deux envois simultanés (deux onglets) n'enregistrent qu'un seul mot de passe : le premier `UPDATE` remet l'indicateur à 0, le second ne trouve plus de ligne (0 ligne modifiée) et renvoie vers le tableau de bord. Le formulaire n'a pas de maquette : il reprend la mise en page de la connexion. Les logs ne contiennent jamais de mot de passe, de hash, de jeton ni d'e-mail.
- **Import d'un cours HTML et de ses médias** (SCRUM-13) : `/admin/cours/import`, vue GET `admin_import_course` (formulaire : `title`, `category`, `description`, cases `group_ids`, fichier `html_file`, fichiers `media_files` multiples, jeton caché `csrf_token` ; envoi `multipart/form-data`) et vue POST `submit_admin_import_course`, liées depuis « Cours & groupes » (bouton « Importer un cours »). La vue POST refuse d'abord une requête annoncée trop grosse (413, avant lecture, puis limite posée sur `request.max_content_length`), vérifie ensuite le jeton CSRF (400 s'il manque ou est faux : Werkzeug a déjà reçu l'envoi, mis en tampon sur le disque et supprimé avec la requête, mais aucun fichier n'est lu par l'application ni enregistré), lit les fichiers sans dépasser leur taille maximale (un octet de plus que la limite, pour la détecter), puis appelle `import_course` avec l'utilisateur **relu en base** (`get_current_user`). Réponses : 201 avec le bilan quand le cours est créé, 400 avec le bilan quand l'import est refusé, 403 si un groupe demandé n'est pas autorisé, 500 avec un message si la base ou le disque refuse l'écriture (rien n'est enregistré). Le CSRF répond 400 et non 403 (comme Flask-WTF) : 403 reste réservé au contrôle des rôles. `/admin/cours/<id>/apercu` (vue `admin_course_preview`) affiche un cours, brouillon compris, avec ses leçons assainies une seconde fois et ses médias, sous un en-tête `Content-Security-Policy` qui interdit tout script en ligne ou venu d'ailleurs, les objets et les cadres. Les médias sont servis par `/medias/cours/<nom>` (module `routes/media.py`, vue `course_media`, ouverte aux trois rôles) : le nom doit avoir la forme exacte d'un nom choisi par l'import (32 caractères hexadécimaux, `.png` ou `.mp4`), le chemin est construit à partir du cours lu en base, et la requête de lecture dépend du niveau relu en base (élève : cours publié et ouvert à son groupe ; professeur : cours attribué à l'un de ses groupes ; administrateur : tous). Un média inaccessible répond 404, comme un média inexistant. La réponse porte le type MIME enregistré, `X-Content-Type-Options: nosniff` et `Content-Security-Policy: default-src 'none'; sandbox`, et accepte la lecture par plages (`Range`, pour avancer dans une vidéo). Détails en 6.6.
- **Import d'un QCM** (SCRUM-14) : `/admin/qcm/import`, vue GET `admin_import_quiz` (formulaire : liste `course_id` des cours, brouillons et publiés, ceux déjà commencés par un élève étant affichés désactivés avec « import impossible », fichier `quiz_file`, jeton caché `csrf_token` ; envoi `multipart/form-data`) et vue POST `submit_admin_import_quiz`, liées depuis « Leçons & QCM » et l'aperçu d'un cours. La vue POST refuse d'abord un envoi annoncé trop gros (413, limite posée ensuite sur `request.max_content_length`), puis vérifie le jeton CSRF (400 sinon, rien n'est traité), lit le fichier sans dépasser sa taille maximale et appelle `import_quiz`. Réponses : 201 avec le bilan (QCM créé), 400 avec le bilan et l'emplacement de chaque erreur (QCM refusé, cours déjà commencé compris) ou avec le message du fichier illisible, 409 avec un message si un élève a commencé le cours pendant l'import (rien n'est créé), 413 (fichier trop gros), 500 avec un message sans détail technique (écriture impossible, rien n'est créé). `/admin/qcm/<id>/apercu` (vue `admin_quiz_preview`) affiche le QCM, ses questions dans l'ordre et ses bonnes réponses : c'est la **seule** page qui les montre, réservée à l'administrateur (403 pour un autre rôle, même si le cours est publié et ouvert), avec `Cache-Control: no-store`. Les deux pages étendent `base.html` comme les autres pages d'administration harmonisées par Louann (mode sombre, pied de page). L'aperçu du QCM garde une CSP stricte (`default-src 'self'`, `object-src 'none'`, `frame-src 'none'`, `base-uri 'none'`, `form-action 'self'`, plus `X-Content-Type-Options: nosniff`) : son `script-src` n'autorise, en plus de `'self'`, que le script inline de `base.html`, par son empreinte SHA-256 recalculée depuis le gabarit (`_base_layout_script_hashes` dans `routes/admin.py`), sans `'unsafe-inline'` : un script ou un gestionnaire d'événement injecté resterait bloqué. Tous ses textes sont en outre échappés par Jinja2 (aucun `|safe`). Si le script de `base.html` reçoit un jour une expression Jinja2, son empreinte ne correspondra plus et le test de la CSP le signalera. L'aperçu d'un cours liste ses QCM, sans leurs réponses. Détails en 6.6.
- **Assistance de l'élève** (SCRUM-38) : `/assistance`, vue GET `assistance` et vue POST `submit_support_ticket` (`csrf_protected` ; ticket créé : message `flash` et redirection 303 ; 400 si un champ est invalide ; 500 sans rien écrire si la base refuse), `/assistance/<ticket_id>`, vue GET `assistance_ticket` (404 si le ticket n'est pas le sien). Les trois appellent la page commune `routes/support_page.py` (`SupportSpace.STUDENT`), comme celles du professeur (`SupportSpace.TEACHER`) ; le détail est le gabarit commun `ticket_detail.html`.
- **Espace professeur** (SCRUM-37) : routes de `routes/teacher.py`, toutes `@role_required(UserLevel.TEACHER)`, alimentées par `services/teacher_space.py` ; `/professeur/etudiants?groupe=<id>&recherche=<texte>` (`groupe` vide ou absent : tous ses groupes ; 404 hors de ses groupes ; `recherche` filtre côté serveur sur « prénom nom cours », 100 caractères au plus) ; `/professeur/cours/import`, vue GET `teacher_import_course` et vue POST `submit_teacher_import_course`, qui appellent la page commune `routes/course_import_page.py` (`CourseImportSpace.TEACHER`) ; `/professeur/assistance`, vue GET `teacher_assistance` et vue POST `submit_teacher_support_ticket` (`csrf_protected` ; ticket créé : message `flash` et redirection 303 vers la page, pour qu'actualiser ne crée pas de doublon ; 400 si un champ est invalide) ; `/professeur/assistance/<ticket_id>`, vue GET `teacher_ticket_detail` (404 si le ticket n'est pas le sien). Matrice : 6.4.
- **Passage d'un QCM** (SCRUM-16) : sept routes élève dans `routes/student.py`, toutes `@role_required(UserLevel.STUDENT)` : `/qcm/<quiz_id>` (GET `qcm` : présentation ; POST `submit_qcm_start` : démarrer ou reprendre, 303 vers la question 1), `/qcm/<quiz_id>/questions/<position>` (GET `qcm_question` ; POST `submit_qcm_answer` : enregistrer puis 303 vers la question voisine ou le récapitulatif), `/qcm/<quiz_id>/terminer` (GET `qcm_terminer` : récapitulatif ; POST `submit_qcm_attempt` : soumettre, 303 vers le résultat) et `/qcm/tentatives/<attempt_id>` (GET `qcm_resultat`). Codes : 400 (jeton CSRF, réponse ou identifiant invalide), 404 (QCM fermé ou inconnu, tentative d'un autre élève), 409 (QCM non repassable déjà soumis, tentative déjà soumise), 500 (écriture refusée, rien de modifié). Gabarits `qcm.html`, `qcm_question.html`, `qcm_terminer.html`, `qcm_resultat.html` (sur `layouts/student.html` et le design system : cartes, boutons, badges, `css/student.css`, mode sombre compris, sans JavaScript obligatoire (seul `qcm.js` déplace le focus sur la question et garde le choix sélectionné, au clavier comme au toucher, entièrement visible au-dessus de la barre collée) ; les choix de réponse sont des boutons radio et des cases dessinés en CSS, contour visible dans les deux thèmes) et le macro `components/quiz_status.html`, aussi utilisé par la liste « QCM du cours » de `mes_cours.html`. Règles : 6.3.
- **Lecture et validation d'une leçon** (SCRUM-15) : trois routes élève dans `routes/student.py`, toutes `@role_required(UserLevel.STUDENT)` : `/cours/<course_id>` (GET `cours` : parcours du cours), `/lecons/<lesson_id>` (GET `lecon` : lecture) et `/lecons/<lesson_id>/terminer` (POST `submit_lesson_completion` : validation, puis 303 vers la leçon ; GET 405). Codes : 400 (jeton CSRF absent ou faux, page de la leçon avec le motif, rien d'écrit), 404 (cours ou leçon fermés à l'élève, inconnus ou d'un autre groupe, sans dire s'ils existent), 500 (écriture refusée, page de la leçon avec le motif). Gabarits `cours.html` et `lecon.html` (sur `layouts/student.html` et le design system, `css/student.css`, mode sombre compris ; la progression est un `<progress>` natif, la page de la leçon interdisant les styles en ligne), macros `components/course_step.html` (type, adresse, statut et liste des étapes) et script `js/lecon.js` (bouton désactivé et « Enregistrement… » pendant l'envoi, puis focus sur le lien de la prochaine action une fois la leçon validée ; la page marche sans JavaScript) et `qcm.js` (focus sur la question affichée, la page marche sans). Règles : 6.3.
- `/inscription` est provisoire : elle contredit la règle « comptes créés uniquement par import CSV » (voir 5.1). Elle répond 400 si un champ manque (`username`, `email`, `password`, `confirm_password`) ou si les mots de passe diffèrent, et 501 sinon.
- Les gabarits, CSS et images des pages sont dans `src/frontend/` (pages de Louann). Une adresse inconnue, ou un `abort(404)` dans une vue, affiche la page `404.html` du site, par `show_not_found_page` ; comme la page 403, son lien « Retour à l'accueil » mène au tableau de bord du rôle connecté (`current_dashboard_endpoint`), ou à `/login` sans compte. Un test vérifie que chaque fichier statique cité par un gabarit (`url_for('static', …)`) existe.

**Commandes `flask`** (`backend/cli.py`)

Les commandes se lancent depuis la racine du dépôt : c'est là que `flask` cherche le fichier `.env`.

| Commande | Effet |
|---|---|
| `flask --app src/wsgi init-db` | Crée les 19 tables dans la base `app.config["DATABASE"]` (par défaut `epidev.db`), avec `create_schema()`. Les tables déjà créées ne sont pas modifiées et les données sont conservées : on peut la relancer sans danger |
| `flask --app src/wsgi create-admin` | Crée le premier compte administrateur (niveau 2, sans groupe, mot de passe haché ; un mot de passe qui ne respecte pas la politique de 4.4 est refusé). Les valeurs viennent des variables `ADMIN_EMAIL`, `ADMIN_FIRST_NAME`, `ADMIN_LAST_NAME` et `ADMIN_PASSWORD` quand elles sont renseignées, sinon la commande les demande (mot de passe masqué, saisi deux fois). Les options `--email`, `--first-name`, `--last-name` et `--password` existent aussi |
| `flask --app src/wsgi create-student` | Crée un compte étudiant sans groupe (niveau 0) : e-mail et mot de passe saisis (même politique de mot de passe, confirmation demandée), prénom et nom en options. Commande de dépannage : les comptes se créent normalement par import CSV |
| `flask --app src/wsgi announce-openings` | Annonce aux élèves les cours qui viennent de s'ouvrir à leur groupe (une notification par élève, relançable sans danger) |
| `flask --app src/wsgi deliver-notifications` | N'envoie rien : l'envoi vers Teams est désactivé (6.8) ; la commande reste pour une tâche planifiée existante |

- Chaque commande est une fonction du module `cli.py`, décorée par `@click.command("nom")` puis `@with_appcontext` (placé juste au-dessus du `def`, après les options). `register_commands(app)`, appelée par `create_app`, ne fait qu'ajouter chacune avec `app.cli.add_command(...)`. Les définir dans `register_commands` la ferait dépasser le seuil de 40 lignes.
- `@with_appcontext` ouvre le contexte de l'application : `current_app` fonctionne dans la commande, dans le terminal comme dans les tests (`app.test_cli_runner()`). Sans lui, un test échoue avec `RuntimeError: Working outside of application context`.
- `init-db` ne contient pas de `try/except` : `create_schema` journalise déjà l'erreur puis la relance, la commande échoue avec un code de sortie différent de 0.
- `create-admin` intercepte `sqlite3.IntegrityError` (e-mail déjà utilisé) et `sqlite3.OperationalError` (tables absentes), journalise en `ERROR`, puis relance une `click.ClickException` au message en français. Le terminal affiche une seule ligne `Error: …`, sans trace, avec le code de sortie 1.
- À lancer une fois après un clonage (`init-db`, puis `create-admin`), puis `init-db` après chaque ajout de table dans le schéma. Seule exception prise en charge : la colonne `certificates.final_score_percent`, ajoutée aux bases existantes par `init-db` sans toucher aux données (à lancer **au déploiement du lot 2**, avant la première délivrance de certificat). Pour tout autre changement d'une table existante (colonne ajoutée, contrainte modifiée), supprimer `epidev.db` avant de relancer `init-db` : une base neuve est recréée avec le schéma à jour, et il faut recréer l'administrateur.
- `flask --app src/wsgi --help` ne liste `init-db` et `create-admin` que si `SECRET_KEY` est définie dans le terminal (le `.env` n'est pas encore lu à ce moment). Les commandes elles-mêmes fonctionnent avec le `.env`, et `flask --app src/wsgi create-admin --help` affiche leur aide dans tous les cas.

**Premier compte administrateur** (`create-admin`)

- **Variables `ADMIN_*`** : facultatives, pour le développement seulement. Une variable absente ou vide est demandée au clavier. En production, saisir le mot de passe au clavier plutôt que de l'écrire dans `.env`, et ne jamais y mettre un mot de passe utilisé ailleurs. `.env.example` ne contient que les noms, sans valeur.
- **Niveau** : fixé à 2 par la constante `ADMIN_LEVEL` de `cli.py`. Il n'est pas configurable : une variable permettrait de créer par erreur un étudiant ou un professeur (la base accepte les niveaux 0 et 1).
- **E-mail** : espaces retirés et passé en minuscules avant l'enregistrement. Un e-mail déjà utilisé, avec une autre casse aussi, est refusé.
- **Mot de passe** : contrôlé par `check_new_password` (10 à 128 caractères, une lettre et un chiffre ; sinon refus, rien n'est écrit), puis haché avec `generate_password_hash`, jamais affiché ni journalisé. Les logs de la commande ne contiennent ni e-mail, ni nom, ni mot de passe : un `INFO` en cas de succès, un `ERROR` en cas d'échec.
- **`must_change_password`** : le compte garde la valeur par défaut du schéma (1). Depuis SCRUM-12, l'administrateur doit donc choisir un nouveau mot de passe à sa première connexion, comme tout compte à initialiser (aucune exception par rôle) ; le mot de passe saisi dans la commande joue le rôle de mot de passe temporaire. Ce choix reste à valider avec l'équipe.

### 4.4 Mots de passe

Le mot de passe n'est **jamais stocké** : seul son hash l'est, dans `users.password_hash`. Un hash est une empreinte à sens unique : on ne peut pas retrouver le mot de passe à partir de lui, mais on peut vérifier qu'un mot de passe saisi donne la même empreinte.

| Sujet | Règle |
|---|---|
| Outil | `werkzeug.security.generate_password_hash` et `check_password_hash` : Werkzeug est installé avec Flask, aucune dépendance à ajouter. Le hash est salé (un sel aléatoire par mot de passe) |
| Où | Le hash est calculé dans le code Python, jamais en SQL. `users/insert_user`, `users/update_user_password` et `users/update_user_first_password` reçoivent un hash déjà calculé |
| Import CSV | Un mot de passe temporaire par personne, généré avec `secrets.token_urlsafe`, haché, puis affiché **une seule fois** à l'administrateur. L'utilisateur est créé avec `must_change_password = 1` |
| Premier administrateur | Créé par `flask --app src/wsgi create-admin` : le mot de passe est saisi (ou lu dans `ADMIN_PASSWORD` en développement), contrôlé par la politique de mot de passe, haché avec `generate_password_hash`, jamais affiché ni journalisé (voir 4.3) |
| Première connexion | Tant que `must_change_password = 1`, l'utilisateur n'ouvre que le formulaire `/premier-mot-de-passe` et la déconnexion (voir « Premier mot de passe (SCRUM-12) » dans les décisions). `users/update_user_first_password` enregistre le nouveau hash et remet l'indicateur à 0 en une seule instruction. Règles : 10 à 128 caractères, au moins une lettre et un chiffre, confirmation identique, différent du mot de passe temporaire. `users/update_user_password` reste réservé au futur changement de mot de passe depuis le profil |
| Mot de passe oublié | L'administrateur peut réinitialiser le mot de passe (nouveau mot de passe temporaire, A09 : voir « Réinitialisation du mot de passe par l'administrateur » dans les décisions). La réinitialisation autonome par jeton sécurisé (SCRUM-18) n'est pas réalisée : aucun canal d'envoi (e-mail) n'est choisi ; la page publique « Mot de passe oublié » n'envoie rien et renvoie vers l'administrateur |
| Logs | Jamais de mot de passe ni de hash dans les logs |
| Connexion | `authenticate_user` (`services/users.py`) vérifie toujours un hash, une fois : celui du compte, ou un **hash factice** si l'adresse n'a pas de compte. Ce hash est calculé une seule fois par processus (`get_dummy_password_hash`, mis en cache et préparé par `create_app`), avec `generate_password_hash` sans paramètre, donc la méthode et le coût de tous les vrais hash (aujourd'hui `scrypt:32768:8:1`). Le mot de passe haché est aléatoire et oublié : aucune saisie ne lui correspond, et une adresse sans compte n'ouvre jamais de session. Mesuré avant le correctif : 102 ms pour un compte existant contre 1,9 ms pour une adresse inconnue |
| Limitation | Voir 6.7 (force brute) |
| Plus tard | HTTPS hors développement (la clé secrète Flask est déjà lue dans l'environnement, voir 4.3) |

**Politique du premier mot de passe** (SCRUM-12, `backend/password_policy.py`, `check_new_password`). Les règles sont vérifiées dans cet ordre ; la première qui échoue donne le message affiché (textes dans `messages.py`, constantes `FIRST_PASSWORD_…`) et rien n'est écrit en base :

| Ordre | Règle | Réponse si elle échoue |
|---|---|---|
| 1 | Les deux champs (nouveau mot de passe, confirmation) sont remplis | 400, « Veuillez saisir le nouveau mot de passe et sa confirmation. » |
| 2 | La confirmation est identique au caractère près (casse et espaces compris, rien n'est retiré) | 400, « Le mot de passe et sa confirmation ne sont pas identiques. » |
| 3 | Au moins 10 caractères (`MIN_PASSWORD_LENGTH`) | 400 |
| 4 | Au plus 128 caractères (`MAX_PASSWORD_LENGTH`) : plafond contre les saisies démesurées, le hachage étant volontairement lent | 400 |
| 5 | Au moins une lettre et au moins un chiffre (lettres accentuées acceptées) | 400 |
| 6 | Différent du mot de passe temporaire (comparé au hash stocké avec `check_password_hash`, dans `services/users.py`) | 400, « Le nouveau mot de passe doit être différent du mot de passe temporaire. » |

Aucune autre contrainte n'est imposée : ni majuscule, ni symbole, ni liste de mots interdits. Une phrase de passe avec des espaces est acceptée. Les attributs `minlength` et `maxlength` du formulaire ne servent qu'au confort de saisie : seule la vérification côté serveur fait foi.

```python
from werkzeug.security import check_password_hash, generate_password_hash

password_hash = generate_password_hash(temporary_password)   # à l'import
is_valid = check_password_hash(user["password_hash"], typed_password)   # à la connexion
```

---

## 5. Fonctionnalités

### 5.1 Authentification (public)

| Écran | Fonctionnalités |
|---|---|
| Connexion | E-mail et mot de passe, lien « Mot de passe oublié ? » |
| Première connexion | Compte créé par import CSV : l'étudiant ou le professeur se connecte avec un mot de passe temporaire, puis **doit** choisir un mot de passe personnel (nouveau mot de passe et confirmation) avant d'ouvrir une autre page. Écran sans maquette (SCRUM-12), construit avec la mise en page de la connexion |
| Mot de passe oublié | Saisie de l'e-mail, envoi d'un lien sécurisé, retour à la connexion (écran de la maquette ; le mode de réinitialisation, par e-mail ou par l'administrateur, reste à trancher avec l'équipe — priorité Could) |

> L'écran « Création de compte » de la maquette n'est pas retenu : les comptes sont créés uniquement par l'import CSV de l'administrateur.

### 5.2 Espace étudiant

| Écran | Fonctionnalités |
|---|---|
| Tableau de bord | Salutation, carte de reprise (cours, leçon, % d'avancement) dont le bouton plein dit l'action : « Commencer le cours », « Reprendre la leçon » ou « Passer le QCM », cartes « Mes cours » (couleur de pastille propre à chaque cours), activité récente, accès à la création de ticket, recherche |
| Parcours de cours | Description, progression globale, programme numéroté : leçons (statuts Validée / En cours / Verrouillée) puis « QCM final », verrouillé tant qu'une leçon reste à terminer, la prochaine étape étant mise en évidence (liseré, pastille « Prochaine étape ») ; (SCRUM-15) page `/cours/<id>` : leçons terminées et restantes, QCM réussis, bouton « Commencer le cours », « Reprendre la leçon » ou « Passer le QCM » vers le prochain bloc, « Cours terminé » à 100 % |
| Lecture de leçon | (SCRUM-15) Fil d'Ariane (Mes cours › cours › leçon), contenu HTML assaini (texte, images et vidéos intégrés dans le HTML), sommaire du cours à droite (sous la leçon sur petit écran) avec le statut de chaque étape et la prochaine étape signalée, bouton « Terminer la leçon », liens vers l'étape précédente et la suivante (« Passer le QCM » quand la suivante est un QCM ouvert) |
| QCM | (SCRUM-16) Présentation (seuil, nombre de questions, tentatives, statut, meilleur score, historique), puis une question par page : question n / total, barre de progression, choix unique (boutons radio) ou multiples (cases à cocher), code affiché comme du texte, boutons « Précédent », « Question suivante » (« Terminer le QCM » sur la dernière question) et « Terminer le QCM » proposé dès la première question avec sa conséquence (il ouvre un récapitulatif, rien n'est soumis sans confirmation) ; la touche Entrée dans un choix active un bouton par défaut caché, « Question suivante » (jamais « Précédent »), **sans limite de temps** ; sur mobile, la barre Précédent / Suivant reste collée en bas de l'écran tant que sa place naturelle est plus bas ; récapitulatif avec les compteurs « Répondues » et « Sans réponse », les questions manquantes et les conséquences de la soumission (tentative corrigée aussitôt et non modifiable, questions sans réponse comptées fausses, seuil, repassable ou définitive) avant « Soumettre le QCM ». Ouvert dès que tous les blocs précédents sont faits |
| Résultat QCM | (SCRUM-16) Score, réussite selon le seuil figé à la soumission, questions réussies, correction détaillée question par question (réponses données / bonnes réponses), retrouvable depuis l'historique du QCM |
| Notifications | Fil d'activité daté, en heure de Paris : nouvelle leçon, QCM réussi, réponse à un ticket, certificat obtenu |
| Progression et certificats | Progression globale, certificat par cours, téléchargement PDF |
| Mes tickets / Créer un ticket | Liste (numéro `TK-001`, sujet, statut), chaque sujet ouvrant le détail du ticket (`/assistance/<id>`) : messages et réponses de l'administrateur, en lecture seule (SCRUM-38) ; formulaire sujet, catégorie (cours, QCM, certificat, compte, technique, autre), description, protégé par le jeton CSRF |
| Transverse | Recherche, mode sombre, déconnexion |

### 5.3 Espace administrateur

| Écran | Fonctionnalités |
|---|---|
| Vue d'ensemble | Indicateurs (apprenants, cours actifs, QCM terminés, tickets actifs), suivi des apprenants par groupe, actions rapides, tickets récents |
| Utilisateurs | Liste (nom, e-mail, groupe), recherche, **import CSV** (`/admin/utilisateurs/import`) : seul moyen de créer des comptes (colonnes `email`, `prenom`, `nom`, `groupe`, et `niveau` en option, 0 par défaut ; format complet en 6.6), avec un bilan ligne par ligne |
| Cours et groupes | Liste des cours (statut Brouillon / Publié, nombre de groupes et de leçons), publication, modification, association à un groupe, attribution et retrait des groupes de chaque professeur (SCRUM-36), accès à l'import d'un cours et à l'aperçu de chaque cours |
| Import d'un cours (SCRUM-13) | `/admin/cours/import` : titre, catégorie, description, groupes, un fichier HTML (chaque leçon est une balise `<section data-lesson="Titre">`) et ses médias PNG et MP4 envoyés à part ; bilan fichier par fichier (accepté ou refusé, motifs, éléments retirés du HTML). Le cours est créé en brouillon, sans notification ; aperçu sur `/admin/cours/<id>/apercu`. Écran **sans maquette**, construit sur la mise en page de l'import CSV. Règles : voir 6.6 |
| Leçons / QCM | Page d'accueil des leçons et des QCM, avec l'accès à l'import d'un QCM. La modification des leçons et des QCM reste à faire |
| Import d'un QCM (SCRUM-14) | `/admin/qcm/import` : choix d'un cours, brouillon ou publié, qu'aucun élève n'a commencé (les autres sont listés mais désactivés), fichier JSON (format en 6.6), bilan avec l'emplacement de chaque erreur ; aperçu des questions et des bonnes réponses sur `/admin/qcm/<id>/apercu`. Écran **sans maquette**, construit sur la mise en page de l'import CSV |
| Notes et résultats | Résultats par étudiant et par cours, score, statut, filtre par statut |
| Tickets | Recherche (référence `TK-007`, sujet, demandeur) combinée aux filtres **Actifs / Résolus / Archivés / Tous**, qui sont aussi les compteurs (cliquables, ils suivent la recherche) ; liste à lien étendu (statut, catégorie, dates), détail d'un ticket dont le titre suit l'état (« Répondre au ticket », « Ticket résolu », « Ticket archivé »), actions **Envoyer la réponse**, **Résoudre le ticket**, **Archiver le ticket**, **Restaurer le ticket** |

### 5.4 Espace professeur

Le professeur ne voit que les groupes que l'administrateur lui a attribués.

| Écran | Fonctionnalités |
|---|---|
| Tableau de bord | Indicateurs (élèves suivis, groupes attribués, QCM consultés, progression moyenne), suivi de mes élèves (cours, **progression du cours** = étapes terminées sur étapes du cours, comme sur la page de l'élève, **note du QCM** affichée à part, résultat), accès rapides (« Voir mes élèves », « Voir les résultats »), progression des groupes, recherche |
| Mes groupes | Une carte par groupe attribué par l'administrateur : nombre d'élèves, cours associés (brouillons signalés, message si aucun) et un seul lien « Voir les élèves » vers la liste filtrée sur ce groupe |
| Notes et résultats | « Résultats de mes élèves » : élève, cours, score, statut, filtre par statut |
| Import d'un cours | `/professeur/cours/import` (SCRUM-37), lien « Importer un cours » de « Cours suivis » : la page de l'administrateur (voir 5.3), avec la barre latérale du professeur et **seulement ses groupes** (au moins un obligatoire). Le cours est créé en brouillon ; seul un administrateur le publie. Sans groupe attribué, la page explique qu'aucun import n'est possible (pas de formulaire) |
| Mes élèves | Élèves de ses groupes (prénom, nom, groupe, cours, progression ; jamais l'e-mail), une ligne par élève et par cours ; l'indicateur « Élèves suivis » compte les élèves distincts du groupe demandé, comme le tableau de bord ; le filtre par groupe est un formulaire GET (`data-autosubmit`) dont le sélecteur affiche le groupe filtré, « Tous les groupes » rend toutes ses lignes ; la recherche se combine avec le groupe, remplit le champ au rechargement (`?recherche=`) et filtre aussi instantanément dans la page ; `?groupe=<id>` (lien « Voir les élèves ») limité à l'un de ses groupes, 404 sinon |
| Cours suivis | Cours attribués à ses groupes, brouillons compris, qu'il les ait importés ou non (décision du 2026-11-27 : la visibilité des brouillons suit les groupes attribués, sans règle de propriété) ; leçons, élèves, progression moyenne (0 tant que le cours n'est pas ouvert) |
| Assistance | « Mes tickets » : ses tickets seulement (statut affiché Actif ou Résolu, comme chez l'élève et l'administrateur : macro `components/ticket_labels.html`), création d'un ticket (sujet, catégorie, description ; CSRF), détail `/professeur/assistance/<id>` avec les réponses de l'administrateur, en lecture seule (ni réponse, ni résolution) |
| Transverse | Mode sombre, déconnexion |

Les écrans « Mes élèves », « Cours suivis », « Assistance » et l'import n'ont pas de maquette : ils reprennent les gabarits de Louann (`templates/teacher/`), branchés sur les données réelles par SCRUM-37 (voir la matrice du 6.4).

### 5.5 Gabarits et composants ajoutés par les certificats et la réinitialisation (à intégrer au design)

Aucun CSS, JavaScript ni image n'a été ajouté : les nouveaux éléments réutilisent les classes existantes (`certificate-download-button`, `download-button`, `continue-link`, `small-management-button`, `management-form`, `import-*`, `password-warning`, `password-code`), pour que la refonte visuelle les restyle sans conflit. Les boutons de téléchargement sont des formulaires `GET` (`<form method="get"><button type="submit">`) : ils gardent le style des anciens boutons désactivés.

| Fichier | Changement | Éléments à styler |
|---|---|---|
| `templates/admin/mot_de_passe_reinitialise.html` (**nouveau**) | Page affichée par `POST /admin/utilisateurs/reinitialiser-mot-de-passe` : nom, e-mail, rôle et mot de passe temporaire (`<code class="password-code" data-testid="temporary-password">`), avertissement « affiché une seule fois » (alerte Basecoat) ; reprend la mise en page de l'import CSV (`layouts/admin.html`) | Carte Basecoat, alerte `warning`, `password-code`, bouton `btn` de retour |
| `templates/admin/utilisateurs.html` | Colonne « Accès » : formulaire « Réinitialiser le mot de passe » par compte (jeton CSRF, `user_public_id`, confirmation `confirm()` sans donnée de l'utilisateur) | `form.management-form`, `button.small-management-button` |
| `templates/progression.html` | État du cours : « Certificat obtenu », « Terminé » ou « En cours » ; bouton « Télécharger PDF » actif (formulaire `GET`) quand le certificat existe, désactivé avec une explication sinon | `form` dans `.certificate-actions`, `button.download-button` |
| `templates/certificats.html` | Bouton « ↓ Télécharger » actif (formulaire `GET`) ; fenêtre de détail : numéro et résultat au QCM final (`data-number`, `data-score`) ; carte « à débloquer » : « Terminé, sans certificat » pour un cours à 100 % sans QCM final | `form` dans `.earned-actions`, `#dialog-number`, `#dialog-score-line`, `.locked-description` |
| `templates/tableau_de_bord.html` | Lien « Certificat obtenu : télécharger le PDF » sous le lien de reprise d'une carte de cours terminé | `a.continue-link` supplémentaire |

Contexte des gabarits : `progression.html` reçoit pour chaque cours `statut` (`certified`, `completed` ou `in_progress`, le texte est dans le gabarit), `certificat_id`, `certificat_numero`, `date_certificat` (déjà en heure de Paris) ; `certificats.html` reçoit `certificats` (`certificat_id`, `certificat_numero`, `score_qcm_final`) et `cours_a_debloquer` (`statut`) ; chaque cours du tableau de bord reçoit `certificat_id`. Les clés existantes sont conservées.

---

## 6. Modèle de données

Le schéma de la base est dans `queries/schema/create_tables.sql` (19 tables, 15 index, 4 triggers et 7 vues) : c'est la référence. Il est exécuté avec `executescript` (voir [4.2](#42-requêtes-sql-et-sqlite)). Les noms de tables et de colonnes sont en anglais, au pluriel pour les tables.

### 6.1 Tables

| Table | Colonnes | Remarques |
|---|---|---|
| `user_groups` | `id`, `name` | Nom unique (ex. « Web A », « Python B ») |
| `users` | `id`, `public_id`, `email`, `first_name`, `last_name`, `password_hash`, `level`, `group_id`, `must_change_password`, `created_at` | `public_id` : identifiant aléatoire et unique (32 caractères hexadécimaux, généré par la base à l'insertion) ; les adresses des pages et le HTML n'affichent que `public_id`, jamais `id`, qui reste interne (la session garde `id`). `email` unique, sans distinction de casse. `level` : 0 élève, 1 professeur, 2 administrateur (0 par défaut). `group_id` est réservé aux élèves. `must_change_password` vaut 1 par défaut : changement du mot de passe à la première connexion. `created_at` : date de création du compte (import CSV) |
| `teacher_groups` | `user_id`, `group_id` | Groupes suivis par un professeur (un professeur peut en avoir plusieurs) |
| `courses` | `id`, `title`, `description`, `category`, `is_published`, `created_at` | `category` : texte libre, optionnel (ex. `FRONT-END`, `PROGRAMMATION`). `is_published` : 0 (brouillon, par défaut) ou 1 ; un brouillon n'est jamais visible par les élèves. `created_at` : date d'import du cours |
| `group_courses` | `group_id`, `course_id`, `available_at`, `opening_notified_at` | Cours attribués à chaque groupe. `available_at` : date d'ouverture du cours pour ce groupe (UTC, `AAAA-MM-JJ HH:MM:SS`), `NULL` pour l'ouvrir tout de suite ; deux groupes peuvent avoir des dates différentes. `opening_notified_at` : date à laquelle l'ouverture a été annoncée aux élèves du groupe, `NULL` tant qu'elle ne l'est pas (voir 6.8) |
| `lessons` | `id`, `course_id`, `title`, `html_content`, `kind`, `unlock_threshold` | `html_content` : contenu complet de la leçon en HTML (texte, images, vidéos). `kind` : `normal` (bloc du parcours, par défaut), `remedial` (rattrapage) ou `bonus`. `unlock_threshold` : seuil en % du QCM final, `NULL` pour une leçon normale, obligatoire pour une leçon spéciale. L'ordre n'est pas dans la leçon mais dans `course_steps` |
| `quizzes` | `id`, `course_id`, `title`, `pass_threshold`, `is_retakable` | Plusieurs QCM par cours, sans limite de temps. Seuil de réussite en %, 70 par défaut. `is_retakable` : 1 (par défaut) = tentatives illimitées, 0 = plus de tentative dès qu'une tentative est soumise |
| `course_assets` | `id`, `course_id`, `kind`, `file_name`, `stored_name`, `mime_type`, `size_bytes`, `created_at` | Fichiers d'un cours : `kind` = `stylesheet`, `image` ou `video`. `file_name` : nom d'origine, cité par le HTML du cours, unique dans un cours. `stored_name` : nom aléatoire sur le disque, choisi par le Python, unique dans toute la base. Un élève n'obtient un fichier que si le cours lui est accessible (`assets/get_course_asset_by_stored_name_and_user`) |
| `course_steps` | `course_id`, `position`, `lesson_id`, `quiz_id` | Seule source de l'ordre d'un cours : un bloc par position (à partir de 1), qui est **soit** une leçon normale **soit** un QCM de ce cours. Le QCM final est le QCM du bloc de plus grande position. Réordonner = supprimer les blocs du cours puis les réinsérer, dans une transaction (aucune table ne référence `course_steps`) |
| `questions` | `id`, `quiz_id`, `position`, `text`, `code_snippet`, `is_multiple`, `lesson_id` | `code_snippet` est optionnel. `is_multiple` : 0 (par défaut) = choix unique (une seule bonne réponse, une seule réponse cochée), 1 = choix multiples (au moins une bonne réponse, plusieurs réponses cochées possibles). `lesson_id` : leçon du même cours dont vient la question (facultatif), pour l'admin |
| `options` | `id`, `question_id`, `position`, `text`, `is_correct` | Réponses possibles d'une question. `is_correct` : 0 ou 1 |
| `lesson_completions` | `user_id`, `lesson_id`, `completed_at` | Une ligne = une leçon terminée par un élève |
| `attempts` | `id`, `user_id`, `quiz_id`, `started_at`, `submitted_at`, `score_percent`, `passed`, `pass_threshold_at_submission` | Tentatives illimitées, toutes conservées. `pass_threshold_at_submission` : seuil du QCM au moment de la soumission, figé avec `passed` (l'historique l'affiche, pas le seuil actuel). Tant qu'elle est en cours, `submitted_at`, `score_percent`, `passed` et `pass_threshold_at_submission` sont vides (tous vides ou tous remplis) ; un élève n'a jamais deux tentatives en cours sur le même QCM. `started_at` enregistre le début de la tentative, pour l'historique (le QCM n'a pas de limite de temps) |
| `attempt_answers` | `attempt_id`, `question_id`, `option_id` | Choix cochés : un seul par question à choix unique, un ou plusieurs par question à choix multiples (clé primaire `(attempt_id, question_id, option_id)`). Le choix appartient toujours à la question (clé étrangère composée vers `options(question_id, id)`) |
| `certificates` | `id`, `user_id`, `course_id`, `issued_at`, `final_score_percent` | Un certificat par élève et par cours. `final_score_percent` : meilleur score au QCM final figé à la délivrance (0 à 100, vide pour un certificat plus ancien : la lecture du PDF utilise alors le meilleur score actuel). Colonne ajoutée aux bases existantes par `create_schema` (`_ensure_certificate_score_column`, relançable), donc par `flask init-db` |
| `tickets` | `id`, `user_id`, `subject`, `category`, `status`, `created_at`, `resolved_at`, `archived_at` | `status` : `active` (par défaut) ou `resolved`. L'archivage d'un ticket résolu renseigne `archived_at` sans supprimer le ticket ni ses messages. Les tickets archivés restent consultables par l'administrateur ; aucune suppression définitive n'est prévue. **Restauration (US27, option B, décision provisoire du 29/11)** : `POST /admin/tickets/<id>/restaurer` (administrateur, CSRF) vide `archived_at` d'un ticket archivé (`tickets/update_ticket_restored_from_archive`, écriture conditionnelle) : il redevient un ticket résolu, avec son statut, ses dates, son auteur et tous ses messages ; rien n'est supprimé ni notifié, et il peut être archivé de nouveau. La date d'archivage n'est pas conservée après une restauration (aucun journal d'audit). Le ticket archivé garde son statut `resolved` et reste visible, au statut « Résolu », par son auteur, avant comme après la restauration. Le numéro affiché `TK-001` est calculé à partir de `id` (voir 6.2) |
| `ticket_messages` | `id`, `ticket_id`, `author_id`, `message`, `created_at` | |
| `notifications` | `id`, `user_id`, `type`, `title`, `message`, `is_read`, `created_at`, `pushed_at`, `related_course_id` | `type` : `new_course` (publication ou ouverture d'un cours : seuls les élèves des groupes concernés sont notifiés, une seule fois par cours), `schedule_change` (la date d'ouverture d'un cours publié change pour un groupe), `quiz_added` (un QCM est ajouté à un cours que l'élève voit déjà), `quiz_passed`, `ticket_reply` ou `certificate`. `related_course_id` identifie le cours des notifications de publication et est NULL pour les autres types ; un index unique partiel empêche les doublons par élève et cours. `pushed_at` : date d'envoi par le canal externe (e-mail, Discord…), `NULL` tant qu'elle n'est pas envoyée (voir 6.8). Pas de lien : l'élève va lui-même sur la page concernée |
| `login_failures` | `id`, `source_key`, `account_key`, `failed_at` | Limiteur de la connexion : une ligne par échec (ou tentative en cours de vérification) des 15 dernières minutes. `source_key` et `account_key` sont des HMAC-SHA256 (clé dérivée de `SECRET_KEY`) de la source (réseau, ou identifiant d'appareil connu) et de l'adresse e-mail saisie : ni adresse IP, ni e-mail, ni mot de passe en clair. `failed_at` : horodatage Unix en secondes (REAL), donné par l'application. Les lignes sorties de la fenêtre, ou datées de plus d'une fenêtre dans le futur (horloge reculée), sont supprimées à chaque tentative |

**Règles appliquées par la base** (en plus des clés étrangères, activées par `get_connection`) :

- l'e-mail d'un utilisateur est unique ;
- `level` ne peut valoir que 0, 1 ou 2, et seul un élève (niveau 0) peut avoir un groupe ;
- un élève n'a qu'un seul certificat par cours ;
- un bloc (`course_steps`) désigne une leçon **ou** un QCM, jamais les deux ni aucun, et seulement du même cours (clés étrangères composées vers `lessons(course_id, id)` et `quizzes(course_id, id)`) ; une leçon ou un QCM n'est placé qu'une fois, et une position n'est prise qu'une fois par cours ;
- un bloc ne peut pas désigner une leçon spéciale (trigger `trg_course_steps_refuse_special_lesson`, qui lève une erreur) ;
- une leçon normale n'a pas de seuil, une leçon spéciale en a un (0 à 100), et un cours a au plus un rattrapage et un bonus (index unique partiel `idx_lessons_one_special_kind_per_course`) ;
- `courses.is_published` ne vaut que 0 ou 1 ;
- un élève ne reçoit qu'une notification de publication `new_course` par cours (index unique partiel `idx_notifications_new_course_once`) ;
- une question à choix unique n'a qu'une seule bonne réponse (triggers `trg_options_refuse_second_correct_answer` à l'insertion d'un choix et `…_on_update` à sa modification) ;
- une question ne peut être reliée qu'à une leçon du cours de son QCM (trigger `trg_questions_refuse_lesson_of_another_course`) ;
- un élève a au plus une tentative en cours par QCM (index unique partiel `idx_attempts_one_in_progress`) ;
- la date de soumission, le score, la réussite et le seuil figé d'une tentative sont tous vides ou tous remplis ;
- `questions.is_multiple` et `quizzes.is_retakable` ne valent que 0 ou 1 ;
- `lessons.kind`, `course_assets.kind`, `tickets.status` et `notifications.type` n'acceptent que les valeurs listées ci-dessus ;
- un groupe qui a encore des élèves ne peut pas être supprimé.

**Types** : booléens en `INTEGER` (0 / 1), dates en `TEXT` au format `AAAA-MM-JJ HH:MM:SS`. Les dates remplies par la base (`CURRENT_TIMESTAMP`) sont en **UTC** : les convertir à l'affichage (la France a 1 ou 2 heures d'avance).

**Choix de modélisation**

- Les clés étrangères sont activées sur chaque connexion et il n'y a pas de `ON DELETE` : une ligne encore référencée ne peut pas être supprimée (par exemple, un groupe qui a des élèves).
- Pas de colonne de vidéo, de tag, de durée limite ni de dernière connexion. Les utilisateurs, les cours, les fichiers de cours, les tickets, leurs messages et les notifications ont une date de création (`created_at`) ; les leçons et les QCM n'en ont pas. Ces colonnes pourront être ajoutées plus tard avec `ALTER TABLE` si le besoin apparaît.
- Sur les 15 index, 3 servent le limiteur de la connexion (échecs par couple source + compte, par compte, et par date pour le nettoyage) ; parmi les 12 autres, 9 portent sur les clés étrangères les plus utilisées dans les requêtes (élèves d'un groupe, tentatives d'un élève, notifications d'un utilisateur…) ; un index partiel sert la file d'envoi (`idx_notifications_unpushed`, `WHERE pushed_at IS NULL`) ; les 2 autres, uniques et partiels, limitent chaque cours à un rattrapage et un bonus (`WHERE kind <> 'normal'`) et chaque élève à une tentative en cours par QCM (`WHERE submitted_at IS NULL`). L'ancien index « une bonne réponse par question » ne convient plus aux questions à choix multiples : il est remplacé par des triggers, et `init-db` le supprime (`DROP INDEX IF EXISTS`). Les leçons et les QCM d'un cours, les blocs d'un cours, les questions d'un QCM et les choix d'une question n'ont pas d'index à part : `UNIQUE (course_id, id)` (`lessons`, `quizzes`), la clé primaire `(course_id, position)` de `course_steps`, `UNIQUE (quiz_id, position)`, `UNIQUE (question_id, position)` et `UNIQUE (course_id, file_name)` (`course_assets`) en créent déjà un, que SQLite utilise pour chercher par la première colonne.
- Un trigger n'est utilisé que pour une règle d'intégrité qu'une contrainte ne peut pas exprimer, parce qu'elle lit une autre table : refuser un bloc qui désigne une leçon spéciale, une question reliée à une leçon d'un autre cours, et une deuxième bonne réponse sur une question à choix unique (à l'insertion et à la modification du choix). Les autres triggers ne se déclenchent qu'à l'insertion, la seule écriture de ces tables. « Au moins une bonne réponse » se vérifie à l'import : les choix s'insèrent après leur question.
- Sept vues donnent une seule définition de chaque règle de l'espace élève et de la correction, lue par les requêtes au lieu d'être recopiée :

| Vue | Une ligne par | Calcule | Lue par |
|---|---|---|---|
| `open_group_courses` | Groupe × cours ouvert | Cours attribué au groupe, publié et ouvert (`available_at` vide ou passée), avec `opening_notified_at` | `student_courses`, `courses/list_group_courses_to_announce` |
| `student_courses` | Élève × cours accessible | Les cours ouverts à son groupe : toute règle d'accès élève passe par cette vue | Les vues de l'élève, `courses/list_courses_by_student`, `courses/get_course_by_id_and_user`, `notifications/insert_quiz_added_notifications_by_course`, `assets/get_course_asset_by_stored_name_and_user` |
| `student_course_steps` | Élève × bloc de ses cours accessibles | `step_type`, `title`, `is_final_quiz`, `is_done` (leçon terminée, QCM réussi), `is_open` (tous les blocs précédents faits), `can_start_attempt` (QCM ouvert, sans tentative en cours, repassable ou jamais soumis) | `steps/`, `lessons/`, `qcm/insert_attempt`, `qcm/get_quiz_by_id_and_user`, `qcm/list_questions_by_quiz_and_user`, `qcm/list_options_by_quiz_and_user` |
| `student_special_lessons` | Élève × leçon spéciale de ses cours accessibles | `best_final_score_percent`, `is_unlocked` (voir 6.3), `is_done` | `steps/`, `lessons/insert_lesson_completion`, `lessons/get_lesson_by_id_and_user` |
| `student_course_progress` | Élève × cours accessible | Blocs, leçons et QCM (totaux et faits), `last_completed_at`, `progress_percent`, `is_completed` (voir 6.3) | `progress/`, `dashboard/`, `certificates/insert_certificate` |
| `attempt_question_results` | Tentative × question de son QCM | `is_question_correct` : toutes les bonnes réponses cochées et aucune mauvaise (tout ou rien) | `qcm/update_attempt_submission` (score), `qcm/list_corrections_by_attempt` et `…_and_user`, `results/list_question_success_rates_by_quiz` |
| `student_quiz_results` | Élève × QCM de ses cours accessibles | `status` (voir 6.2), `best_score_percent`, `last_submitted_at`, `submitted_attempt_count`, `student_public_id` | `results/`, `certificates/get_certificate_by_id` |

Une vue ne contient aucune donnée : `create_tables.sql` la supprime puis la recrée (`DROP VIEW IF EXISTS` puis `CREATE VIEW`) à chaque `init-db` (l'ancienne vue `student_course_results` est aussi supprimée), donc une modification d'une vue s'applique sans supprimer `epidev.db`, contrairement à une modification de table.

### 6.2 Statuts

| Objet | Valeurs | Précision |
|---|---|---|
| Bloc (leçon ou QCM) | Validée, En cours, Verrouillée | Calculé, non stocké (`student_course_steps`). Validée : leçon terminée ou QCM réussi par au moins une tentative soumise. En cours : bloc ouvert (tous les blocs précédents sont faits) et pas encore fait. Verrouillée : un bloc précédent n'est pas fait. Tout le parcours est affiché, cadenas compris |
| Cours (« Mes cours ») | Non commencé, En cours, Terminé | Calculé (`_course_card_state`, `routes/student.py`), non stocké : Terminé à 100 %, Non commencé si aucune étape n'est faite, En cours sinon. Un seul champ, `etat` (`not_started`, `in_progress`, `completed`), commande le badge, le libellé du bouton **et** le filtre de la page (`data-status` de chaque carte, valeurs des boutons « Tous », « Non commencés », « En cours », « Terminés ») : ils ne peuvent pas se contredire. « En cours » ne contient donc plus les cours non commencés ; « Tous » les contient tous. L'ancien champ `statut` (`progress` / `completed`) est supprimé de la carte |
| Leçon spéciale | Cachée, Débloquée, Terminée | Calculé (`student_special_lessons`), affichée après le QCM final. Débloquée selon le meilleur score soumis au QCM final (voir 6.3) ; une leçon spéciale terminée reste affichée |
| Note (QCM) | Réussi, Échoué, En cours, Non commencé | Calculé pour chaque QCM d'un cours, à partir de ses seules tentatives (les leçons terminées n'entrent pas en compte), dans cet ordre : Réussi si au moins une tentative soumise a `passed = 1` (un cours réussi le reste, même si l'élève relance une tentative) ; sinon En cours si une tentative est commencée et pas encore soumise ; sinon Échoué s'il y a des tentatives soumises ; sinon Non commencé (aucune tentative démarrée, score affiché « — »). Défini une seule fois, dans la vue `student_quiz_results` (codes `passed`, `in_progress`, `failed`, `not_started`, traduits par le Python) |
| Question d'une tentative | Réussie, Ratée | Calculé (`attempt_question_results`). Réussie seulement si l'élève a coché toutes les bonnes réponses et aucune mauvaise ; une question sans réponse est ratée. La correction (bonnes réponses, choix cochés) n'est visible qu'après la soumission |
| Ticket | Actif, Résolu, Archivé | Stocké dans `tickets.status` (`active`, `resolved`) et `tickets.archived_at` (un ticket archivé est un ticket résolu). Libellés affichés : « Actif », « Résolu », « Archivé » (macro `components/ticket_labels.html`). Numéro affiché : `TK-` + `id` sur 3 chiffres (`TK-001`, `TK-002`…), calculé à l'affichage et non stocké. En SQL : `printf('TK-%03d', id)`. Un numéro supprimé n'est jamais réutilisé (`AUTOINCREMENT`) |

Les utilisateurs n'ont **pas de statut** (ni Actif, ni Invitée).

### 6.3 Règles métier

- L'espace étudiant n'est accessible qu'aux étudiants (niveau 0), l'espace professeur aux professeurs (niveau 1) et l'espace administrateur aux administrateurs (niveau 2). Les droits sont toujours vérifiés côté serveur.
- Un étudiant appartient à un seul groupe ; un administrateur n'a pas de groupe et voit tout.
- Un professeur ne voit que les groupes que l'administrateur lui a attribués, et leurs élèves.
- Un cours est créé en brouillon : il n'est visible par aucun élève tant qu'il n'est pas publié (`courses.is_published`). Un cours publié est visible par un groupe auquel il est attribué à partir de sa date d'ouverture pour ce groupe (`group_courses.available_at`, aucune date = tout de suite). L'administrateur choisit cette date et cette heure par groupe avec un sélecteur `datetime-local` (SCRUM-31) : le groupe A peut avoir le cours à 10 h et le groupe B à 14 h. La saisie est en heure de Paris ; `backend/opening_dates.py` la convertit en UTC (`AAAA-MM-JJ HH:MM:SS`, comparable à `CURRENT_TIMESTAMP`, années 2000 à 2100) et la réaffiche en heure de Paris (« 30/11/2026 à 10:00 ») ; le fuseau vient du paquet `tzdata`. Côté élève, rien ne change : tout passe par `student_courses`, qui respecte déjà `available_at`.
- Un cours est une suite ordonnée de blocs (`course_steps`) : des leçons normales et des QCM, autant que nécessaire. Tout le parcours est visible, mais dans l'ordre : un bloc est ouvert quand tous les blocs de position inférieure sont faits (leçon terminée, QCM réussi par au moins une tentative soumise). Une leçon ne peut être terminée et un QCM commencé que si leur bloc est ouvert.
- Le QCM final est le QCM du bloc de plus grande position. Si le dernier bloc est une leçon, le cours n'a pas de QCM final.
- Une question est à choix unique (une seule bonne réponse, une seule réponse cochée) ou à choix multiples (au moins une bonne réponse, plusieurs réponses cochées possibles). Elle est réussie seulement si toutes ses bonnes réponses et aucune mauvaise sont cochées (tout ou rien) ; une question sans réponse est ratée. Score d'une tentative = questions réussies ÷ questions du QCM, arrondi au pourcentage entier ; il est calculé par la requête de soumission (`qcm/update_attempt_submission`), avec la réussite (score ≥ seuil), jamais fourni par le Python. Un QCM sans question ne peut pas être soumis. L'élève peut changer ses réponses tant que la tentative n'est pas soumise.
- Un QCM est réussi à partir de son seuil (70 % par défaut). Repassable (par défaut), il accepte des tentatives illimitées et la meilleure note est retenue : un QCM réussi le reste, même après un échec ultérieur. Non repassable, il ne peut plus être commencé dès que l'élève a une tentative soumise. Un élève n'a jamais deux tentatives en cours sur le même QCM.
- Avant de commencer un QCM, l'élève voit son seuil de réussite, s'il est repassable, son meilleur score soumis et s'il est au-dessus ou en dessous du seuil (`steps/list_course_journey_by_course_and_user`, ou `qcm/get_quiz_step_by_id_and_user` pour un seul QCM).
- **Déroulement d'une tentative** (SCRUM-16, `services/quiz_attempts.py`, vues de `routes/student.py`) :
  - **Accès** : un QCM ne s'ouvre que s'il est un bloc ouvert d'un cours accessible à l'élève (publié, attribué à son groupe, ouvert, tous les blocs précédents faits) ; le contrôle est dans le SQL des requêtes `_and_user`. Sinon, et pour un identifiant inconnu ou démesuré (au-delà de 2⁶³ − 1), la réponse est 404, jamais 403 : l'existence du QCM n'est pas révélée. Les sept routes portent `@role_required(UserLevel.STUDENT)` (403 pour un autre rôle, `/login` sans session).
  - **Démarrage** : `POST /qcm/<id>` (`submit_qcm_start`) insère la tentative avec `qcm/insert_attempt`, qui ne crée rien si l'élève ne peut pas commencer (`can_start_attempt`) ; une tentative déjà en cours est reprise. Deux clics ou deux onglets aboutissent donc à la même tentative (index unique partiel). Un QCM non repassable déjà soumis répond 409.
  - **Réponses** : chaque bouton de la page d'une question (`POST /qcm/<id>/questions/<n>`, champs `attempt_id`, `option_id` répété, `action` = `previous`, `next` ou `finish`) enregistre la réponse en base avant de naviguer. Dans une transaction : `qcm/delete_attempt_answers_by_attempt_and_question` (qui prend le verrou d'écriture), relecture de la tentative et des choix, puis un `qcm/insert_attempt_answer` par choix. Sont refusés (400, ancienne réponse gardée) : identifiant malformé (seuls des chiffres ASCII, 18 au plus), choix en double, plus de 10 choix, choix d'une autre question ou d'un autre QCM, plusieurs choix pour une question à choix unique, action inconnue. Aucun choix efface la réponse. Une tentative soumise entre-temps (autre onglet) répond 409, sans écriture. Les réponses survivent donc à un rechargement et à un retour en arrière, sans stockage côté navigateur ni JavaScript.
  - **Soumission** : `GET /qcm/<id>/terminer` donne le nombre de questions répondues et sans réponse, liste celles-ci (elles compteront fausses) et énumère les conséquences d'une soumission immédiate (tentative corrigée aussitôt et non modifiable, nombre de questions comptées fausses, seuil, QCM repassable ou note définitive d'après `is_retakable`) ; `POST /qcm/<id>/terminer` (`submit_qcm_attempt`, champ `attempt_id`) appelle `qcm/update_attempt_submission`, qui calcule et fige en une instruction le score, `passed` et `pass_threshold_at_submission`. La tentative et l'accès au QCM sont relus dans la même transaction : la tentative d'un autre élève ou d'un autre QCM est annulée (404). Le navigateur n'envoie aucun score : un champ `score_percent` ou `passed` ajouté est ignoré. Une tentative déjà soumise n'est pas modifiée et renvoie vers le même résultat (double clic, autre onglet).
  - **Notation** : question réussie seulement si toutes ses bonnes réponses et aucune mauvaise sont cochées (tout ou rien, vue `attempt_question_results`), choix multiples compris ; score = arrondi SQLite (à l'entier le plus proche, demi vers le haut) de 100 × questions réussies ÷ questions ; réussite si score ≥ seuil du QCM au moment de la soumission.
  - **Résultat** : `/qcm/tentatives/<id>` (`qcm_resultat`) lit `qcm/get_submitted_attempt_by_id_and_user` et `qcm/list_corrections_by_attempt_and_user` : seulement pour l'élève propriétaire et une tentative soumise (404 sinon). C'est la seule page élève qui contient `is_correct`. La requête rend aussi `is_retakable` et `is_final_quiz` (le QCM est le dernier bloc du cours) : le score et le statut (Réussi / Échoué) sont mis en avant, un échec rappelle le seuil et si le QCM est repassable, et « Voir mon certificat » (lien `/certificats#certificat-<id>`, carte portant cette ancre) n'apparaît que pour une réussite du **QCM final** dont le certificat est délivré (`_result_certificate_id`, `_certificate_ids_by_course` ; l'identifiant vient du compte, jamais de la requête) ; une réussite sans certificat (QCM intermédiaire) n'affiche aucun lien, et une réussite du QCM final sans certificat renvoie à la règle de délivrance. Les pages d'une tentative et du résultat portent `Cache-Control: no-store`.
  - **Erreurs** : une erreur SQLite pendant le démarrage, une réponse ou la soumission annule toute la transaction (l'ancienne réponse ou la tentative en cours restent intactes) et répond 500 avec un message, sans détail technique.
  - **Progression** : rien n'est stocké en plus ; un QCM réussi est un bloc fait (`student_course_steps.is_done`), qui ouvre le bloc suivant et compte dans `student_course_progress` (« Mes cours », « Progression », tableau de bord). La meilleure note et le statut viennent de `student_quiz_results` (`qcm/list_quiz_steps_by_user` pour « Mes cours »).
- **Lecture et validation d'une leçon** (SCRUM-15, `services/lesson_reading.py`, vues de `routes/student.py`) :
  - **Parcours élève** : le titre d'une carte de « Mes cours » ou du tableau de bord, et le bouton « Voir le cours » / « Revoir le cours » de « Mes cours » ou du tableau de bord quand il ne reste aucune étape à faire, mènent à la page du cours ; « Commencer le cours », « Reprendre la leçon » et « Passer le QCM » mènent directement à la prochaine étape `/cours/<id>` ; quand il ne reste qu'une leçon spéciale, le bouton la nomme (« Voir la leçon bonus », « Voir la leçon de rattrapage ») et reste discret, car elle est facultative ; ses étapes sont listées dans l'ordre des blocs (leçons et QCM, statut Validée, En cours ou Verrouillée, meilleur score d'un QCM), puis les leçons spéciales débloquées (Terminée ou Débloquée). Seules les étapes ouvertes sont des liens. La page d'une leçon affiche son HTML, le sommaire du cours et la suite du parcours.
  - **Accès** : le cours doit être accessible à l'élève (`student_courses` : publié, attribué à son groupe, ouvert) et la leçon être un bloc ouvert ou une leçon spéciale débloquée (`lessons/get_lesson_by_id_and_user`). Sinon, et pour un identifiant inconnu ou démesuré, la réponse est 404, jamais 403 : l'existence du cours ou de la leçon n'est pas révélée. Le contrôle est dans le SQL, pas dans l'interface : une adresse tapée à la main ne contourne rien.
  - **Affichage** : `render_lesson_html` assainit le HTML une seconde fois et remplace chaque média cité par l'adresse `/medias/cours/<nom>`, elle-même contrôlée (6.6) ; seul ce résultat est inséré avec `|safe`. La page porte une CSP (`default-src 'self'`, scripts du site et ceux de `base.html` par leur empreinte, `base_layout_script_hashes` de `security.py`, sans `'unsafe-inline'`, `object-src` et `frame-src` à `'none'`) et `X-Content-Type-Options: nosniff` ; `frame-ancestors 'none'` est ajouté par la protection contre le clickjacking.
  - **Validation** : manuelle, par le bouton « Terminer la leçon » (`POST /lecons/<id>/terminer`, champ `csrf_token`). Ouvrir une leçon ne la termine pas. L'élève est toujours celui de la session : un champ `user_id` ajouté au formulaire est ignoré. Une seule instruction, `lessons/insert_lesson_completion`, insère la ligne seulement si la leçon est ouverte à l'élève et ne fait rien si elle est déjà terminée (clé primaire `(user_id, lesson_id)`, `ON CONFLICT DO NOTHING`) : double clic, second onglet, rechargement ou requêtes simultanées ne créent jamais de doublon (testé avec 8 requêtes simultanées). Si rien n'est inséré, la leçon est relue dans la même transaction : déjà terminée, la page revient sans erreur ; fermée, la réponse est 404 sans écriture. La réponse est une redirection 303 vers la leçon, ancrée sur la carte « Suite du parcours » (`/lecons/<id>#suite-du-parcours`, Post/Redirect/Get) ; le message « Leçon enregistrée comme terminée. » n'est affiché qu'une fois (message flash), avec l'étape suivante ouverte (ou « Vous avez terminé toutes les étapes de ce cours. » pour la dernière leçon d'un cours terminé), et le lien de la prochaine action (étape suivante, sinon « Retour au programme du cours ») reçoit le focus (`lecon.js`, après `load`, attribut `data-focus-after-completion`, décrit par le message `aria-describedby`). Une erreur SQLite annule la transaction et répond 500 avec un message, sans détail technique.
  - **Stockage** : la table `lesson_completions` (une ligne par élève et par leçon, date `completed_at`) ; rien d'autre n'est stocké. Les statuts, les pourcentages et le bloc à reprendre sont calculés par les vues (`student_course_steps`, `student_special_lessons`, `student_course_progress`) : l'état survit à une déconnexion et à un redémarrage, et la progression d'un élève ne dépend que de ses propres lignes. Aucune route ne supprime une validation.
  - **Déverrouillage** : terminer une leçon fait de son bloc un bloc fait, qui ouvre le bloc suivant (leçon ou QCM). Un QCM s'ouvre donc quand toutes les étapes qui le précèdent sont faites (leçons terminées, QCM précédents réussis) ; une leçon placée après un QCM ne s'ouvre qu'une fois ce QCM réussi. Un échec au QCM ne retire rien et n'ouvre rien ; les tentatives précédentes restent comptées (SCRUM-16 inchangé). Un cours sans bloc affiche « Ce cours ne contient encore aucune leçon. » et 0 %. Les leçons spéciales se lisent et se terminent comme les autres une fois débloquées, sans compter dans la progression.
  - **Progression** : la page du cours, le sommaire, « Mes cours », « Ma progression » et le tableau de bord lisent tous `student_course_progress` (blocs faits ÷ blocs du cours) : ils affichent le même pourcentage. À 100 %, la page du cours affiche « Cours terminé ».
  - **Prochaine étape et reprise** : une seule règle, la requête `dashboard/list_next_steps_by_student` (lue par `list_next_steps`, `services/lesson_reading.py`) : dans chaque cours, le premier bloc ouvert et pas encore fait, sinon la première leçon spéciale débloquée et non faite ; la requête renvoie aussi `lesson_kind` (NULL pour un bloc, `bonus` ou `remedial` pour une leçon spéciale), recopié dans `NextStep.lesson_kind` et dans le champ `genre` des cartes du tableau de bord (`bloc`, `bonus` ou `remedial`) pour que les boutons nomment la leçon. Elle sert au tableau de bord (prochaine étape de chaque carte ; bouton « Commencer le cours » tant qu'aucune leçon n'est commencée, sinon « Reprendre la leçon », ou « Passer le QCM » ; la carte de reprise choisit d'abord le cours de la dernière leçon terminée s'il lui reste un **bloc**, sinon le premier cours qui a un bloc à faire, et seulement ensuite une leçon spéciale : un cours à commencer ou à reprendre passe avant un bonus facultatif), à « Mes cours » (bouton de reprise de chaque carte ; « Revoir le cours » ouvre la page du cours quand tout est fait, « Voir la leçon bonus » ou « Voir la leçon de rattrapage » quand il ne reste qu'elle), à la page du cours et au sommaire d'une leçon, où elle est signalée par la pastille « Prochaine étape ». Sans étape à faire, le tableau de bord propose « Découvrir mes cours ».
  - **Limites** : la validation est déclarative (aucun temps de lecture ni défilement exigé, pas de règle métier en ce sens) ; un cours dépublié ou retiré du groupe disparaît pour l'élève, ses validations restent en base ; deux validations dans la même seconde ont la même date (`CURRENT_TIMESTAMP`), ce qui peut inverser leur ordre dans « Activité récente » ; un certificat est délivré à 100 % si le cours a un QCM final réussi (voir « Certificats »).
  - **Certificats** : la validation d'une leçon déclenche la délivrance du certificat (voir « Certificats » plus bas) ; la route ne dépend pas de son succès : un échec est journalisé et la validation reste enregistrée (SCRUM-15 inchangé).
- Une question peut être reliée à une leçon du même cours : l'admin voit de quelle leçon elle vient et son taux de réussite (`results/list_question_success_rates_by_quiz`).
- Statistiques d'un QCM (graphiques admin et professeur) : elles portent sur le **meilleur score soumis de chaque élève**, jamais sur chaque tentative, et seulement sur les élèves qui voient le cours (vue `student_quiz_results`) ; les tentatives en cours sont ignorées. Moyenne, minimum, maximum, taux de réussite (élèves ayant réussi ÷ élèves ayant soumis) et histogramme en 10 tranches de 10 % (`results/list_quiz_stats_by_course`, `results/list_quiz_score_distribution_by_quiz`, et leurs versions `_and_teacher` limitées aux groupes du professeur).
- L'historique d'un élève (`qcm/list_attempts_by_user`) liste toutes ses tentatives soumises, la plus récente d'abord : la réussite et le seuil y restent ceux figés à la soumission (`attempts.pass_threshold_at_submission`), même si le seuil du QCM a changé depuis.
- Leçons spéciales, au plus une de chaque par cours, hors des blocs et affichées après le QCM final : le **rattrapage** est débloqué si l'élève a au moins une tentative soumise au QCM final et que son meilleur score soumis est inférieur à `unlock_threshold` ; le **bonus** est débloqué si ce meilleur score est supérieur ou égal à `unlock_threshold`. Une leçon spéciale terminée reste visible. Les leçons spéciales ne comptent pas dans la progression.
- La progression d'un cours = blocs faits ÷ blocs du cours, arrondie au pourcentage entier (0 % pour un cours sans bloc). Elle est calculée en SQL, une seule fois, dans la vue `student_course_progress` (`progress_percent`, voir [queries/README.md](../queries/README.md)). À 100 %, le cours est terminé (`is_completed`).
- **Certificats** (SCRUM-34, A03 ; règle à confirmer contre les critères d'acceptation de SCRUM-34, voir les décisions). Code : `services/certificates.py` (délivrance, listes, PDF), `certificate_pdf.py` (écriture du PDF), `routes/certificate_download.py` (réponse HTTP), requêtes de `queries/certificates/`.
  - **Conditions** : le cours est accessible à l'élève (`student_course_progress`), terminé à 100 % (`is_completed`) et son QCM final (dernier bloc) est réussi (`student_course_steps.is_final_quiz` et `is_done`) ; le seuil exigé est celui de chaque QCM (70 % par défaut, figé à chaque soumission). Tout est contrôlé dans `certificates/insert_certificate`, qui ne fait rien si les conditions manquent ou si le certificat existe déjà. Un cours sans QCM final (dernier bloc : une leçon) ne délivre rien : décision à prendre (voir le rapport du lot 2 : option « 100 % suffit »).
  - **Délivrance** : `award_certificates` (une transaction : certificat et notification `certificate` « Certificat obtenu : <cours> », sans donnée personnelle) est appelée après chaque leçon terminée et chaque QCM soumis, puis à l'ouverture du tableau de bord, de « Ma progression » et de « Mes certificats » (rattrapage : un cours terminé avant cette fonctionnalité reçoit son certificat à la première visite). Un échec est journalisé (`CertificateError`) sans empêcher l'étape ni la page ; la délivrance est retentée au prochain affichage. Aucun doublon : contrainte `UNIQUE (user_id, course_id)` et `ON CONFLICT DO NOTHING` (testé avec 6 appels simultanés) ; la notification n'est créée que pour la ligne réellement insérée. Seuls les cours certifiables (`is_certifiable`) et sans certificat sont tentés : une page affichée plusieurs fois n'ouvre aucune écriture.
  - **Durée de vie** : un certificat n'est jamais supprimé ni retiré (aucune route d'écriture) ; une nouvelle tentative au QCM final, une modification du cours (nouveau QCM final, leçon ajoutée), sa dépublication ou un changement de groupe de l'élève ne le modifient pas, et le PDF garde le score figé. Un certificat obtenu reste listé dans « Mes certificats » même si le cours n'est plus accessible.
  - **PDF** : `GET /certificats/<id>/telecharger` (élève, `certificat_pdf`) ne sert que le certificat du compte connecté (propriété vérifiée dans le SQL : celui d'un autre élève ou un identifiant inconnu répond 404) ; `GET /admin/certificats/<id>/telecharger` (administrateur, `admin_certificat_pdf`, sans lien dans l'interface : aucun écran administrateur ne liste les certificats) lit n'importe quel certificat ; le professeur n'a aucun accès. Réponse `application/pdf` en pièce jointe (`certificat-CERT-001.pdf`), `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`. Panne SQLite ou PDF : 500 avec un message sans détail technique. PDF 1.4 d'une page A4 paysage, polices standard Helvetica (largeurs AFM embarquées), texte WinAnsi (cp1252) : un caractère hors cp1252 est remplacé par sa lettre de base ou par « ? » (« Łukasz » devient « ?ukasz »), les nom et titre trop longs sont réduits puis coupés. Vérifié avec `pypdf` et `pymupdf` (hors dépôt, non ajoutés aux dépendances) : texte extrait, rendu visuel, métadonnées.
  - **Affichage** : un seul état par cours, `certified` (« Certificat obtenu »), `completed` (« Terminé », sans certificat) ou `in_progress` (« En cours »), lu par « Ma progression », « Mes certificats » et le tableau de bord (lien « télécharger le PDF » sur la carte du cours).

### 6.4 Niveaux d'accès

| Niveau | Nom | Droits |
|---|---|---|
| 0 | Étudiant (`student`) | Suit ses cours, passe les QCM, consulte ses résultats, crée des tickets |
| 1 | Professeur (`teacher`) | Consulte les groupes qui lui sont attribués, leurs cours, leurs élèves et leurs résultats. Importe des cours, seulement pour ses groupes. Crée des tickets et ne lit que les siens |
| 2 | Administrateur (`admin`) | Tous les droits d'un professeur sans limite de groupe, plus la gestion des utilisateurs, des groupes et des cours. Importe les cours et les QCM pour tous les groupes |

Un niveau plus élevé reprend les droits des niveaux inférieurs sur les données, à l'exception du passage des QCM, réservé aux étudiants. Il les exerce depuis son propre espace : les pages d'un espace ne sont ouvertes qu'à son rôle, administrateur compris (403 sinon). Le niveau est stocké dans la colonne entière `users.level`, limitée aux valeurs 0, 1 et 2 ; le code utilise des constantes nommées, jamais les chiffres directement.

**Permissions de l'administrateur (SCRUM-36, ROLE-01)**. Toutes les routes ci-dessous portent `@role_required(UserLevel.ADMIN)` : le niveau est relu en base à chaque requête (403 pour un professeur ou un élève, `/login` sans session, avant toute lecture ou écriture) et chacune est classée dans `ACCESS_RULES` (`tests/backend/routes/test_routes.py`). Chaque mutation exige en plus le jeton anti-CSRF de la session (décorateur `csrf_protected` de `security.py`, ou contrôle propre aux imports) : sans jeton valide, 400 et rien n'est écrit. Les messages de résultat passent par `flash` (session), jamais par l'adresse.

| Domaine | Route | Méthode | Contrôles serveur | Service et requêtes |
|---|---|---|---|---|
| Tableau de bord | `/admin/tableau-de-bord` | GET | Rôle ; indicateurs, activité récente et profil relus en base à chaque requête | `dashboard/get_dashboard_summary`, `dashboard/list_recent_learners`, `dashboard/list_recent_submissions`, `dashboard/list_recent_tickets`, `get_current_user` |
| Comptes | `/admin/utilisateurs` | GET | Rôle ; recherche paramétrée, bornée à 100 caractères (au-delà de 50 000, SQLite refusait le motif `LIKE` : erreur 500) | SQL de la vue (Louann) |
| Comptes | `/admin/utilisateurs/import` | GET, POST | Rôle ; POST : taille (413) puis CSRF (400) avant lecture du fichier ; bilan `no-store` | `services/user_import.py` (SCRUM-9) |
| Comptes | `/admin/utilisateurs/reinitialiser-mot-de-passe` | POST | Rôle, CSRF (400 sans jeton) ; compte désigné par son `public_id` (32 caractères hexadécimaux, sinon refus) ; élèves et professeurs seulement (un administrateur est refusé, le sien compris) ; mot de passe temporaire aléatoire affiché une fois dans la réponse (`no-store`), jamais par flash, adresse ni journal ; refus : message flash et retour à la liste, rien n'est écrit ; GET : 405 | `services/password_reset.py` (`users/get_user_by_public_id`, `users/update_user_temporary_password`) |
| Certificats | `/admin/certificats/<id>/telecharger` | GET | Rôle ; lecture seule ; certificat inconnu : 404 | `services/certificates.load_certificate` (`certificates/get_certificate_by_id`) |
| Cours | `/admin/cours-groupes` | GET | Rôle | SQL de la vue, `administration.list_teacher_assignments` |
| Cours | `/admin/cours/<id>/modifier` | POST | Rôle, CSRF ; titre obligatoire, longueurs de l'import ; cours inconnu refusé | `administration.update_course_details` (`courses/update_course`) |
| Cours | `/admin/cours/<id>/statut` | POST | Admin, CSRF ; état explicite publié/brouillon ; notification des élèves des groupes dans la même transaction, sans doublon | `administration.set_course_publication` (`courses/get_course_by_id`, `courses/update_course_publication`, `announce_open_courses`) |
| Cours | `/admin/cours/import`, `/admin/cours/<id>/apercu`, `/admin/lecons/<id>/apercu` | GET, POST / GET | SCRUM-13 ; aperçu de leçon indépendant (HTML assaini, médias résolus, CSP) | `services/course_import.py`, `services/course_media.py` |
| Cours | `/admin/cours/<id>/dupliquer`, `/admin/lecons/<id>/dupliquer` | POST | Admin, CSRF ; copie de cours en brouillon non attribué (contenus, parcours, QCM et médias) ou duplication d'une leçon normale après sa source, **seulement dans un brouillon qu'aucun élève n'a commencé** (refus avec motif sinon, rien n'est écrit ; contrôle et écriture sous le même verrou SQLite) ; aucune progression, tentative ou note copiée | `services/course_duplication.py` (`lessons/insert_lesson_copy_unless_course_published_or_started`) |
| Groupes | `/admin/groupes/creer` | POST | Rôle, CSRF ; nom obligatoire, 100 caractères au plus, unique | `administration.create_group` (`groups/get_group_by_name`, `groups/insert_group`) |
| Groupes | `/admin/groupes/<id>/supprimer` | POST | Rôle, CSRF ; groupe inconnu refusé ; **groupe avec au moins un élève refusé** (message avec le nombre d'élèves, rien n'est modifié) ; groupe vide : une transaction détache professeurs et cours puis le supprime. La première écriture (`groups/delete_teacher_groups_by_group_without_students`) prend le verrou d'écriture, puis le nombre d'élèves est relu sous ce verrou : un changement de groupe concurrent ne peut pas contourner le contrôle | `administration.delete_group` (`groups/delete_teacher_groups_by_group_without_students`, `groups/get_group_with_student_count_by_id`, `courses/delete_group_courses_by_group`, `groups/delete_group`) |
| Groupes | `/admin/groupes/associer-cours` | POST | Rôle, CSRF ; identifiants en chiffres ASCII (18 au plus) ; groupe et cours existants ; pas de doublon ; date d'ouverture facultative, en heure de Paris, validée puis stockée en UTC ; annonce de l'ouverture dans la même transaction | `administration.assign_course_to_group` (`courses/get_group_course_by_group_and_course`, `courses/insert_group_course`, `announce_open_courses`) |
| Groupes | `/admin/groupes/horaire-cours` | POST | Admin, CSRF ; date `datetime-local` en heure de Paris, validée et stockée en UTC, date vide = immédiat (bouton « Ouvrir maintenant ») ; cours publié : notification `schedule_change` (date en heure de Paris) si la nouvelle date est future, sinon annonce de l'ouverture, dans la même transaction | `administration.update_group_course_schedule` (`groups/get_group_by_id`, `courses/get_course_by_id`, `courses/get_group_course_by_group_and_course`, `courses/update_group_course_availability`, `notifications/insert_schedule_change_notifications_by_group_and_course`) |
| Professeurs | `/admin/groupes/attribuer-professeur` | POST | Rôle, CSRF ; professeur désigné par son `public_id` (jamais son `id`), compte de niveau 1 seulement ; groupe existant ; pas de doublon | `administration.assign_teacher_to_group` (`users/get_user_by_public_id`, `groups/get_teacher_group_by_teacher_and_group`, `groups/insert_teacher_group`) |
| Professeurs | `/admin/groupes/retirer-professeur` | POST | Mêmes contrôles ; attribution absente signalée | `administration.remove_teacher_from_group` (`groups/delete_teacher_group`) |
| Leçons et QCM | `/admin/lecons-qcm` | GET | Rôle | SQL de la vue (Louann) |
| QCM | `/admin/qcm/import`, `/admin/qcm/<id>/apercu` | GET, POST / GET | SCRUM-14 (CSRF, taille, validation JSON, cours qu'aucun élève n'a commencé, contrôlé sous le verrou d'écriture : 400, ou 409 si un élève le commence pendant l'import) ; seul écran qui montre `is_correct` | `services/quiz_import.py`, `services/quiz_preview.py` |
| Notes | `/admin/notes-resultats` | GET | Rôle ; lecture seule | SQL de la vue (Louann) |
| Aperçu étudiant | `/admin/apercu-etudiant`, `/admin/apercu-etudiant/mes-cours` | GET | Admin seulement (403 pour un étudiant ou un professeur, redirection vers `/login` sans session) ; lecture seule, aucune écriture, session et vérification de rôle de l'administrateur inchangées ; **données fictives** (un cours non commencé, un en cours, un terminé), ni base ni compte réel lus ; les gabarits `tableau_de_bord.html` et `mes_cours.html` de l'élève sont réutilisés avec `preview=True` : bandeau « Aperçu étudiant — données fictives » avec retour à l'administration, menu de l'aperçu, et chaque action (reprendre, certificat, ticket) remplacée par un lien inactif (`aria-disabled`, sans `href`) | `services/student_preview.py` |
| Tickets | `/admin/tickets`, `/admin/tickets/<id>` | GET | Rôle ; arguments `status` (`active` par défaut, `resolved`, `archived`, `all` : liste blanche) et `q` (recherche de 100 caractères au plus) lus par `parse_ticket_list_state` ; ticket inconnu : retour à la liste, filtre et recherche gardés | `tickets/list_admin_tickets`, `tickets/get_admin_ticket_status_counts`, `tickets/get_ticket_by_id`, `tickets/list_ticket_messages_by_ticket` |
| Tickets | `/admin/tickets/<id>/repondre` | POST | Rôle, CSRF ; réponse de 1 à 5 000 caractères ; auteur = administrateur relu en base, jamais un champ du formulaire ; ticket actif seulement ; message et notification `ticket_reply` dans une transaction | `administration.reply_to_ticket` (`tickets/get_ticket_by_id`, `tickets/insert_ticket_message`, `notifications/insert_notification`) |
| Tickets | `/admin/tickets/<id>/resoudre` | POST | Rôle, CSRF ; un ticket déjà résolu garde sa date | `administration.resolve_ticket` (`tickets/update_ticket_status`) |
| Tickets | `/admin/tickets/<id>/archiver` | POST | Rôle, CSRF ; ticket résolu seulement ; archivage distinct de la résolution ; aucune suppression définitive ; historique conservé et consultable depuis le filtre « Tickets archivés » | `administration.archive_ticket` (`tickets/get_ticket_by_id`, `tickets/archive_ticket`) |
| Tickets | `/admin/tickets/<id>/restaurer` | POST | Rôle, CSRF ; ticket archivé seulement (sinon message, rien n'est écrit) ; redevient résolu ; statut, dates, auteur et messages conservés ; aucune notification (US27, option B provisoire) | `administration.restore_ticket` (`tickets/get_ticket_by_id`, `tickets/update_ticket_restored_from_archive`) |

Contrôles communs : un identifiant d'adresse de plus de 18 chiffres ne correspond à aucune route (convertisseur `int` borné, `BoundedIntegerConverter` dans `routes/__init__.py`) et répond 404 au lieu d'une erreur 500, pour tous les rôles ; une erreur SQLite pendant une mutation annule la transaction et réaffiche la page avec un message. **Non fourni à l'administrateur** (aucune route, à prévoir dans une story dédiée) : modifier ou supprimer un compte, changer le groupe d'un élève après l'import, retirer un cours d'un groupe (la requête `courses/delete_group_course` existe), modifier les questions et les réponses d'un QCM, rouvrir un ticket. Les vues de lecture de Louann gardent leur SQL dans le Python (dette signalée, hors périmètre).

**Permissions du professeur (SCRUM-37, ROLE-02)** — décisions Jira du 27/10/2026. Toutes les routes ci-dessous portent `@role_required(UserLevel.TEACHER)` (niveau relu en base à chaque requête : 403 pour un élève ou un administrateur, `/login` sans session) et sont classées dans `ACCESS_RULES`. L'identifiant du professeur vient toujours du compte relu en base (`get_current_user`), jamais de la requête ; chaque lecture joint `teacher_groups` dans le SQL (`services/teacher_space.py`).

| Domaine | Route | Méthode | Contrôles serveur | Service et requêtes |
|---|---|---|---|---|
| Tableau de bord | `/professeur/tableau-de-bord` | GET | Rôle ; ses groupes seulement (zéros sans groupe) | `teacher_space.load_dashboard` (`dashboard/get_dashboard_summary_by_teacher`, `results/list_recent_results_by_teacher`, `dashboard/list_group_progress_by_teacher`) |
| Groupes | `/professeur/groupes` | GET | Rôle ; groupes de `teacher_groups` (état vide sans groupe) | `groups/list_groups_with_student_count_by_teacher`, `courses/list_group_courses_by_teacher` |
| Élèves | `/professeur/etudiants` | GET | Rôle ; `?groupe=` : vide (tous ses groupes) ou chiffres ASCII (18 au plus) d'un de **ses** groupes, sinon 404 ; `?recherche=` ; élèves de niveau 0 de ses groupes, sans e-mail | `progress/list_student_progress_by_teacher` |
| Cours | `/professeur/cours` | GET | Rôle ; cours de ses groupes | `courses/list_group_courses_by_teacher`, `dashboard/list_group_progress_by_teacher` |
| Résultats | `/professeur/resultats` | GET | Rôle ; élèves de ses groupes, QCM de leurs cours ouverts ; jamais `is_correct` | `results/list_results_by_teacher` |
| Import d'un cours | `/professeur/cours/import` | GET, POST | Rôle ; POST : taille (413) puis CSRF (400) avant lecture des fichiers ; groupes relus en base : un groupe qui n'est pas le sien (inconnu, malformé, ajouté à la main) refuse tout l'import (403) ; au moins un groupe ; sans groupe : 403 ; validation HTML, PNG, MP4 et écriture tout ou rien identiques à SCRUM-13 ; cours en brouillon | `routes/course_import_page.py` (page commune), `services/course_import.py` |
| Assistance | `/professeur/assistance` | GET, POST | Rôle ; ses tickets seulement ; POST : CSRF (400), sujet 5-150, description 10-5 000, catégorie en liste blanche (400) ; auteur = compte relu en base, jamais un champ du formulaire ; ticket et premier message dans une transaction (500 et rien d'écrit si la base refuse) ; création suivie d'une redirection 303 (Post/Redirect/Get) : actualiser la page ne renvoie pas le formulaire | `services/support_tickets.py` (`tickets/list_tickets_by_user`, `tickets/insert_ticket`, `tickets/insert_ticket_message`) |
| Assistance | `/professeur/assistance/<id>` | GET | Rôle ; propriété vérifiée dans le SQL : ticket d'un autre ou inexistant → 404 (même réponse) ; lecture seule | `tickets/get_ticket_by_id_and_user`, `tickets/list_ticket_messages_by_ticket_and_user` |

**Interdit au professeur** (403 avant toute lecture ou écriture, testé) : toute route `/admin/…`, dont l'import de comptes, la création, la suppression et l'attribution des groupes (il ne peut ni s'attribuer ni se retirer un groupe), la publication et la modification d'un cours, l'import et l'aperçu des QCM, la réponse à un ticket et sa résolution ; l'espace élève, dont le passage des QCM. Aucun droit de modification des cours ou des QCM n'est donné au professeur (aucune décision métier). **Limites restantes** : le professeur ne modifie ni ne supprime le cours qu'il a importé (un administrateur le publie ou le modifie) ; il ne peut pas répondre à un ticket ouvert (seul l'administrateur écrit) ; « Voir les élèves » n'ouvre pas de fiche individuelle d'élève ; les accès rapides du tableau de bord (gabarit de Louann) ne sont pas des liens ; « Cours suivis » ne distingue pas un brouillon d'un cours publié (le brouillon compte 0 % dans la moyenne) ; actualiser la page du bilan d'un import de cours ne crée plus de second brouillon (jeton d'envoi à usage unique, voir 6.6 ; corrigé après l'audit E2E du 27/11/2026). Dettes corrigées après l'audit E2E du 27/11/2026 : la balise de `static/js/theme.js`, fichier alors inexistant, est retirée des gabarits administrateur (le mode sombre est dans `base.html` ; le fichier `theme.js` a été créé ensuite, lot UX/UI du 29/11/2026, pour les deux pages à CSP stricte, l'aperçu d'un cours et la modification d'une leçon), et le lien de retour de la page 404 suit le rôle connecté. **Lien avec SCRUM-15** : l'élève termine ses leçons depuis la page de lecture ; la progression affichée au professeur (tableau de bord, « Mes élèves », groupes) suit donc ses leçons terminées et ses QCM réussis (vérifié de bout en bout : 50 % et 100 % pour deux élèves du même groupe).

**Permissions de l'étudiant (SCRUM-38, ROLE-03)**. Toutes les routes ci-dessous portent `@role_required(UserLevel.STUDENT)` : niveau relu en base à chaque requête (403 pour un professeur ou un administrateur, `/login` sans session), classées dans `ACCESS_RULES`. L'identifiant de l'élève vient du compte relu en base, jamais de la requête : un paramètre `user_id` ajouté à l'adresse ou au formulaire est ignoré.

| Domaine | Route | Méthodes | Contrôles serveur | Requêtes et vues |
|---|---|---|---|---|
| Tableau de bord, Mes cours, Progression, Certificats | `/tableau-de-bord`, `/mes-cours`, `/progression`, `/certificats` | GET | Cours publiés, ouverts et attribués à son groupe ; ses seules leçons terminées et tentatives ; aucune méthode d'écriture (405) | Vues `student_courses`, `student_course_progress` (SQL dans les vues de Louann) |
| Certificats (A03) | `/certificats/<id>/telecharger` | GET | Certificat du compte connecté seulement (propriété dans le SQL) : celui d'un autre élève ou un identifiant inconnu répond 404 ; PDF en pièce jointe, jamais mis en cache ; POST : 405 | `services/certificates.load_student_certificate` (`certificates/get_certificate_by_id_and_user`) |
| Notifications | `/notifications` | GET | Ses notifications seulement (`user_id`) ; aucune route par identifiant ni mutation (405) | SQL de la vue (Louann) |
| Assistance | `/assistance` | GET, POST | Ses tickets seulement ; POST : CSRF (400), sujet 5-150, description 10-5 000, catégorie du formulaire (400) ; auteur = compte relu ; ticket et premier message dans une transaction (500, rien d'écrit) ; redirection 303 | `support_tickets` (`tickets/list_tickets_by_user`, `tickets/insert_ticket`, `tickets/insert_ticket_message`) |
| Assistance | `/assistance/<id>` | GET | Propriété vérifiée dans le SQL : ticket d'un autre (élève ou professeur) ou inexistant → 404 ; lecture seule | `tickets/get_ticket_by_id_and_user`, `tickets/list_ticket_messages_by_ticket_and_user` |
| QCM (SCRUM-16) | `/qcm/<id>`, `/qcm/<id>/questions/<n>`, `/qcm/<id>/terminer`, `/qcm/tentatives/<id>` | GET, POST | Bloc ouvert (cours publié, ouvert, de son groupe, blocs précédents faits) sinon 404 ; CSRF (400) ; tentative et correction à son seul propriétaire (404) ; score calculé en SQL ; `is_correct` jamais lu avant la soumission ; double soumission sans effet | `services/quiz_attempts.py` (requêtes `…_and_user`) |
| Médias | `/medias/cours/<nom>` | GET | Média d'un cours qui lui est ouvert, sinon 404 | `assets/get_course_asset_by_stored_name_and_user` |
| Cours et leçons (SCRUM-15) | `/cours/<id>`, `/lecons/<id>`, `/lecons/<id>/terminer` ; anciennes adresses `/etudiante/lecons/<id>` et `/etudiante/lecons/<id>/terminer` | GET / GET / POST ; GET / POST | Cours accessible (publié, ouvert, de son groupe) et leçon ouverte (bloc ouvert ou leçon spéciale débloquée), sinon 404 ; POST : CSRF (400) ; élève = compte de la session ; validation sans doublon, une instruction ; 405 pour une autre méthode ; les anciennes adresses répondent 308 vers les canoniques (méthode et corps gardés, contrôles faits par la vue canonique, rien d'écrit avant) | `services/lesson_reading.py` (`lessons/…_and_user`, `courses/get_course_by_id_and_user`, `progress/…`, `steps/list_course_journey_by_course_and_user`) |

**Interdit à l'élève** (testé) : l'espace professeur et toute route `/admin/…` (dont la réponse à un ticket et sa résolution, 403), les tickets, tentatives, résultats et notifications des autres, les cours d'un autre groupe ou en brouillon et leurs QCM (404), le déverrouillage forcé d'un QCM (404, rien n'est créé), la validation d'une leçon fermée, d'un autre groupe ou d'un brouillon (404, rien n'est écrit), la validation pour un autre élève (l'identifiant vient de la session). **Limites** : l'élève ne peut pas répondre à son ticket (seul l'administrateur écrit) ; les vues de lecture de Louann gardent leur SQL dans le Python (dette signalée, hors périmètre).

### 6.5 Écarts entre les maquettes et le schéma

Cinq éléments des maquettes n'ont pas de colonne dans le schéma. Chacun a été tranché le 2026-10-22.

| Élément des maquettes | Décision | Conséquence pour le schéma |
|---|---|---|
| « Temps restant » d'un QCM | Pas de limite de temps | Aucune colonne de durée. Retirer le chronomètre de l'écran QCM |
| Vidéo d'une leçon | Texte, images et vidéos sont dans le HTML du cours, importé par l'administrateur ou par un professeur | Le texte est dans `lessons.html_content`, pas de colonne de vidéo ; les fichiers cités par le HTML sont dans `course_assets` |
| Tags d'un cours | Non retenus | Pas de colonne dans `courses` |
| Statut Actif / Invitée | Pas de statut | Pas de colonne `status`. Retirer la colonne « Statut » de la liste des utilisateurs |
| Numéro de ticket `TK-104` | Format `TK-001`, `TK-002`… | `tickets.id` suffit : `TK-` + `id` sur 3 chiffres, voir 6.2 |

**Points encore à préciser** avant de développer l'import et la lecture des cours :

- **Affichage du HTML des cours** *(tranché par SCRUM-13)*. Le HTML est assaini à l'import par une liste blanche (`backend/course_html.py`), stocké propre, puis assaini une seconde fois à l'affichage par `render_lesson_html` (`services/course_media.py`), qui remplace aussi chaque nom de média par son adresse. Le résultat peut alors être affiché avec `|safe`. Voir 6.6.
- **Images et vidéos du cours** *(tranché par SCRUM-13)*. Les médias sont envoyés à part, à côté du fichier HTML (pas d'archive), en PNG ou MP4, rangés dans `<UPLOAD_FOLDER>/courses/<id>/` et décrits dans `course_assets`. Les liens externes et les `<iframe>` ne sont pas acceptés. Voir 6.6.

### 6.6 Imports

| Import | Format | Règles |
|---|---|---|
| Utilisateurs | CSV : `email`, `prenom`, `nom`, `groupe`, et `niveau` en option (0 par défaut) | Seul moyen de créer des comptes. Un mot de passe temporaire par personne (voir [4.4](#44-mots-de-passe)). Format détaillé ci-dessous |
| Cours | Formulaire (titre, description, catégorie, groupes) + un fichier HTML + ses médias PNG et MP4 envoyés à part (SCRUM-13) | Chaque leçon est une balise `<section data-lesson="Titre de la leçon">` ; les leçons normales deviennent les blocs 1, 2, 3… de `course_steps`, dans l'ordre du fichier. Une leçon de rattrapage ou bonus se déclare dans la même section, avec `data-kind` et `data-unlock-threshold` (SCRUM-23, format ci-dessous) : elle garde son type et son seuil et reste hors du parcours. Importé par l'administrateur pour n'importe quel groupe ; par un professeur pour ses seuls groupes une fois SCRUM-37 livrée. Le cours est créé en brouillon : il faut le publier, puis il s'ouvre à chaque groupe à sa date (voir 6.3). Format détaillé ci-dessous |
| QCM | Un fichier JSON par QCM (format ci-dessous) | Plusieurs QCM par cours, chacun placé dans un bloc ; le dernier bloc est le QCM final |

**Format CSV des utilisateurs** (SCRUM-9, `services/user_import.py`) :

```csv
email,prenom,nom,groupe,niveau
lea.martin@exemple.fr,Léa,Martin,Web A,0
paul.durand@exemple.fr,Paul,Durand,,1
```

| Colonne | Colonne de `users` | Règle |
|---|---|---|
| `email` | `email` | Obligatoire, forme `x@domaine.tld`, 254 caractères au plus ; espaces retirés et mise en minuscules avant l'enregistrement |
| `prenom` | `first_name` | Obligatoire, 100 caractères au plus |
| `nom` | `last_name` | Obligatoire, 100 caractères au plus |
| `groupe` | `group_id` | Étudiant : obligatoire, nom exact (casse comprise) d'un groupe de `user_groups` déjà créé ; l'import ne crée pas de groupe. Professeur : vide (le schéma interdit un groupe à un professeur ; ses groupes sont attribués par l'administrateur dans `teacher_groups`) |
| `niveau` (facultative) | `level` | `0` ou vide : étudiant ; `1` : professeur. `2` (administrateur) est refusé explicitement, toute autre valeur aussi. Colonne absente : étudiant |

- **Fichier** : extension `.csv`, UTF-8 avec ou sans BOM (« CSV UTF-8 » d'Excel), séparateur virgule ou point-virgule (le plus fréquent dans l'en-tête l'emporte), 256 Ko et 200 lignes de données au plus (chaque compte demande un hachage lent, environ 0,1 s). Les lignes vides sont ignorées, les espaces autour des valeurs retirés.
- **En-tête** : première ligne non vide, noms comparés sans casse ni espaces autour, dans n'importe quel ordre. Une colonne obligatoire manquante, une colonne inconnue ou en double refuse tout le fichier (une faute de frappe ne passe pas en silence).
- **Refus du fichier entier** (aucun compte créé, réponse 400, ou 413 pour la taille) : aucun fichier, autre extension, fichier vide, trop gros, pas en UTF-8, CSV mal formé (guillemet non fermé, avec le numéro de ligne), en-tête incorrect, aucune ligne de données, plus de 200 lignes.
- **Refus d'une ligne** : tous ses motifs sont réunis (nombre de valeurs différent de l'en-tête, e-mail absent ou invalide, prénom ou nom absent ou trop long, niveau refusé, groupe absent, inconnu ou fourni pour un professeur, doublon). Les autres lignes sont importées.
- **Doublons** : une adresse écrite sur plusieurs lignes du fichier (sans tenir compte de la casse ni des espaces) fait refuser **toutes** ces lignes, avec un motif qui cite leurs numéros : aucune occurrence n'est choisie arbitrairement. Une ligne qui n'a pas le bon nombre de valeurs n'entre pas dans cette comparaison (son adresse n'est pas fiable). Une adresse qui a déjà un compte (`users/get_user_by_email`, colonne `COLLATE NOCASE`) est refusée et le compte existant n'est pas modifié. La contrainte `UNIQUE` de `users.email` reste le dernier garde-fou : un compte créé entre la vérification et l'écriture fait échouer la transaction, sans aucun compte créé.
- **Écriture** : les comptes valides sont insérés avec `users/insert_user` dans une seule transaction (tous ou aucun). Chaque mot de passe temporaire est généré par `secrets.token_urlsafe(12)` (16 caractères), haché par `generate_password_hash` avant la transaction ; seul le hash est stocké, et `must_change_password` garde la valeur 1 du schéma.
- **Bilan** : nombre de comptes créés et de lignes refusées ; tableau des comptes créés (ligne, nom, e-mail, rôle, groupe, mot de passe temporaire, affiché **une seule fois**) et tableau des lignes refusées (ligne du fichier, en-tête = 1, e-mail, motifs). Textes dans `backend/messages.py` (`USER_IMPORT_…`).
- **Dépendance SCRUM-12** (réalisée) : le compte importé se connecte avec son mot de passe temporaire, puis la connexion le redirige vers `/premier-mot-de-passe` (la connexion et le contrôle d'accès lisent `must_change_password`) : aucune autre page privée ne s'ouvre avant le choix d'un mot de passe personnel, et `users/update_user_first_password` le remet alors à 0. Le mot de passe temporaire est transmis à la personne par l'administrateur, hors de la plateforme (pas d'envoi d'e-mail).

**Leçons de rattrapage et bonus dans le HTML d'un cours** (SCRUM-23) :

```html
<section data-lesson="Les boucles">…</section>
<section data-lesson="Révisions" data-kind="remedial" data-unlock-threshold="50">…</section>
<section data-lesson="Pour aller plus loin" data-kind="bonus" data-unlock-threshold="100">…</section>
```

« Les boucles » devient le bloc 1 du parcours ; « Révisions » et « Pour aller plus loin » sont enregistrées avec `lessons.kind` et `lessons.unlock_threshold`, sans bloc, dans la même transaction. Leur déblocage suit 6.3 : le rattrapage s'affiche si le meilleur score soumis au QCM final est inférieur à 50 %, le bonus s'il atteint 100 %. Un QCM importé sans `after_lesson` se place après la dernière leçon normale.

**Format JSON d'un QCM** (référence pour l'import) :

```json
{
  "title": "QCM — Boucles",
  "after_lesson": "Les boucles",
  "pass_threshold": 70,
  "retakable": true,
  "questions": [
    {
      "question": "Que vaut range(3) ?",
      "multiple": false,
      "code": null,
      "lesson": "Les boucles",
      "answers": ["0, 1, 2", "1, 2, 3"],
      "correct": ["0, 1, 2"]
    }
  ]
}
```

| Champ | Colonne | Règle |
|---|---|---|
| `title` | `quizzes.title` | Obligatoire |
| `after_lesson` | `course_steps` | Titre de la leçon après laquelle se place le bloc du QCM ; absent = QCM final, placé en dernier bloc |
| `pass_threshold` | `quizzes.pass_threshold` | 0 à 100 ; absent = 70 |
| `retakable` | `quizzes.is_retakable` | `true` = 1, `false` = 0 ; absent = repassable |
| `questions[].question` | `questions.text` | Position = ordre dans la liste |
| `questions[].multiple` | `questions.is_multiple` | `false` : exactement une bonne réponse ; `true` : au moins une |
| `questions[].code` | `questions.code_snippet` | Facultatif |
| `questions[].lesson` | `questions.lesson_id` | Titre d'une leçon du même cours ; absent = aucune leçon liée |
| `questions[].answers` | `options.text` | Position = ordre dans la liste |
| `questions[].correct` | `options.is_correct` | Libellés repris de `answers` (1 pour eux, 0 pour les autres) ; une valeur absente de `answers` refuse l'import |

**Règles de l'import d'un QCM** (SCRUM-14, `services/quiz_import.py`) :

| Élément | Règle |
|---|---|
| Fichier (champ `quiz_file`) | Extension `.json`, **256 Ko** au plus, UTF-8 avec ou sans BOM, non vide, un seul **objet** JSON. Refusés : syntaxe invalide (avec la ligne et la colonne), clé écrite deux fois dans un même objet (`json` garderait la dernière en silence), `NaN` / `Infinity`, entier de plus de 15 chiffres, imbrication extrême. Le fichier entier est alors refusé (400, ou 413 pour la taille) |
| Cours (champ `course_id`) | Identifiant en chiffres ASCII d'un cours existant, en brouillon ou publié, **qu'aucun élève n'a commencé** (règle du 29/11 : ni leçon terminée ni tentative de QCM ; relu par `courses/get_course_with_student_activity_by_id`). Un cours commencé est refusé, même dépublié : le nouveau bloc baisserait la progression, reverrouillerait les étapes suivantes et pourrait devenir le QCM final. Lorsqu'un QCM est ajouté à un cours publié jamais commencé, les élèves qui y ont accès sont notifiés (`quiz_added`) |
| Champs | Obligatoires : `title`, `questions`, et pour chaque question `question`, `answers`, `correct`. Facultatifs (absents ou `null` = valeur par défaut) : `after_lesson`, `pass_threshold` (70), `retakable` (`true`), `multiple` (`false`), `code`, `lesson`. **Tout autre champ est refusé** (une faute de frappe ne passe pas en silence) |
| Types | Aucune conversion : textes entre guillemets, `pass_threshold` entier (ni `"70"`, ni `70.5`, ni `true`), `retakable` et `multiple` booléens JSON (ni `1`, ni `"true"`), `questions`, `answers` et `correct` listes |
| Textes | Espaces autour retirés, jamais vides. Au plus : titre 200 caractères, titre de leçon 200, énoncé 2 000, réponse 500, code 5 000 (le code garde son indentation, seuls les retours à la ligne de fin sont retirés). Tous sont stockés comme du texte et échappés à l'affichage |
| Titre | Unique dans le cours, comparaison exacte (décision du 26/11) : réimporter le même fichier est refusé. Le même titre dans un autre cours est accepté |
| Questions | 1 à **100**, posées dans l'ordre du fichier (`questions.position` = rang). Deux énoncés identiques sont refusés |
| Réponses | 2 à **10** par question, différentes, dans l'ordre du fichier (`options.position`) |
| Bonnes réponses | Textes repris **à l'identique** de `answers` (casse comprise), sans doublon. Choix unique : exactement une ; choix multiples : au moins une. C'est la règle de notation existante (tout ou rien par question, vue `attempt_question_results`) ; un trigger de la base refuse aussi deux bonnes réponses à une question à choix unique |
| `after_lesson` | Titre exact d'une leçon **normale** du cours, unique dans le cours. Le bloc du QCM se place juste après celui de la leçon et les blocs suivants sont renumérotés. Absent : le QCM devient le **dernier** bloc, donc le QCM final. Une leçon inconnue, ambiguë (titre porté par plusieurs leçons) ou spéciale (rattrapage, bonus, hors du parcours) est refusée |
| `questions[].lesson` | Titre exact d'une leçon du même cours (normale ou spéciale), unique ; inconnue ou ambiguë : refusée. Une leçon d'un autre cours n'est jamais trouvée |

- **Bilan** : au moindre problème, rien n'est créé et **toutes** les erreurs sont listées, chacune avec son emplacement (« Formulaire », « QCM · champ `title` », « Question 3 · champ `correct` · élément 2 » ; questions et éléments numérotés à partir de 1). Messages dans `backend/messages.py` (`QUIZ_IMPORT_…`), sans détail technique. Un QCM créé affiche son nombre de questions et de réponses, la position de son bloc et s'il est final, avec un lien vers son aperçu. Le bilan ne contient jamais les bonnes réponses.
- **Écriture** (`_store_quiz`, une seule transaction) : 1. `qcm/insert_quiz_unless_title_used_or_course_started` insère le QCM si le cours existe, que le titre est libre et qu'aucun élève n'a commencé le cours ; cette première écriture prend le verrou d'écriture de SQLite avant ces contrôles : un import concurrent du même titre donne 0 ligne (500, « Le cours a été modifié pendant l'import »), et une première leçon terminée ou une tentative concurrente aussi (409, motif relu sous le verrou, `QuizImportConflictError`) ; 2. les leçons sont **relues dans la transaction** et résolues de nouveau ; 3. le bloc est placé (`steps/insert_course_step` en fin de parcours, ou `steps/delete_course_steps_by_course` puis réinsertion de tous les blocs dans le nouvel ordre) ; 4. chaque question (`qcm/insert_question`) et ses choix (`qcm/insert_option`) sont insérés ; 5. `notifications/insert_quiz_added_notifications_by_course` notifie les élèves de `student_courses` dans cette même transaction. Un brouillon n'a aucun destinataire ; seuls les élèves ayant actuellement accès au cours publié sont notifiés. Toute erreur annule tout : aucun QCM, question, choix, bloc ou avis partiel. Deux imports simultanés dans un même cours gardent un parcours continu (testé avec 6 imports en parallèle), et deux imports simultanés du même titre ne créent qu'un QCM.
- **Notifications** (SCRUM-33) : un QCM ajouté à un cours publié jamais commencé crée une notification persistante `quiz_added` pour chaque élève qui voit le cours. L'insertion des notifications est atomique avec celle du QCM ; un cours en brouillon n'a pas de destinataire visible. Ces notifications restent internes : aucun envoi externe (6.8).
- **Différence avec la copie d'une leçon** : la copie d'une leçon est refusée dans **tout** cours publié, même jamais commencé (décision A01) : c'est un outil d'édition des brouillons, sans notification. L'import d'un QCM reste permis dans un cours publié jamais commencé, car aucune progression ne peut y régresser et ses élèves en sont prévenus. Les deux refusent un cours déjà commencé, avec la même définition (leçon terminée ou tentative), testée commune aux quatre requêtes qui la portent.
- **Contrat de lecture pour SCRUM-16** (appliqué par `services/quiz_attempts.py`, voir 6.3) : côté élève, uniquement les requêtes `_and_user`, qui ne renvoient **jamais** `is_correct` et seulement pour un bloc ouvert : `qcm/get_quiz_by_id_and_user`, `qcm/list_questions_by_quiz_and_user` (questions dans l'ordre, sans leçon liée), `qcm/list_options_by_quiz_and_user` (choix dans l'ordre) ; la correction n'arrive qu'après soumission (`qcm/list_corrections_by_attempt_and_user`). Côté administrateur : `qcm/list_questions_by_quiz` (avec la leçon liée) et `qcm/list_options_with_is_correct_by_quiz`, utilisées par `services/quiz_preview.py`. L'association est `quizzes.course_id` + le bloc de `course_steps` (QCM final = dernier bloc) + `questions.lesson_id`. Un test d'intégration passe un QCM importé avec ces requêtes et vérifie le score calculé par `qcm/update_attempt_submission`.
- **Dépendance SCRUM-15** : aucune ; le bloc du QCM s'insère dans le parcours que lit la page de lecture des leçons (`student_course_steps`).
- **Hors périmètre** : remplacement ou suppression d'un QCM, modification d'un QCM après import, import par un professeur (pas d'écran ni de maquette).

**Import d'un cours HTML et de ses médias** (SCRUM-13, `services/course_import.py`, `backend/course_html.py`) :

| Fichier | Règle |
|---|---|
| HTML (champ `html_file`) | Un seul, obligatoire. Extension `.html`, UTF-8 (avec ou sans BOM), sans octet nul, **1 Mo** au plus. Avec des `<section data-lesson="Titre">` : une leçon par section (titre de 1 à 200 caractères, espaces réduits), **50 leçons** au plus, aucune leçon vide (ni texte ni média), aucune leçon dans une autre, et aucun texte ni média hors des sections (une enveloppe vide, `<main>` ou `<div>`, est tolérée). Une balise retirée avec son contenu (`<script>`, `<iframe>`…) jamais fermée fait refuser le fichier : sinon tout ce qui la suit serait perdu en silence. Sans section : une seule leçon, au titre du cours. Leçons spéciales (SCRUM-23) : `data-kind="remedial"` (rattrapage) ou `data-kind="bonus"`, avec `data-unlock-threshold`, entier de 0 à 100 en chiffres, obligatoire avec `data-kind` et interdit sans ; toute autre valeur fait refuser le fichier, avec le titre de la leçon en cause. Au plus un rattrapage et un bonus par cours, et au moins une leçon normale |
| Images (champ `media_files`) | `.png`, **5 Mo** au plus chacune. Type réel vérifié : signature PNG, bloc `IHDR` en tête et bloc `IEND` à la fin |
| Vidéos (champ `media_files`) | `.mp4`, **50 Mo** au plus chacune. Type réel vérifié : boîte `ftyp` en tête, de taille cohérente, avec une marque MP4 (`isom`, `iso2` à `iso6`, `mp41`, `mp42`, `avc1`, `M4V `) ; une vidéo QuickTime (`qt  `) renommée est refusée |
| Ensemble | **20 médias** au plus, **200 Mo** par requête (enveloppe comprise). JPG, JPEG, WebP, GIF, SVG et tout autre format sont refusés |

- **Noms de fichiers** : lettres ASCII, chiffres, `.`, `_` et `-`, 100 caractères au plus, commençant par une lettre ou un chiffre, jamais `..` (`is_media_file_name`). Un nom avec un dossier, un chemin absolu, une remontée (`../`), un antislash ou un lecteur Windows est **refusé**, pas corrigé : le corriger en silence (comme `secure_filename`) casserait la correspondance avec le HTML.
- **Correspondance** : chaque média cité par le HTML (`<img src>`, `<video src>`, `<video poster>`, `<source src>`) doit être le **nom exact** (casse comprise) d'un média envoyé, du type attendu par la balise (image PNG pour `img` et `poster`, vidéo MP4 pour `video` et `source`). Sont refusés : une adresse externe (`https://`, `//`, `data:`, `javascript:`…), un chemin, un média absent, un média du mauvais type. Un média envoyé mais jamais cité est refusé aussi. Un même média peut être cité plusieurs fois.
- **Doublons** : deux médias de même nom, sans tenir compte de la casse (`a.png` et `A.PNG`), sont **tous deux** refusés ; deux médias au contenu identique (même SHA-256) sous deux noms : le second est refusé.
- **Formulaire** : titre obligatoire (200 caractères au plus), description (2 000) et catégorie (100) facultatives. Les groupes cochés ne sont jamais crus : chacun doit être un identifiant en chiffres ASCII (« ١ » ou « 1a » sont refusés, jamais convertis) et faire partie des groupes autorisés, relus en base. Administrateur : tous les groupes (`groups/list_groups`), aucun groupe accepté (le cours s'associe plus tard), identifiant inconnu refusé (400). Professeur : seulement ses groupes (`groups/list_groups_by_teacher`), au moins un ; un autre groupe (requête fabriquée) fait refuser l'import en 403, comme un professeur sans aucun groupe ou un élève.
- **Envoi unique** : chaque formulaire d'import affiché reçoit un jeton d'envoi aléatoire (champ caché `import_token`), gardé en session (les 10 plus récents, `MAX_PENDING_IMPORT_TOKENS`, pour plusieurs onglets). L'envoi le consomme avant tout traitement des fichiers, après la taille (413), le jeton anti-CSRF (400) et, pour un professeur, la vérification qu'il a au moins un groupe (403). Un jeton absent, inconnu ou déjà consommé répond **409** avec le formulaire et un nouveau jeton, sans rien lire ni écrire : recharger la page du bilan (le navigateur renvoie le même formulaire) ne crée donc plus de second cours. La page d'import et son bilan portent `Cache-Control: no-store`. Limite : la session étant un cookie, deux envois strictement simultanés du même formulaire (même cookie) ne sont pas distingués ; seule une trace côté serveur (table dédiée) le permettrait.
- **Tout ou rien** : tout est contrôlé avant la moindre écriture et le bilan liste **chaque** fichier (accepté ou refusé, avec tous ses motifs), les erreurs du formulaire, les leçons trouvées et les éléments retirés du HTML. Au moindre refus, rien n'est créé. Messages dans `backend/messages.py` (`COURSE_IMPORT_…`).
- **Écriture** (`_store_course`) : 1. les médias sont écrits dans un dossier de préparation neuf, `<UPLOAD_FOLDER>/staging/<aléa>/`, sous leur nom définitif (`secrets.token_hex(16)` + extension), en création exclusive ; 2. dans **une seule transaction** (`with connection:`), le Python insère le cours (`courses/insert_course` : `is_published = 0`), chaque leçon normale (`lessons/insert_lesson`) et son bloc (`steps/insert_course_step`), chaque média (`assets/insert_course_asset`) et chaque groupe (`courses/insert_group_course`, `available_at` vide), puis déplace les médias (`os.rename`, même disque) dans `<UPLOAD_FOLDER>/courses/<id du cours>/` ; 3. la transaction n'est validée qu'après le dernier déplacement. En cas d'erreur SQLite ou disque, la transaction est annulée, les médias déjà déplacés sont effacés (et le dossier du cours, s'il vient d'être créé) ; le dossier de préparation est supprimé dans tous les cas. `CourseImportStorageError` remonte alors à la route (500). Le HTML stocké garde les **noms d'origine** des médias (`src="schema.png"`), comme le prévoit `course_assets.file_name` ; les adresses sont calculées à l'affichage.
- **Aucun écrasement** : le nom sur le disque est unique dans la base (`course_assets.stored_name UNIQUE`, inséré avant le déplacement) ; un fichier déjà présent sous ce nom fait échouer l'import au lieu d'être écrasé ; un dossier de cours qui existait déjà (laissé par un import interrompu) n'est jamais supprimé, seuls les fichiers déplacés par l'import annulé le sont. Deux imports simultanés obtiennent deux cours, deux dossiers et des noms distincts (SQLite sérialise les écritures ; testé avec 6 imports en parallèle).
- **Limite d'atomicité** : SQLite et le système de fichiers ne partagent pas de transaction. Si le processus s'arrête brutalement (coupure, `kill -9`) **entre** le déplacement des médias et la validation de la transaction, ou pendant le nettoyage, des fichiers peuvent rester dans `courses/<id>/` ou `staging/` sans ligne en base : ce sont des fichiers orphelins, jamais cités ni servis, sans risque mais qui occupent de la place. L'inverse (une ligne `course_assets` sans fichier) ne peut pas arriver par l'import : la validation suit toujours le déplacement. Un fichier déplacé impossible à effacer pendant le nettoyage est journalisé en `ERROR` avec son chemin et fait remonter une `CourseImportStorageError` (500), sans jamais être ignoré ; un dossier impossible à supprimer est journalisé de même, sans masquer l'erreur d'origine. Une commande de nettoyage des orphelins (fichiers sans ligne `course_assets`) pourra être ajoutée si le besoin apparaît.
- **Brouillon puis publication (US15)** : l'import crée toujours le cours en brouillon, sans notification. Le bouton admin transmet l'état souhaité (`is_published`), plutôt que d'inverser l'état courant : répéter le POST « Publier » ne peut donc pas dépublier le cours. `services/administration.py` applique l'état et crée les notifications `new_course` de tous les élèves des groupes concernés dans la même transaction. `related_course_id` et l'index unique partiel empêchent une seconde notification si la publication est répétée ou si le cours est dépublié puis republié ; en cas d'échec d'insertion, la publication est annulée. La dépublication masque le cours sans retirer les notifications déjà reçues. L'annonce d'ouverture planifiée (6.8) partage le même identifiant lié au cours, ce qui empêche aussi une notification en double.
- **Assainissement** (`backend/course_html.py`, sans dépendance) : le HTML est relu par `html.parser` et **réécrit** à partir d'une liste blanche ; rien de l'entrée n'est recopié tel quel. Balises gardées : titres, paragraphes, listes, tableaux, `a`, `img`, `video`, `source`, `figure`, `blockquote`, `pre`, `code`, mises en forme du texte, `section`, `div`, `span`… Balises retirées **avec leur contenu** : `script`, `style`, `iframe`, `object`, `form` et ses champs (une fermeture `</option>` omise ne bloque pas `</select>`), `svg`, `math`, `template`, `noscript`, `audio`, `title`… ; `embed` et `frame`, vides par nature, sont retirées seules. Les autres balises inconnues sont retirées, leur texte gardé. Commentaires, `<!DOCTYPE>`, instructions et sections `CDATA` sont retirés. Attributs gardés : `title` partout, `href` (liens), `src`, `alt`, `width`, `height` (images), `src`, `poster`, `width`, `height`, `loop`, `muted` (vidéos), `src` (`source`, `type` forcé à `video/mp4`), `colspan`, `rowspan`, `start` ; tous les autres sont retirés, donc tous les `on…`, `style` (aucun CSS n'est accepté), `class`, `id` (ni détournement des styles du site, ni écrasement d'éléments de la page), `srcset`, `autoplay`. Valeurs numériques : 1 à 4 chiffres. Liens : seulement `#ancre`, `http(s)://hôte…` et `mailto:`, après avoir retiré les caractères de contrôle et les espaces que les navigateurs ignorent (`java\tscript:`, `&#106;avascript:`…) ; le schéma est lu comme le fait un navigateur (`url_scheme`), sans `urllib.parse.urlsplit`, qui lève `ValueError` sur une adresse comme `http://[x` et faisait répondre 500 à l'import et à chaque affichage ; un lien gardé reçoit `rel="noopener noreferrer nofollow"`. Une vidéo reçoit toujours `controls` et ne démarre jamais seule. Le texte et les valeurs sont échappés ; les balises restées ouvertes sont refermées. Le bilan de l'import compte les éléments retirés. **Temps linéaire** : les piles de balises ouvertes et d'éléments retirés tiennent un compteur par balise (`_TagStack`), donc une fermeture ne parcourt jamais la pile ; un document de 1 Mo très imbriqué ou plein de fermetures orphelines s'analyse en environ une seconde, alors qu'il prenait de plusieurs secondes à plusieurs minutes (le HTML stocké est ré-assaini à chaque affichage). Un défaut de structure n'est pas une exception : `parse_course_html` le retourne (`structure_problem`) et l'analyse continue, pour que le bilan donne aussi les problèmes des médias. **Audit** (revue de SCRUM-13, outil jetable, pas une dépendance) : la sortie de 66 vecteurs XSS connus (mXSS SVG/MathML, `noscript`, commentaires mal formés, entités, caractères de contrôle, `srcset`…) et de 20 000 documents aléatoires, relue avec `html5lib` (algorithme d'analyse HTML5 des navigateurs), ne contient que des balises et attributs de la liste blanche, et ré-assainir la sortie ne la change pas.
- **Affichage** : `render_lesson_html(course_id, html_content, media_url)` (`services/course_media.py`) assainit le HTML **une seconde fois** (un contenu modifié en base est neutralisé) et remplace chaque nom d'origine par l'adresse `/medias/cours/<nom sur le disque>` du média de ce cours et de ce type ; un média inconnu est retiré. Son résultat peut être inséré avec `|safe`. L'aperçu administrateur l'utilise, avec un en-tête CSP en plus.
- **Contrat pour SCRUM-15** (lecture d'une leçon ; appliqué par `services/lesson_reading.py` et `routes/student.py`, avec la CSP conseillée) : la page de lecture lit la leçon avec `lessons/get_lesson_by_id_and_user` (contrôle d'accès élève déjà dans le SQL), puis affiche `render_lesson_html(lesson["course_id"], lesson["html_content"], lambda stored_name: url_for("course_media", stored_name=stored_name))` avec `|safe`, **jamais** `lesson["html_content"]|safe` directement. Les médias sont servis par `/medias/cours/<nom>`, déjà réservé à l'élève dont le groupe a le cours ouvert (`assets/get_course_asset_by_stored_name_and_user`). Conseillé : le même en-tête `Content-Security-Policy` que l'aperçu (`PREVIEW_SECURITY_HEADERS`, `routes/admin.py`). Aucune autre modification de SCRUM-15 n'est nécessaire.
- **Import par un professeur (SCRUM-37)** : `/professeur/cours/import` réutilise la page (`routes/course_import_page.py`) et le service de l'administrateur ; le service relit les groupes de `teacher_groups` à chaque import (un groupe qui n'est pas le sien, même ajouté à la main, refuse tout l'import : 403, rien n'est écrit), au moins un groupe est obligatoire, et un professeur sans groupe voit la page sans formulaire (403 s'il envoie quand même). La route des médias limite le professeur aux cours de ses groupes (`assets/get_course_asset_by_stored_name_and_teacher`). Le cours reste un brouillon : seul l'administrateur le publie (`admin_toggle_course`) ; le professeur n'a ni aperçu ni modification de ses cours importés (pas de décision métier). Un identifiant de groupe de plus de 18 chiffres est refusé comme une valeur malformée (avant, `int()` levait `ValueError` au-delà de 4 300 chiffres : erreur 500).
- **Notifications à la publication (US15)** : l'import et l'association d'un cours brouillon ne notifient personne. La publication admin notifie dans sa transaction les élèves des groupes associés ; l'annonce planifiée d'ouverture (6.8) reste disponible pour les ouvertures de groupe ultérieures.
- **Décisions de l'équipe (2026-11-26)** : l'assainisseur maison est conservé provisoirement, sans dépendance, et `nh3` est recommandé pour une future amélioration de sécurité ; les limites sont conservées (1 Mo, 5 Mo, 50 Mo, 20 médias, 200 Mo, 50 leçons) ; le refus d'un média non cité et celui des doublons de contenu sont conservés ; pas de liens externes vers des images ou des vidéos (ni YouTube, ni Vimeo) ; le CSRF invalide répond 400, un refus d'autorisation 403 ; l'import par un professeur n'est pas développé dans SCRUM-13 (voir « Dépendance SCRUM-37 »). Limite connue : la vidéo est chargée en mémoire par Flask le temps de l'import (200 Mo au plus par requête, serveur de développement).

Les fichiers d'un cours (feuille de style, images, vidéos) s'importent avec lui : le Python les enregistre sur le disque sous un nom aléatoire (`course_assets.stored_name`) et garde leur nom d'origine (`file_name`), que cite le HTML.

**Dupliquer un cours** : `courses/insert_course_copy` crée la copie, toujours en brouillon (titre suivi de « (copie) »). Le Python relit ensuite le cours avec les requêtes admin (leçons avec leur contenu, leur type et leur seuil ; QCM et leurs réglages ; questions avec leur leçon liée ; choix avec `is_correct` ; blocs ; fichiers) et réinsère chaque élément dans la copie, dans une seule transaction, en remplaçant les anciens identifiants par les nouveaux. Chaque fichier est copié sur le disque sous un nouveau nom aléatoire. La copie n'est attribuée à aucun groupe.

**Copier une leçon** (`duplicate_lesson`) : la copie d'une leçon normale s'insère juste après sa source dans le parcours, et n'est permise que dans un cours en brouillon qu'aucun élève n'a commencé. Sinon, le bloc ajouté ferait passer un élève qui a fini le cours de 100 % à moins, et verrouillerait les étapes suivantes (un QCM réussi répondrait 404). La première écriture, `lessons/insert_lesson_copy_unless_course_published_or_started`, n'insère la leçon que si le cours est un brouillon sans leçon terminée ni tentative de QCM ; elle prend le verrou d'écriture de SQLite, si bien qu'une publication ou une première activité concurrente attend la fin de la copie ou la fait refuser. Refus : `PUBLISHED_COURSE` (cours publié) ou `STARTED_COURSE` (brouillon déjà commencé, par exemple dépublié), affiché dans l'aperçu du cours ; rien n'est écrit. Les autres chemins qui modifient le parcours d'un cours publié ont été vérifiés : l'import d'un QCM est lui aussi refusé dans un cours déjà commencé (règle du 29/11, 6.6) ; la modification d'une leçon change son contenu, pas le parcours (risque distinct, à décider : voir l'audit global, A07).

Réimport : le contenu d'un cours ne peut plus être remplacé dès qu'une de ses leçons a été terminée par un élève, et un QCM dès qu'une tentative existe, même non soumise. Cela évite de perdre ou de fausser des résultats. C'est la base qui refuse : les `DELETE` du réimport échouent sur les clés étrangères (pas de `ON DELETE`). Tous les `DELETE` et `INSERT` d'un réimport se font dans une seule transaction (`with connection:`), pour ne jamais laisser un cours à moitié remplacé, dans cet ordre : les blocs du cours, puis les choix et les questions de chaque QCM, puis les QCM, les leçons et les fichiers. Messages affichés :

| Refus | Message |
|---|---|
| Leçon déjà terminée | « Ce cours a déjà été commencé par des élèves : son contenu ne peut plus être remplacé. » |
| Tentative existante | « Ce QCM a déjà été passé : il ne peut plus être remplacé. » |

### 6.7 Sécurité des données

| Risque | Règle |
|---|---|
| Injection SQL | Toujours des paramètres nommés (`:nom`), jamais de valeur concaténée dans le SQL. Les tests vérifient qu'une saisie comme `' OR '1'='1` est traitée comme du texte |
| Triche au QCM | `options.is_correct` n'est jamais envoyé au navigateur avant la soumission (la correction ne renvoie rien tant que la tentative est en cours) ; les réponses ne sont acceptées que pour une tentative en cours de l'élève ; le score et la réussite sont calculés dans le SQL à la soumission, qui n'accepte que la tentative en cours de l'élève |
| Droits | Le niveau de l'utilisateur est relu en base et vérifié côté serveur pour chaque route privée (`role_required`, voir 4.3) : une adresse tapée à la main ou une requête fabriquée reçoit 403, un visiteur sans session est redirigé vers `/login`, et le contrôle précède toute lecture ou écriture. Masquer un lien ne suffit jamais. **Côté élève, n'utiliser que des requêtes qui prennent `:user_id` et vérifient l'accès ou la propriété dans le SQL ; toutes les autres sont réservées à l'admin ou au professeur** : elles ne renvoient rien, ou 0 ligne pour une écriture, si la leçon, le QCM, la tentative ou la correction n'est pas accessible à l'élève ou n'est pas à lui (liste par écran dans [queries/README.md](../queries/README.md)). `users/get_user_by_id`, `users/get_user_with_password_hash_by_id`, `users/update_user_password` et `users/update_user_first_password` ne reçoivent que l'`id` de la session, jamais une valeur venue de la requête HTTP. Un compte dont `must_change_password` vaut 1 est redirigé vers `/premier-mot-de-passe` pour toute autre page privée, avant la vue (état relu en base, jamais lu dans la session) |
| XSS | Jinja2 échappe les valeurs automatiquement. Le HTML des cours est assaini par liste blanche à l'import et à l'affichage (`backend/course_html.py`, voir 6.6) : ni script, ni attribut `on…`, ni CSS, ni cadre, ni lien `javascript:` ; seul le résultat de `render_lesson_html` est affiché avec `|safe`. L'aperçu d'un cours ajoute un en-tête `Content-Security-Policy` qui interdit les scripts en ligne. Un média est servi avec son type enregistré, `nosniff` et `Content-Security-Policy: default-src 'none'; sandbox` : un fichier piégé ouvert directement n'exécute rien |
| Fichiers importés | Noms refusés s'ils contiennent un chemin ; type réel vérifié par les premiers octets ; stockage hors de `static/` sous un nom aléatoire choisi par le serveur ; lecture par une route qui contrôle le rôle et le groupe ; aucun fichier n'est jamais écrasé (voir 6.6) |
| CSRF | **Protection partielle.** Le formulaire du premier mot de passe (SCRUM-12) est protégé par un jeton maison, sans librairie : `get_csrf_token` crée dans la session un jeton aléatoire (`secrets.token_urlsafe(32)`), placé dans un champ caché ; `is_csrf_token_valid` le compare avec `hmac.compare_digest` avant toute écriture (403 sinon) ; il est retiré de la session une fois le mot de passe enregistré. C'est le formulaire où l'enjeu est le plus fort : sans jeton, un site tiers pourrait faire choisir à un compte connecté avec son mot de passe temporaire un mot de passe connu de l'attaquant. Le cookie de session est en plus envoyé en `SameSite=Lax` (`create_app`), ce qui limite les requêtes POST venues d'un autre site pour tous les formulaires, sans les remplacer. Les formulaires d'import d'un cours (SCRUM-13) et d'un QCM (SCRUM-14) utilisent le même jeton (champ caché `csrf_token`), vérifié avant tout traitement des fichiers ; un jeton absent ou faux répond 400 sans rien écrire, et le jeton reste en session pour les imports suivants. Les quatre formulaires POST du passage d'un QCM (SCRUM-16 : démarrer, répondre, soumettre) le vérifient aussi avant toute écriture (400 sinon) ; le jeton reste en session, pour que plusieurs onglets fonctionnent. **Toutes les mutations de l'administrateur** (SCRUM-36 : import CSV des utilisateurs, modification et publication d'un cours, création et suppression d'un groupe, association d'un cours, attribution et retrait d'un professeur, réponse et résolution d'un ticket) le vérifient aussi : décorateur `csrf_protected` de `security.py`, placé sous `role_required`, et `get_csrf_token()` disponible dans tous les gabarits pour le champ caché. Les deux formulaires POST du professeur (SCRUM-37 : création d'un ticket, `csrf_protected`, et import d'un cours, contrôle de la page commune) le vérifient de même (400 sans rien écrire). La création d'un ticket par l'élève (SCRUM-38, `/assistance`) le vérifie aussi (`csrf_protected`, 400 sans rien écrire). La validation d'une leçon (SCRUM-15, `POST /lecons/<id>/terminer`) le vérifie avant toute écriture (400 avec la page de la leçon et son motif) ; le jeton reste en session, pour que plusieurs onglets fonctionnent. La déconnexion (`POST /logout`, formulaire des barres latérales) le vérifie aussi dès qu'un compte est connecté (400 sinon, session gardée) ; elle n'est plus accessible en GET (405). La **connexion** le vérifie aussi, en premier (champ caché `csrf_token` de `login.html`, jeton créé dans la session anonyme à l'affichage de la page) : un jeton absent ou faux répond 400 avec `LOGIN_INVALID_FORM_ERROR`, sans compter d'échec ni ouvrir de session, et la page réaffichée porte un jeton valide. Sans lui, un autre site pouvait connecter le navigateur de la victime au compte de l'attaquant (ce qu'elle saisissait ensuite arrivait dans ce compte) et remplacer son cookie d'appareil connu, ce qui lui retirait sa protection contre le blocage (constat de la revue de sécurité). Après la connexion, `session.clear()` remplace ce jeton. **Restent sans jeton, à protéger quand ils deviendront fonctionnels** : « Mot de passe oublié » (`POST /mot-de-passe-oublie`, `submit_password_reset` : aucun effet tant que l'envoi d'e-mail n'existe pas ; à protéger, et à limiter comme la connexion, dès qu'il enverra un lien) et l'inscription provisoire (`POST /inscription`, `submit_registration`, 501 ; les comptes ne se créent que par import CSV) |
| Affichage dans un cadre (clickjacking) | Aucune page ne s'affiche dans un cadre, même sur le site : `register_security` branche `add_frame_protection` (`security.py`) sur chaque réponse, pages d'erreur et fichiers statiques compris. Elle pose `X-Frame-Options: DENY` et ajoute `frame-ancestors 'none'` à la politique CSP de la réponse ; une CSP posée par la vue (aperçus d'un cours et d'un QCM, médias) garde toutes ses directives. Le site n'utilise aucun cadre (le HTML des cours retire les `<iframe>`) |
| Taille des requêtes (déni de service) | `MAX_CONTENT_LENGTH` (128 Kio) borne tout corps de requête, y compris `/login`, `/inscription` et `/mot-de-passe-oublie` ouverts aux visiteurs ; les vues qui reçoivent un fichier relèvent leur propre limite avant de lire le formulaire (imports CSV, de cours et de QCM, modification d'une leçon avec `max_request_bytes`). Un corps trop gros répond 413 sans être lu en entier ni compter d'échec de connexion |
| En-têtes et cache des pages privées | `add_browser_protections` (`security.py`) pose sur chaque réponse `X-Content-Type-Options: nosniff` et `Referrer-Policy: same-origin`, et `Cache-Control: no-store` sur toute page protégée par `role_required` (jeton CSRF, e-mails, résultats : ni cache, ni « Précédent » après la déconnexion) ; un en-tête déjà choisi par la vue (médias en `private, no-cache`, PDF, aperçus) est conservé. `Strict-Transport-Security: max-age=31536000` seulement si `SESSION_COOKIE_SECURE` déclare l'application servie en HTTPS. **Limite connue** : seules les pages d'une leçon, d'un aperçu et des médias ont une CSP complète ; une CSP globale demande de revoir les `style=` et scripts en ligne des gabarits |
| Cookie de session | Signé, `HttpOnly`, `SameSite=Lax`, `Secure` en HTTPS, refusé après 12 h ; il ne contient que l'identifiant, le niveau, le prénom, l'empreinte du mot de passe et le jeton CSRF (ni e-mail, ni nom de famille, qu'un porteur du cookie pourrait lire). **Limite connue** : sans stockage côté serveur, la déconnexion supprime le cookie du navigateur mais ne peut pas invalider une copie volée avant ses 12 h, sauf changement de mot de passe (l'empreinte la révoque) ; `SESSION_COOKIE_SECURE=true` en production limite le vol en transit |
| Journaux | Aucun mot de passe, jeton, e-mail, nom ni contenu de ticket ; les lignes d'accès de Werkzeug (adresse IP, query string) sont écartées ; fichiers en `0o600` (voir 4.1) |
| Comptes créés en ligne de commande | `create-admin` et `create-student` appliquent `check_new_password` (10 à 128 caractères, une lettre et un chiffre), comme le premier mot de passe ; le compte reste à `must_change_password = 1` |
| Force brute sur la connexion (B-18) | `services/login_throttle.py`, appelé par `submit_login` avant toute vérification du mot de passe. Trois limites sur une fenêtre glissante de 15 min (réglages en 4.3) : **5 échecs par couple adresse IP + compte** (force brute ciblée), **30 par adresse IP** (essais sur de nombreux comptes) et **10 par compte** (attaque répartie sur plusieurs adresses). **Appareil connu** : une connexion réussie pose le cookie `epidev_known_device` (`HttpOnly`, `SameSite=Lax`, `Max-Age` égal à `LOGIN_TRUSTED_DEVICE_DAYS`, 30 jours par défaut ; `Secure` si `SESSION_COOKIE_SECURE` est vrai ou si la requête arrive en HTTPS : derrière un proxy qui termine le HTTPS, `x_proto` n'étant pas lu, la requête paraît en HTTP : il faut donc `SESSION_COOKIE_SECURE=true`, qui rend `Secure` le cookie de session comme celui-ci, voir 4.3. Il contient quatre parties : identifiant d'appareil aléatoire, clé HMAC du compte, date d'émission (secondes Unix) et signature HMAC-SHA256 (clé dérivée de `SECRET_KEY`, bibliothèque standard). Il ne contient ni e-mail, ni adresse IP, ni mot de passe, ni hash. **Révocation par empreinte** : la signature couvre aussi une empreinte du mot de passe courant, HMAC du `password_hash` du compte avec une clé dérivée distincte, calculée côté serveur et jamais écrite dans le cookie. Tout changement de mot de passe (premier mot de passe SCRUM-12, réinitialisation par l'administrateur) change le hash, donc l'empreinte : les cookies déjà émis ne valent plus rien, même le cookie posé à la connexion avec le mot de passe temporaire ; un nouveau cookie est posé à la connexion suivante. Un compte supprimé n'a plus de hash : ses cookies sont ignorés. Il n'existe pas de désactivation de compte (aucun statut d'utilisateur) : le seul moyen de couper un compte est de réinitialiser son mot de passe, ce qui révoque aussi ses cookies. Le serveur vérifie la date (ni future, ni plus ancienne que la durée réglée) en plus de l'expiration du navigateur. Le compte n'est relu (lecture simple, sans transaction ni hachage) que pour un cookie bien formé, émis pour ce compte et non expiré : sans cookie valable, aucune lecture ne dépend de l'existence du compte. **Le cookie ne remplace jamais le mot de passe** : il ne change que la limite appliquée ; il n'ouvre aucune session et ne survit pas à `SECRET_KEY` changée. Limites : la déconnexion ne le retire pas (il protège justement le titulaire à sa prochaine connexion) ; un cookie copié reste utilisable jusqu'à son expiration ou au prochain changement de mot de passe, pour 5 essais par fenêtre sur ce seul compte ; sur un ordinateur partagé, le navigateur ne garde que le cookie du dernier compte connecté, qui n'aide aucun autre compte et ne donne au suivant que 5 essais par fenêtre sur le compte du titulaire. Un navigateur qui présente ce cookie pour le compte saisi n'a que la limite de son couple appareil + compte, comptée à part : un attaquant qui ne connaît que l'adresse e-mail, même derrière la même adresse IP (école, NAT, Docker), ne bloque pas le titulaire. Un cookie d'un autre compte, expiré, modifié, émis avant un changement de mot de passe ou signé avec une ancienne clé est ignoré. Sans ce cookie, les trois limites s'appliquent à tous de la même façon : la réponse ne dit jamais si le compte existe. (Une première version exemptait les couples adresse IP + compte déjà connectés ; la revue de sécurité y a trouvé un oracle d'énumération derrière une IP partagée : une fois la limite par IP atteinte, un compte connu répondait 401 et les autres 429.) Une limite par adresse IP seule à 5 aurait bloqué toute une école derrière un même NAT. La limite atteinte donne **429**, le message `LOGIN_THROTTLED_ERROR` et `Retry-After` (secondes avant que le plus ancien échec compté sorte de la fenêtre) ; le bon mot de passe est refusé aussi. Une tentative refusée n'est pas comptée : le blocage n'est jamais prolongé ni permanent. Une connexion réussie efface les échecs de son couple. Les compteurs portent sur l'adresse e-mail saisie (minuscules, espaces retirés), qu'un compte existe ou non : la limitation ne révèle pas les comptes. Un formulaire incomplet (400) n'est pas compté. **Atomicité** : en une transaction `BEGIN IMMEDIATE` (une écriture à la fois, tous threads et processus confondus), le limiteur nettoie les lignes expirées, calcule l'attente, puis enregistre la tentative comme un échec ; la ligne est effacée si le mot de passe est bon. Des requêtes simultanées ne dépassent donc jamais un seuil (testé avec 20 threads et 8 processus). La transaction est **refermée avant tout hachage** : `check_password_hash` (scrypt, environ 0,1 s) s'exécute sans verrou, ce que vérifie un test qui prend `BEGIN IMMEDIATE` sur une autre connexion pendant le hachage. Mesuré sur deux processus Flask partageant la base : 80 connexions simultanées (20 bons mots de passe et une rafale de 60 mauvais) répondent en 0,6 s en médiane et 1,1 s au plus, sans `database is locked` ; la rafale n'obtient que 5 essais. Une transaction du limiteur ne dure que quelques millisecondes ; le délai d'attente de SQLite (5 s par défaut) n'est jamais approché. **Stockage** : SQLite, déjà utilisé, sans dépendance : les compteurs survivent à un redémarrage et sont partagés entre processus, contrairement à une variable Python ou à la session (cookie du client). La table ne garde que la fenêtre en cours ; chaque transaction est courte (le hachage du mot de passe est fait hors transaction). Une erreur SQLite du limiteur refuse la connexion en **503** (`LOGIN_UNAVAILABLE_ERROR`), sans session : la protection ne s'ouvre jamais en cas de panne. **Adresse IP** : celle de la connexion (`request.remote_addr`) ; `X-Forwarded-For`, `X-Real-IP` et `Forwarded` envoyés par le client sont ignorés tant que `TRUSTED_PROXY_COUNT` vaut 0 (valeur par défaut, jamais modifiée par `compose.yaml`). **Conditions pour activer la confiance envers un proxy** (régler `TRUSTED_PROXY_COUNT` à n) : (1) l'application n'est joignable **que** par ce ou ces n proxys (port publié sur `127.0.0.1` ou réseau privé, jamais directement depuis Internet) ; (2) chaque proxy **ajoute** l'adresse de son client à la fin de `X-Forwarded-For` (nginx : `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`, ou la remplace) ; (3) n est exactement le nombre de proxys traversés. Si l'une de ces conditions manque, un client peut choisir l'adresse comptée et contourner les limites par IP : laisser 0. Avec 0 derrière un proxy, toutes les connexions ont l'adresse du proxy (même situation que Docker, voir 4.3). Une adresse IPv6 est comptée par son préfixe /64, une IPv4 encapsulée en IPv6 comme l'IPv4, une adresse absente comme `unknown`, et une valeur qui n'est pas une adresse IP est refusée (400). **Migration** : table créée par `CREATE TABLE IF NOT EXISTS` ; sur une base existante, relancer `flask --app src/wsgi init-db` (sans danger pour les données) ; sans cela, la connexion répond 503 |
| Énumération des comptes | Même statut (401), même message (`LOGIN_INVALID_CREDENTIALS_ERROR`), mêmes en-têtes et même page pour une adresse inconnue et un mauvais mot de passe ; le coût de vérification est le même grâce au hash factice (4.4). Les durées varient naturellement (Python, Flask, SQLite) : l'écart systématique est supprimé, pas toute variation. Les logs ne contiennent ni adresse e-mail, ni adresse IP, ni mot de passe, ni clé du limiteur |
| Fichiers sensibles | `epidev.db`, `data/`, `.env` et `.venv` ne sont jamais committés |
| Sessions après le premier mot de passe | **Limite connue** : la session est un cookie signé, sans stockage côté serveur. Une autre session ouverte avec le mot de passe temporaire (autre navigateur, personne qui l'aurait appris) n'est pas fermée quand le titulaire choisit son mot de passe : comme `must_change_password` passe à 0, elle accède ensuite à l'espace du rôle. Le mot de passe temporaire est transmis hors de la plateforme : le transmettre en main propre et le faire changer aussitôt. Une révocation (empreinte du mot de passe gardée en session et comparée à chaque requête) est à prévoir dans une story dédiée |

### 6.8 Tâches planifiées : file d'envoi et annonce d'ouverture

**Envoi externe désactivé** (décision du 29/11, audit global). La commande `flask --app src/wsgi deliver-notifications` reste disponible pour une tâche planifiée existante, mais ne transmet rien : `deliver_pending_notifications` (`services/notification_delivery.py`) ne lit aucune notification, n'ouvre aucune connexion et retourne 0, même si `TEAMS_WEBHOOK_URL` est renseignée (un avertissement est alors journalisé, sans l'URL, qui contient le secret du webhook). Raison : chaque notification vise un seul élève (`new_course`, `quiz_added`, `schedule_change`, `ticket_reply` avec un extrait de la réponse), et l'envoi précédent publiait une carte par élève dans un canal Teams que l'application ne peut pas savoir privé : extraits de tickets lisibles par tout le canal, cartes en double. Les notifications internes ne changent pas et `pushed_at` reste `NULL`. Réactiver un canal externe demande une décision sur un message **collectif**, à texte fixe, sans nom, e-mail, score, extrait de ticket ni titre de cours, et des tests sur un faux webhook local.

- Les notifications internes sont persistées dans SQLite et restent visibles après déconnexion. La cloche du menu étudiant affiche le nombre non lu, plafonné visuellement à `99+` ; l'élève peut marquer une notification comme lue avec une mutation POST protégée par CSRF.
- **Annonce d'ouverture** (`administration.announce_open_courses`) : un groupe n'est prévenu d'un « nouveau cours » qu'au moment où le cours lui est réellement ouvert (publié, date vide ou passée), une seule fois. Elle lit `courses/list_group_courses_to_announce`, crée les notifications avec `notifications/insert_new_course_notifications_by_group_and_course`, puis marque l'ouverture (`courses/update_group_course_opening_notified`). Elle est idempotente : la requête d'insertion et l'index unique `idx_notifications_new_course_once` empêchent tout doublon par élève et par cours, même rappelée plusieurs fois.
- **Déclencheurs**, sans ordonnanceur : la publication d'un cours, son association à un groupe et le changement de sa date (même transaction) ; la commande `flask --app src/wsgi announce-openings`, à planifier par l'environnement de déploiement ; et le chargement du tableau de bord et de la page Notifications de l'élève (`announce_due_openings`, dans sa propre transaction ; un échec est journalisé et n'empêche pas la page de s'afficher). Sans planification, l'annonce arrive donc au premier chargement d'une page élève après la date.
- **Changement de date d'un cours publié** : une date future crée une notification `schedule_change` pour les élèves du groupe (« Le cours X ouvrira le 30/11/2026 à 10:00. ») et remet l'annonce à faire ; une date vide ou passée déclenche l'annonce, sans doublon pour un élève déjà prévenu. Un brouillon n'est jamais annoncé.

---

## 7. Conventions

### 7.1 Générales

- Documentation et commentaires de code en français ; identifiants du code (variables, fonctions, fichiers), messages de log et messages de commit en anglais.
- **Noms explicites** : le nom d'une variable, d'une fonction, d'un paramètre ou d'une constante doit suffire à comprendre ce qu'elle contient ou à quoi elle sert. Pas de lettre seule ni d'abréviation à deviner (seuls `i` pour un indice de boucle et `err` pour une exception interceptée sont tolérés).
- Python : PEP 8, annotations de type sur les fonctions publiques.
- CSS : classes en `kebab-case`.
- JavaScript : vanilla, sans librairie ; toute dépendance exige une validation de l'équipe.
- Chaque fonctionnalité est livrée avec ses tests dans `tests/`.
- Aucun secret dans le dépôt (`.env` est ignoré par git ; `.env.example` est versionné et ne contient aucune valeur).

Exemples de noms explicites :

| À éviter | Préférer | Pourquoi |
|---|---|---|
| `n`, `cnt` | `question_count` | on sait ce qu'on compte |
| `fh` | `file_handler` | aucune abréviation à deviner |
| `res`, `data` | `quiz_result`, `lesson_title` | le nom dit ce que la valeur contient |
| `30` écrit en dur | `BACKUP_COUNT = 30` | la valeur a un nom qui dit son utilité |
| `check(lesson)` | `is_lesson_unlocked(lesson)` | le nom d'une fonction dit ce qu'elle fait |

### 7.2 Git

**Format des commits** (Conventional Commits)

```
<type>(<portée>): <description>
```

- Le message est **en anglais**.
- La description est à l'impératif (`add`, `fix`, `remove`…), en minuscules, sans point final, 72 caractères maximum.
- La portée est optionnelle : `auth`, `qcm`, `tickets`, `queries`, `docs`…
- Un corps peut suivre après une ligne vide pour expliquer le *pourquoi*.
- Un commit = un changement logique.
- **Copilot n'est jamais co-auteur** : les commits, créés ou poussés avec ou sans assistant IA, ne contiennent jamais la ligne `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>`.

**Types**

| Type | Usage |
|---|---|
| `feat` | Nouvelle fonctionnalité |
| `fix` | Correction de bug |
| `refactor` | Réécriture sans changement de comportement |
| `docs` | Documentation uniquement |
| `test` | Ajout ou modification de tests |
| `style` | Mise en forme (espaces, formatage), sans changement de logique |
| `perf` | Amélioration de performance |
| `chore` | Maintenance : dépendances, configuration, `.gitignore` |
| `ci` | Intégration continue |
| `revert` | Annulation d'un commit précédent |

**Exemples**

```
feat(qcm): add per-question timer
fix(auth): reject emails without a domain
refactor(queries): extract .sql file loading
docs: add git convention
test(qcm): cover score computation
```

**Branches** : `<type>/<description-en-kebab-case>`, avec les mêmes types que les commits.

Exemples : `feat/qcm-timer`, `fix/ticket-status`, `docs/git-convention`.

### 7.3 Documentation du code

#### En-tête de fichier

Chaque fichier source (y compris `__init__.py`) commence par **une phrase** qui décrit son rôle.

| Fichier | Forme |
|---|---|
| Python | Docstring de module : `"""Calcule les scores et les statuts des QCM."""` |
| JavaScript | `// …` |
| CSS | `/* … */` |
| HTML | `<!-- … -->` juste sous `<!DOCTYPE html>` |
| SQL | `-- …` |

#### Docstrings Python

Style Google, en français. Toute fonction ou méthode, publique ou privée, a une docstring :

| Partie | Contenu | Présence |
|---|---|---|
| Description | 2 à 3 phrases | Toujours |
| `Args:` | Un paramètre par ligne : `nom: description` | Si la fonction a des paramètres |
| `Returns:` | Ce qui est retourné, ou `None` si rien n'est retourné | Toujours |
| `Raises:` | Chaque exception levée volontairement | Si la fonction en lève |

Les fonctions de test (`tests/`) sont dispensées de docstring ; l'en-tête de fichier reste obligatoire.

Fonction qui retourne une valeur :

```python
def compute_score(correct_answers: int, total_questions: int) -> int:
    """Calcule le score d'un QCM en pourcentage.

    Le score est arrondi à l'entier le plus proche. Un QCM sans question n'a
    pas de score calculable.

    Args:
        correct_answers: Nombre de bonnes réponses données par l'étudiant.
        total_questions: Nombre total de questions du QCM.

    Returns:
        Le score en pourcentage, entre 0 et 100.

    Raises:
        ValueError: Si le nombre de questions est nul ou négatif.
    """
```

Fonction sans valeur de retour :

```python
def mark_notification_read(notification_id: int) -> None:
    """Marque une notification comme lue.

    La notification reste dans l'historique de l'étudiant mais n'est plus
    signalée comme nouvelle.

    Args:
        notification_id: Identifiant de la notification.

    Returns:
        None
    """
```

### 7.4 Style de code Python

Ces règles supposent **Python ≥ 3.10** (`match/case`).

| Règle | En bref |
|---|---|
| Pas de `if` seul | Tout `if` a un `else` |
| `match/case` | Pour brancher sur une valeur, un type ou une structure ; `case _` obligatoire |
| Erreurs | `try/except` précis ; chaque `except` journalise puis propage |
| `finally` | Uniquement après un `except` |
| Logger | Au moins un appel `logger.<niveau>(…)` par fonction |
| Taille des fonctions | Au-delà de 40 lignes (docstring comprise), on essaie de la découper |

#### Pas de `if` seul

Tout `if` a un `else`. Un garde-fou suivi d'un `return` ou d'un `raise` isolé est refusé : la branche d'erreur va dans le `else`.

```python
# Interdit
if not is_valid:
    raise ValueError("invalide")
return compute()

# Attendu
if is_valid:
    result = compute()
else:
    logger.error("Invalid value")
    raise ValueError("invalide")
return result
```

#### `match/case`

À utiliser à la place d'une chaîne de `if/elif` pour brancher sur un statut, un rôle, un type d'exception… Le cas `case _` est obligatoire : il journalise puis lève une exception (voir l'exemple complet plus bas).

#### Gestion des erreurs

- `try/except` autour des opérations qui peuvent échouer (fichiers, base de données, appels externes).
- Exceptions précises : jamais de `except:` nu.
- Chaque `except` journalise l'erreur puis la propage : `raise`, ou `raise NouvelleErreur(...) from err`. Une exception n'est jamais avalée.
- `finally` n'existe qu'après un `except` : `try / except … raise / finally`.
- `with` reste le moyen de gérer les fichiers et les connexions.

```python
# Interdit : try / finally seul
try:
    ...
finally:
    ...

# Attendu
try:
    sql = path.read_text(encoding="utf-8")
except OSError as err:
    logger.error("Cannot read %s: %s", path, err)
    raise
finally:
    logger.debug("Finished reading %s", path)
```

#### Logger

- Chaque module déclare `logger = logging.getLogger(__name__)` (voir [4.1 Logs](#41-logs)).
- Chaque fonction contient au moins un appel `logger.<niveau>(…)`, avec le niveau adapté.
- Les fonctions de test sont dispensées.
- Les messages sont en anglais (voir [4.1 Logs](#41-logs)).

#### Taille des fonctions

**40 lignes** est un seuil, pas une interdiction : quand une fonction le dépasse, **on essaie de la découper** en plusieurs fonctions plus petites, chacune avec un nom explicite ; la fonction d'origine ne fait plus qu'enchaîner ces étapes. On compte de la ligne `def` jusqu'à la dernière ligne de la fonction, **docstring comprise**, lignes vides incluses.

- Si le découpage n'a pas de sens (la fonction fait une seule chose et la couper la rendrait plus difficile à lire), on peut la garder telle quelle. Ce choix se justifie dans la revue de code.
- Une fonction utilisée uniquement dans son module est privée : son nom commence par `_` (convention PEP 8).
- Chaque fonction créée suit les mêmes règles que les autres : docstring complète (même privée), au moins un appel de logger, gestion des erreurs.

```python
# Avant : une seule fonction lit le CSV, valide chaque ligne et écrit en base
def import_users(csv_path: Path) -> int: ...

# Après : une fonction par étape, `import_users` ne fait que les enchaîner
def _read_csv_rows(csv_path: Path) -> list[dict[str, str]]: ...
def _validate_user_row(user_row: dict[str, str]) -> None: ...
def _insert_user(user_row: dict[str, str]) -> None: ...
def import_users(csv_path: Path) -> int: ...
```

#### Exemple complet

```python
"""Convertit les statuts techniques des leçons en libellés affichés."""
import logging

logger = logging.getLogger(__name__)


def get_status_label(status: str) -> str:
    """Retourne le libellé affiché pour le statut d'une leçon.

    Le statut vient de la base de données, le libellé est celui des maquettes.

    Args:
        status: Statut technique : "validated", "in_progress" ou "locked".

    Returns:
        Le libellé français correspondant.

    Raises:
        ValueError: Si le statut est inconnu.
    """
    match status:
        case "validated":
            label = "Validée"
        case "in_progress":
            label = "En cours"
        case "locked":
            label = "Verrouillée"
        case _:
            logger.error("Unknown lesson status: %r", status)
            raise ValueError(f"Statut de leçon inconnu : {status!r}")
    logger.debug("Status %s -> label %s", status, label)
    return label
```

Les équivalents JavaScript (`try/catch` avec `throw`, `switch`, journalisation) seront définis avec le choix d'un outil de test et de lint JavaScript.

---

## 8. Tests

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt   # requirements.txt (exécution) + pytest et pytest-cov
pytest                  # suite complète
pytest tests/queries    # un dossier (common, backend ou queries)
pytest tests/backend/test_cli.py -k create_admin   # un fichier, filtré par nom de test
pytest --cov=src        # avec couverture
```

- **Organisation des tests** : `tests/` reprend les dossiers du code testé. Un fichier de test par fichier source Python, nommé `test_<fichier>.py` et rangé dans le dossier correspondant : `tests/common/` pour `src/common/` (`test_logger.py`, `test_data_query.py`, `test_database.py`), `tests/backend/` pour `src/backend/` (`test_cli.py`, `test_messages.py`, `test_demo_data.py`, `test_security.py`, `test_password_policy.py`, et `test_backend.py` pour `backend/__init__.py` ; un `conftest.py` y porte les fixtures communes à tout le backend : base de test copiée d'un modèle, `app`, `create_user` (compte déjà initialisé par défaut, `must_change_password=1` pour un compte importé), `log_in`, qui crée un compte du niveau demandé et le connecte avec le vrai formulaire, `log_in_with_temporary_password` (même chose pour un compte à initialiser) et `read_account` (hash et `must_change_password` lus en base)), `tests/backend/services/` pour `src/backend/services/` (`test_users.py`, `test_user_import.py`, `test_course_import.py`, `test_course_media.py`, `test_quiz_import.py`, `test_quiz_preview.py`), `tests/backend/routes/` pour `src/backend/routes/` (`test_auth.py`, `test_student.py`, `test_teacher.py`, `test_admin.py`, `test_media.py`, `test_public.py`, et `test_routes.py` pour `routes/__init__.py`, qui vérifie aussi la règle d'accès de chaque route pour chaque rôle ; un `conftest.py` y porte les fixtures propres aux pages, dont `student_client`, `teacher_client` et `admin_client`), et `tests/test_wsgi.py` et `tests/test_docker.py` à la racine, pour `src/wsgi.py` et pour `Dockerfile`, `compose.yaml` et `.dockerignore`. Pour les `.sql`, un fichier de test par **dossier** de `queries/` et non par fichier `.sql`, rangé dans `tests/queries/` et nommé `test_<dossier>_queries.py` (`test_users_queries.py`, `test_groups_queries.py`, `test_courses_queries.py`, `test_lessons_queries.py`, `test_qcm_queries.py`, `test_progress_queries.py`, `test_results_queries.py`, `test_dashboard_queries.py`, `test_certificates_queries.py`, `test_notifications_queries.py`, `test_tickets_queries.py`). Le dossier `schema/` a `tests/queries/test_schema.py` (tables, contraintes, valeurs par défaut, vues). Un test va dans le fichier du dossier de la requête qu'il vérifie, même s'il en utilise d'autres pour préparer ses données. Les tests de `users` incluent le cas de l'injection SQL. `pytest.ini` ajoute `src/` au chemin Python : les tests importent directement `from common.logger import …`.
- **Pas de `__init__.py` dans `tests/`**, ni dans ses sous-dossiers. pytest importe chaque fichier de test par son seul nom : deux fichiers de test ne doivent donc jamais porter le même nom, même dans des dossiers différents. Un `__init__.py` dans `tests/backend/` ou `tests/common/` ferait de ce dossier un paquet `backend` ou `common` qui masquerait le vrai paquet de `src/` : toute la suite échouerait avec `ImportError: cannot import name 'create_app' from 'backend' (tests/backend/__init__.py)`.
- Un test qui calcule un chemin depuis son propre emplacement doit tenir compte de son dossier : depuis `tests/backend/`, la racine du dépôt est `Path(__file__).resolve().parents[2]`.
- Un test n'écrit jamais dans `logs/`, dans `queries/`, dans `uploads/` ni dans `epidev.db` : la fixture `app` fixe `UPLOAD_FOLDER` sur un dossier temporaire (`upload_folder`) ; `make_png` et `make_mp4` fabriquent de vrais fichiers PNG et MP4 ; `create_group`, `assign_teacher_group` et `count_rows` préparent et comptent les données d'un import de cours ; les fichiers temporaires, y compris la base, passent par `tmp_path` (chaque test crée sa base temporaire avec `executescript(load_query("schema/create_tables"))`).
- **Fichiers de cache** : `pytest` et `flask` laissent par défaut des dossiers `__pycache__/` (bytecode Python, normal et ignoré par git) et pytest un dossier `.pytest_cache/`. `pytest.ini` désactive ce dernier avec `-p no:cacheprovider` (en contrepartie, `pytest --lf` n'est plus disponible). Pour les `__pycache__`, aucun fichier du dépôt ne suffit : Python décide d'écrire le bytecode avant de lire `conftest.py` (un `conftest.py` avec `sys.dont_write_bytecode = True` laisserait son propre `.pyc`). Il faut donc définir `PYTHONDONTWRITEBYTECODE=1` dans l'environnement de chaque développeur. Cette variable empêche Python d'écrire les `__pycache__`, pour `pytest` comme pour `flask` :

  ```bash
  echo 'export PYTHONDONTWRITEBYTECODE=1' >> ~/.bashrc   # une fois : valable pour les nouveaux terminaux (Linux / macOS)
  export PYTHONDONTWRITEBYTECODE=1                        # terminal actuel : le .bashrc ne s'applique qu'aux nouveaux terminaux
  ```

  Sous PowerShell : `setx PYTHONDONTWRITEBYTECODE 1` pour les nouveaux terminaux, `$env:PYTHONDONTWRITEBYTECODE = 1` pour le terminal actuel. Les `__pycache__` déjà créés restent en place : les supprimer une fois. `pytest --cov` crée aussi un fichier `.coverage`, ignoré par git.
- **Tests des accès** : les vues de l'espace administrateur ouvrent la base par défaut (`get_connection()`) au lieu de `app.config["DATABASE"]`. La fixture `admin_uses_test_database` (appliquée d'office aux tests de `tests/backend/routes/`) redirige leur connexion vers la base de test : sans elle, un test qui les appelle lirait et écrirait dans le vrai `epidev.db`. `database_content` (même dossier) lit les tables que les pages peuvent modifier : un test compare l'état avant et après une requête refusée pour prouver qu'aucune écriture n'a eu lieu.
- `tests/backend/routes/test_request_limits.py` envoie, avec des données fictives, les plus gros fichiers que chaque fonctionnalité accepte (CSV de 200 lignes, QCM de plus de 128 Kio, cours avec une image et une vidéo à la limite, modification d'une leçon de 800 Ko avec une image de 5 Mo) et les plus longs champs de texte (5 000 émojis) : aucun ne doit être bloqué par le plafond global.
- `tests/backend/routes/test_access_boundaries.py` vérifie les frontières entre comptes du même rôle avec six comptes fictifs (Emma propriétaire, Lucas du même groupe, Noa d'un autre groupe, deux professeurs de groupes différents, un administrateur) : résultat, certificat et ticket d'Emma ne sont lus que par elle (404 pour un élève, 403 pour un autre rôle), un professeur ne voit que les élèves de ses groupes et jamais leur e-mail. `tests/test_ci.py` vérifie le workflow et le script de CI.
- `tests/backend/test_cli.py` couvre `init-db`, `create-admin` et `create-student`. Il protège la machine du développeur : une fixture retire les variables `ADMIN_*` de l'environnement (elles fausseraient les résultats), une autre remplace `get_connection` par une version qui exige un chemin, donc un oubli de `current_app.config["DATABASE"]` fait échouer le test au lieu d'ouvrir le vrai `epidev.db`.
- `setup_logging` modifie le logger racine, qui est global : les tests qui l'appellent restaurent l'état initial (voir la fixture de `tests/common/test_logger.py`). Après un appel à `setup_logging`, `caplog` ne voit plus rien (les handlers sont remplacés) : utiliser `capsys`.
- Les tests JavaScript seront ajoutés une fois l'outil de test JavaScript choisi.

---

## 9. Sécurité et intégration continue

### 9.1 Contrôles

`scripts/security-checks.sh <contrôle>` lance en local exactement ce que lance la CI (bash, Linux ou WSL). `all` les enchaîne tous, même si l'un échoue, et échoue si l'un a échoué ; chaque contrôle est un processus à part (dans un `if`, bash ignorerait `set -e`).

| Contrôle | Commande réelle | Condition d'échec |
|---|---|---|
| `tests` | `python -m pytest --cov=src --cov-report=term-missing:skip-covered -q` | un test échoue (sur Python 3.10, version minimale, et 3.12, celle de l'image). Les empreintes de Basecoat sont vérifiées par `tests/backend/test_frontend.py` |
| `dependencies` | `python -m pip_audit --strict -r requirements-dev.txt` | une faille connue dans une dépendance (exécution ou test), ou une dépendance qui ne peut pas être auditée. Les versions résolues sont celles d'un `pip install` neuf |
| `secrets` | `trivy fs --scanners secret --exit-code 1` | un secret dans un fichier du dépôt (`.env`, `data/`, `logs/`, `uploads/`, `.venv/` sont des fichiers locaux, hors d'un dépôt cloné). **Limite** : l'historique git n'est pas analysé |
| `sast` | `python -m bandit -r src -ll -q` | une alerte de gravité moyenne ou haute dans `src/` |
| `docker` | `trivy config --exit-code 1 --severity MEDIUM,HIGH,CRITICAL` ; `docker build --pull` ; `trivy image --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed --scanners vuln,secret` ; démarrage du conteneur | Dockerfile à risque (root, pas de `HEALTHCHECK`…), faille HIGH ou CRITICAL **avec correctif disponible** dans l'image, image en root, conteneur qui n'est pas `healthy` en 90 s |

Déclencheurs du workflow (`.github/workflows/ci.yml`) : toute demande de fusion (`pull_request`), les poussées sur `main` et `master`, une exécution hebdomadaire (de nouvelles failles sont publiées sans que le code change) et le lancement manuel. Permissions du jeton réduites à `contents: read`, actions fixées par l'empreinte du commit, `persist-credentials: false`.

### 9.2 Outils et validation par l'équipe

`pytest` et `pytest-cov` étaient déjà là. Les outils ci-dessous sont **proposés**, pas encore validés par l'équipe (règle du projet : aucune dépendance sans validation) ; ils ne sont ni dans `requirements.txt`, ni dans l'image Docker, ni importés par le code.

| Outil | Version | Rôle | Statut |
|---|---|---|---|
| pip-audit (PyPA) | 2.10.1 | failles connues des dépendances Python | à valider |
| bandit (PyCQA) | 1.9.4 | analyse statique du code Python | à valider |
| trivy (Aqua Security) | 0.76.2 | secrets, Dockerfile, failles de l'image | à valider (déjà installé sur le poste de développement) |
| actions GitHub | `checkout` 4.4.0, `setup-python` 5.6.0, `setup-trivy` 0.2.6 | exécution du workflow | à valider |

Pour aller plus loin (non fait, à décider) : un fichier de dépendances verrouillé avec empreintes (`uv pip compile --generate-hashes`), `gitleaks` pour l'historique git, une CSP globale, l'épinglage de l'image de base par empreinte.

### 9.3 Exceptions justifiées

- **bandit B105 (gravité faible, 20 alertes)** : faux positifs, noms de constantes ou textes d'erreur qui contiennent « password » ou « token » (`FIRST_PASSWORD_ENDPOINT = "first_password"`, `CSRF_FORM_FIELD = "csrf_token"`, messages de `messages.py`). Aucune valeur secrète n'est écrite dans le code. Le contrôle ne bloque qu'à partir de la gravité moyenne.
- **trivy `--ignore-unfixed`** : une faille de l'image sans correctif publié ne peut pas être corrigée par un changement du dépôt ; elle réapparaît dans le contrôle hebdomadaire dès qu'un correctif sort. Le `Dockerfile` applique `apt-get upgrade` pour que les correctifs Debian déjà publiés ne bloquent pas le build.
- **Lignes d'accès de Werkzeug** : volontairement absentes des journaux (voir 4.1) ; un reverse proxy de production tient son propre journal d'accès.

### 9.4 Mise à jour d'une installation existante

Vérifiée le 15/12/2026 sur une copie de test (Docker Compose et lancement local) : ancienne image en root avec `SECRET_KEY` courte et `data/` créé par `root`, puis copie de la base réelle (19 tables, 389 lignes). Résultats observés :

| Situation | Comportement | Action |
|---|---|---|
| `SECRET_KEY` de moins de 32 caractères (15 et 31 essayés ; 32 et 64 démarrent) | `RuntimeError: SECRET_KEY must be at least 32 characters long`, conteneur arrêté (`exited 1`), la clé n'apparaît ni dans les logs ni dans la sortie | générer une clé de 64 caractères (`token_hex(32)`) ; la clé actuelle de 65 caractères du `.env` de développement est acceptée |
| `data/epidev.db` et `data/uploads/` appartenant à `root` | le conteneur est `healthy` (la vérification lit `/login`) mais `init-db` répond `attempt to write a readonly database` et la connexion répond 503 | `sudo chown -R 1000:1000 data`, ou `docker run --rm -v "$PWD/data:/data" busybox chown -R 1000:1000 /data` |
| `data/` inscriptible par l'UID 1000 | `init-db` relançable sans changement (le nombre de lignes de chaque table est identique), connexion, premier mot de passe, import de cours (201) et écriture dans `data/uploads/` par l'utilisateur non root | aucune |
| `docker compose down` puis `up` (sans `-v`) | base, médias et nouveau mot de passe conservés ; seule la ligne `login_failures` d'une tentative de test s'ajoute | aucune |
| Anciens comptes | gardent leur mot de passe haché (la politique de `create-admin` ne s'applique qu'aux nouveaux) ; un compte à `must_change_password = 1` le choisit à la connexion | aucune |
| `logs/epidev.log` existant en `0644` | conservé avec son contenu, passé en `0600` au démarrage suivant | aucune |
| Sessions ouvertes avant la mise à jour | restent valides (le cookie d'avant, avec e-mail et nom, est lu sans erreur) jusqu'à 12 h | aucune |

Retour arrière : une ancienne image (root) lit et écrit un `data/` au nom de l'UID 1000. Les étapes utilisateur sont dans le README, « Mettre à jour une installation existante ».

### 9.5 Réglages du dépôt distant

La plateforme est **GitHub** : dépôt public `DevJoySR/epidev`, branche par défaut `main`. Constats du 16/12/2026, relevés par l'API publique de GitHub (sans droits d'administration) :

| Constat | Résultat |
|---|---|
| `.github/workflows/ci.yml` du dépôt distant | identique à celui préparé dans le dossier de travail (seul l'en-tête de commentaire a été mis à jour depuis) |
| Premier passage du workflow (poussée sur `main`, commit `5a6bfff`) | les 6 contrôles réussissent : `tests (Python 3.10)`, `tests (Python 3.12)`, `dépendances (pip-audit)`, `secrets (trivy)`, `analyse statique (bandit)` et `image Docker (trivy)` ; durée d'environ 7 minutes, dominée par les tests |
| Protection de la branche `main` | **absente** (`protected = false`) : un contrôle en échec n'empêche pas aujourd'hui la fusion |

Les réglages ci-dessous demandent les droits d'administrateur du dépôt et restent à faire :

| Réglage | Rôle |
|---|---|
| Protection de branche ou ensemble de règles (*Branch protection rule* / *Ruleset*) sur `main` : exiger la réussite des contrôles `tests (Python 3.10)`, `tests (Python 3.12)`, `dépendances (pip-audit)`, `secrets (trivy)`, `analyse statique (bandit)` et `image Docker (trivy)`, exiger une demande de fusion | rend les contrôles obligatoires avant la fusion |
| Permissions de workflow en lecture seule par défaut (*Settings > Actions > General*) | le fichier demande déjà `contents: read` ; ce réglage le garantit aussi pour un futur workflow |
| Alertes Dependabot et analyse des secrets avec protection à la poussée (*Settings > Code security*) | complète `pip-audit` et `trivy` en continu et sur l'historique (disponibles gratuitement sur un dépôt public) |
| Validation des outils du §9.2 par l'équipe | levée de la règle sur les dépendances |

Le déclenchement sur une demande de fusion (`pull_request`) n'a pas encore été observé : seule la poussée sur `main` l'a été. Il se vérifie à la première demande de fusion, dont les six contrôles doivent apparaître dans l'onglet *Checks*.

Autre plateforme (GitLab CI, Jenkins…) : seul le fichier `ci.yml` est à réécrire, chaque job tient en une ligne (`bash scripts/security-checks.sh <contrôle>`) après installation de `requirements-ci.txt` et de trivy.
