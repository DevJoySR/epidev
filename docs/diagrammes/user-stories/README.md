# Diagrammes des User Stories d'EpiDev

Fichiers draw.io générés par `../generator/generate.py` (ne pas les modifier à la main : modifier le générateur puis relancer `python generate.py` depuis `docs/diagrammes/generator/`). Ils s'ouvrent et se modifient dans [diagrams.net](https://app.diagrams.net) (Fichier → Ouvrir depuis → Appareil). Vue d'ensemble : [`../parcours-global-epidev.drawio`](../parcours-global-epidev.drawio).

Les correspondances viennent de la synthèse des tickets Jira du 29/11/2026 (projet EPIDEV, clé SCRUM). Chaque diagramme représente le **fonctionnement réel du code** (branche `develop`, 29/11) ; « État réel » le compare à l'exigence Jira. La synthèse ne reprend pas tous les critères d'acceptation : une story « conforme à la synthèse » peut encore avoir un critère non vérifié.

31 fichiers : 30 User Stories et stories de permissions Jira (SCRUM-9 à SCRUM-39), 1 fonctionnalité hors Jira ; 54 pages.

| Jira | US | Titre | Rôles | Fichier | Pages | État réel | Conformité |
|---|---|---|---|---|---|---|---|
| SCRUM-9 | US01 | Importer des utilisateurs par CSV | Administrateur | [SCRUM-9_US01_import-utilisateurs.drawio](SCRUM-9_US01_import-utilisateurs.drawio) | 2 | Implémentée | Conforme à la synthèse |
| SCRUM-10 | US02 | Gérer l'accès par groupe (changer un élève de groupe, retirer un cours) | Administrateur | [SCRUM-10_US02_gestion-acces-groupes.drawio](SCRUM-10_US02_gestion-acces-groupes.drawio) | 3 | Implémentée | Conforme à la synthèse |
| SCRUM-12 | US03 | Définir le premier mot de passe | Étudiant, professeur, administrateur | [SCRUM-12_US03_premier-mot-de-passe.drawio](SCRUM-12_US03_premier-mot-de-passe.drawio) | 2 | Implémentée | Conforme à la synthèse |
| SCRUM-13 | US04 | Importer un cours HTML et ses médias | Administrateur, professeur (ses groupes) | [SCRUM-13_US04_import-cours-html.drawio](SCRUM-13_US04_import-cours-html.drawio) | 3 | Implémentée | Conforme à la synthèse |
| SCRUM-14 | US06 | Importer un QCM | Administrateur | [SCRUM-14_US06_import-qcm.drawio](SCRUM-14_US06_import-qcm.drawio) | 3 | Implémentée | Conforme à la synthèse |
| SCRUM-15 | US11 | Lire et terminer une leçon (progression et déverrouillage) | Étudiant | [SCRUM-15_US11_lecture-validation-lecons.drawio](SCRUM-15_US11_lecture-validation-lecons.drawio) | 3 | Implémentée | Conforme à la synthèse |
| SCRUM-16 | US12 | Passer un QCM | Étudiant | [SCRUM-16_US12_passer-qcm.drawio](SCRUM-16_US12_passer-qcm.drawio) | 2 | Implémentée | Conforme à la synthèse |
| SCRUM-17 | US13 | Consulter les notes et résultats (meilleur score par QCM) | Administrateur | [SCRUM-17_US13_notes-resultats-admin.drawio](SCRUM-17_US13_notes-resultats-admin.drawio) | 1 | Implémentée | Écart (voir détail) |
| SCRUM-18 | US18 | Réinitialiser son mot de passe (lien sécurisé) | Utilisateur, administrateur | [SCRUM-18_US18_reinitialisation-mot-de-passe.drawio](SCRUM-18_US18_reinitialisation-mot-de-passe.drawio) | 2 | Non réalisée ; repli par l'administrateur | Écart (voir détail) |
| SCRUM-19 | US23 | Connexion et déconnexion | Étudiant, professeur, administrateur | [SCRUM-19_US23_connexion-deconnexion.drawio](SCRUM-19_US23_connexion-deconnexion.drawio) | 3 | Implémentée | Conforme à la synthèse |
| SCRUM-20 | US05 | Modifier une leçon (titre, contenu, médias) | Administrateur | [SCRUM-20_US05_modifier-lecon.drawio](SCRUM-20_US05_modifier-lecon.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-21 | US08 | Définir le seuil de réussite | Administrateur (import) ; étudiant (affichage) | [SCRUM-21_US08_seuil-reussite.drawio](SCRUM-21_US08_seuil-reussite.drawio) | 1 | Partielle | Écart (voir détail) |
| SCRUM-22 | US09 | Consulter sa progression | Étudiant | [SCRUM-22_US09_consulter-progression.drawio](SCRUM-22_US09_consulter-progression.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-23 | US10 | Gérer une étape échouée (nouvelle tentative, rattrapage, bonus) | Étudiant ; administrateur ou professeur (import des leçons spéciales) | [SCRUM-23_US10_etape-echouee-rattrapage-bonus.drawio](SCRUM-23_US10_etape-echouee-rattrapage-bonus.drawio) | 3 | Partielle | Écart (voir détail) |
| SCRUM-24 | US16 | Tableau de bord administrateur | Administrateur | [SCRUM-24_US16_tableau-de-bord-administrateur.drawio](SCRUM-24_US16_tableau-de-bord-administrateur.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-25 | US17 | Tableau de bord étudiant | Étudiant | [SCRUM-25_US17_tableau-de-bord-etudiant.drawio](SCRUM-25_US17_tableau-de-bord-etudiant.drawio) | 1 | Implémentée (défaut connu) | Écart (voir détail) |
| SCRUM-26 | US19 | Reprendre un cours | Étudiant | [SCRUM-26_US19_reprendre-cours.drawio](SCRUM-26_US19_reprendre-cours.drawio) | 1 | Partielle | Écart (voir détail) |
| SCRUM-27 | US24 | Activer un compte importé | Administrateur (import) ; étudiant ou professeur (activation) | [SCRUM-27_US24_activer-compte-importe.drawio](SCRUM-27_US24_activer-compte-importe.drawio) | 1 | Implémentée par SCRUM-9 et SCRUM-12 (écart) | Écart (voir détail) |
| SCRUM-28 | US25 | Créer et consulter ses tickets | Étudiant, professeur | [SCRUM-28_US25_creer-consulter-tickets.drawio](SCRUM-28_US25_creer-consulter-tickets.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-29 | US26 | Répondre aux tickets | Administrateur ; auteur du ticket (lecture) | [SCRUM-29_US26_repondre-tickets.drawio](SCRUM-29_US26_repondre-tickets.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-30 | US27 | Résoudre, archiver et restaurer un ticket | Administrateur | [SCRUM-30_US27_resolution-archivage-tickets.drawio](SCRUM-30_US27_resolution-archivage-tickets.drawio) | 2 | Implémentée (restauration provisoire) | Conforme à la synthèse |
| SCRUM-31 | US07 | Programmer la disponibilité (réalisé : ouverture d'un cours par groupe) | Administrateur ; étudiant (visibilité) | [SCRUM-31_US07_ouverture-cours-par-groupe.drawio](SCRUM-31_US07_ouverture-cours-par-groupe.drawio) | 1 | Partielle (écart Jira) | Écart (voir détail) |
| SCRUM-32 | US14 | Retour valorisant après un test réussi | Étudiant | [SCRUM-32_US14_retour-valorisant.drawio](SCRUM-32_US14_retour-valorisant.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-33 | US15 | Publier un cours et notifier les élèves (notifications internes) | Administrateur (publication) ; étudiant (destinataire) | [SCRUM-33_US15_publication-notifications.drawio](SCRUM-33_US15_publication-notifications.drawio) | 3 | Implémentée (interne) ; Teams désactivé | Conforme à la synthèse |
| SCRUM-34 | US20 | Obtenir et télécharger un certificat PDF | Étudiant (administrateur : lecture) | [SCRUM-34_US20_certificats-pdf.drawio](SCRUM-34_US20_certificats-pdf.drawio) | 2 | Implémentée | Conforme à la synthèse |
| SCRUM-35 | US21 | Ajouter un mode sombre | Étudiant, professeur, administrateur | [SCRUM-35_US21_mode-sombre.drawio](SCRUM-35_US21_mode-sombre.drawio) | 1 | Partielle | Écart (voir détail) |
| SCRUM-36 | ROLE-01 | Définir les permissions de l'administrateur | Administrateur | [SCRUM-36_ROLE-01_permissions-administrateur.drawio](SCRUM-36_ROLE-01_permissions-administrateur.drawio) | 2 | Implémentée | Conforme à la synthèse |
| SCRUM-37 | ROLE-02 | Définir et tester les permissions du professeur | Professeur | [SCRUM-37_ROLE-02_permissions-professeur.drawio](SCRUM-37_ROLE-02_permissions-professeur.drawio) | 2 | Implémentée | Conforme à la synthèse |
| SCRUM-38 | ROLE-03 | Définir et tester les permissions de l'étudiant | Étudiant | [SCRUM-38_ROLE-03_permissions-etudiant.drawio](SCRUM-38_ROLE-03_permissions-etudiant.drawio) | 1 | Implémentée | Conforme à la synthèse |
| SCRUM-39 | ROLE-04 | Mettre en place le contrôle des accès | Visiteur, étudiant, professeur, administrateur | [SCRUM-39_ROLE-04_controle-acces.drawio](SCRUM-39_ROLE-04_controle-acces.drawio) | 1 | Implémentée | Conforme à la synthèse |
| HORS-JIRA | SANS-US | Dupliquer un cours ou une leçon | Administrateur | [HORS-JIRA_SANS-US_duplication-cours-lecons.drawio](HORS-JIRA_SANS-US_duplication-cours-lecons.drawio) | 2 | Implémentée | Hors Jira |

## Écarts entre Jira et le code

- **SCRUM-17 · US13 — Consulter les notes et résultats (meilleur score par QCM)** : Implémentée (PR #24) : statut et meilleur score par QCM, recherche, filtre. Écart Jira : date des tentatives non affichée ; compteurs non affichés
- **SCRUM-18 · US18 — Réinitialiser son mot de passe (lien sécurisé)** : Lien par e-mail avec jeton : non réalisé (aucun canal d'envoi choisi). Repli implémenté au lot 2 (A09) : l'administrateur réinitialise le mot de passe
- **SCRUM-21 · US08 — Définir le seuil de réussite** : Seuil validé (0 à 100, 70 par défaut), enregistré, comparé au score en SQL, figé à la soumission et affiché à l'élève avant le QCM. Écart Jira : seuil réglable seulement dans le JSON d'import, aucun écran pour le modifier (requête qcm/update_quiz_pass_threshold jamais appelée)
- **SCRUM-23 · US10 — Gérer une étape échouée (nouvelle tentative, rattrapage, bonus)** : Statut Échoué conservé, nouvelle tentative si repassable, blocage sinon, leçon de rattrapage après le QCM final (PR #26). Écart Jira : aucun message explicatif après un échec ; révision seulement pour le QCM final
- **SCRUM-25 · US17 — Tableau de bord étudiant** : Cours accessibles, progression, prochaine étape, activité récente avec les scores, accès rapides, données de l'élève connecté seulement. Défaut P1 : la carte « Continue sur ta lancée » peut mêler deux cours
- **SCRUM-26 · US19 — Reprendre un cours** : La reprise ouvre la prochaine étape à faire, recalculée depuis la progression enregistrée : elle survit à la déconnexion et respecte les accès. Écart Jira : la dernière étape consultée n'est pas enregistrée (ouvrir une leçon sans la terminer n'est pas mémorisé)
- **SCRUM-27 · US24 — Activer un compte importé** : Compte créé par CSV avec un rôle imposé et un mot de passe temporaire, activé au choix du premier mot de passe. Écart : une page publique /inscription (provisoire, répond 501) existe encore, avec un lien « Créer un compte » sur la connexion
- **SCRUM-31 · US07 — Programmer la disponibilité (réalisé : ouverture d'un cours par groupe)** : Jira demande la disponibilité d'une leçon ; le code programme l'ouverture d'un cours entier, par groupe (date et heure, contrôle avant accès, état affiché à l'admin). Aucune date par leçon
- **SCRUM-35 · US21 — Ajouter un mode sombre** : Bouton « Mode sombre » dans les trois espaces, choix gardé dans le navigateur (localStorage). Écarts : les contrôles natifs restent clairs (boutons radio du QCM peu lisibles, P1), choix non lié au compte, pages publiques non concernées

## Tickets Jira sans fichier dédié

Tâches techniques ou d'interface, représentées ailleurs :

| Tickets | Objet | Où |
|---|---|---|
| SCRUM-40, SCRUM-48 | Interfaces de connexion et de réinitialisation | SCRUM-19 (US23), SCRUM-18 (US18) ; audit UI/UX |
| SCRUM-41 | Journalisation | page Architecture du diagramme global |
| SCRUM-42, SCRUM-54 | Schéma de la base de données | page Architecture ; cylindres « Données » de chaque diagramme |
| SCRUM-43, SCRUM-46 | Chargement des requêtes SQL, requêtes métier | page Architecture (queries/*.sql, load_query) |
| SCRUM-44 | Connexion SQLite | page Architecture (get_connection) |
| SCRUM-45 | Mentions légales, aide et contact | audit UI/UX (textes « à compléter » toujours visibles) |
| SCRUM-47 | Configuration Flask | page Architecture (create_app) |
| SCRUM-49 | Interface du tableau de bord étudiant | SCRUM-25 (US17) |
| SCRUM-50, SCRUM-51, SCRUM-53 | Commandes init-db, create-admin, intégration CLI | page Architecture ; parcours global (mise en service) |
| SCRUM-52, SCRUM-55, SCRUM-56, SCRUM-57 | Typographie, footer, pourcentages, couleurs | audit UI/UX |
| SCRUM-58, SCRUM-59 | Données dynamiques, interface d'administration | SCRUM-24 (US16) ; audit UI/UX |
| SCRUM-61, SCRUM-62, SCRUM-63 | Arborescence pédagogique, ordre des blocs, QCM intermédiaires | SCRUM-15 (US11, page 3), SCRUM-14 (US06, page 3), SCRUM-22 (US09) |
| SCRUM-64, SCRUM-65, SCRUM-66, SCRUM-67 | Graphiques de résultats et de notes, statistiques utilisateurs et cours | SCRUM-24 (US16) : données lues en base |

## Détail : état et source des identifiants

### SCRUM-9 · US01 — Importer des utilisateurs par CSV

- **État** : Implémentée et testée (PR #12) ; aucun jeton CSRF à l'origine, ajouté par SCRUM-36
- **Routes** : /admin/utilisateurs/import (GET, POST)
- **Identifiants** : SCRUM-9 ↔ US01 confirmé par le prompt du ticket (historique de sessions)
- **Sources** : doc technique §2.2, §6.6 ; services/user_import.py ; routes/admin.py ; tests/backend/services/test_user_import.py

### SCRUM-10 · US02 — Gérer l'accès par groupe (changer un élève de groupe, retirer un cours)

- **État** : Implémentée (PR #25) ; suppression d'un groupe sécurisée par l'audit du 29/11 (A02)
- **Routes** : /admin/utilisateurs/changer-groupe, /admin/groupes/retirer-cours, /admin/groupes/<id>/supprimer (POST)
- **Identifiants** : SCRUM-10 ↔ US02 donné par la consigne (nom de fichier) ; non vérifié dans Jira
- **Sources** : services/administration.py ; routes/admin.py ; tests/backend/routes/test_admin_group_management.py ; doc technique §2.2

### SCRUM-12 · US03 — Définir le premier mot de passe

- **État** : Implémentée et testée (PR #13) ; révocation des autres sessions ajoutée au lot 2 (A09)
- **Routes** : /premier-mot-de-passe (GET, POST)
- **Identifiants** : SCRUM-12 ↔ US03 confirmé par le prompt du ticket (historique de sessions)
- **Sources** : doc technique §2.2, §4.4, §6.7 ; routes/auth.py ; password_policy.py ; services/users.py ; security.py

### SCRUM-13 · US04 — Importer un cours HTML et ses médias

- **État** : Implémentée (PR #14) ; import professeur ouvert par SCRUM-37 ; envoi unique (409) après l'audit E2E
- **Routes** : /admin/cours/import, /professeur/cours/import (GET, POST) ; /medias/cours/<nom> (GET)
- **Identifiants** : SCRUM-13 ↔ US04 retrouvé dans l'historique (« SCRUM-13 — US04 : Importer un cours HTML et ses médias »)
- **Sources** : doc technique §2.2, §6.6 ; services/course_import.py ; course_html.py ; services/course_media.py ; routes/course_import_page.py

### SCRUM-14 · US06 — Importer un QCM

- **État** : Implémentée (PR #15) ; règle du 29/11 (cours jamais commencé) et notifications SCRUM-33
- **Routes** : /admin/qcm/import (GET, POST) ; /admin/qcm/<id>/apercu (GET)
- **Identifiants** : SCRUM-14 ↔ US06 retrouvé dans l'historique (« US06 : Importer un QCM »)
- **Sources** : doc technique §2.2, §6.6 ; services/quiz_import.py ; services/quiz_preview.py ; queries/qcm

### SCRUM-15 · US11 — Lire et terminer une leçon (progression et déverrouillage)

- **État** : Implémentée (PR #27, réunion des deux versions le 29/11) ; Jira inaccessible pendant le développement
- **Routes** : /cours/<id>, /lecons/<id> (GET) ; /lecons/<id>/terminer (POST) ; /etudiante/lecons/… (308)
- **Identifiants** : SCRUM-15 ↔ US11 (Jira, 29/11)
- **Sources** : doc technique §2.2, §6.2, §6.3 ; services/lesson_reading.py ; routes/student.py ; vues student_course_steps et student_course_progress

### SCRUM-16 · US12 — Passer un QCM

- **État** : Implémentée (PR #16) ; seuil affiché avant le QCM, sans limite de temps, correction après soumission
- **Routes** : /qcm/<id>, /qcm/<id>/questions/<n>, /qcm/<id>/terminer (GET, POST) ; /qcm/tentatives/<id> (GET)
- **Identifiants** : SCRUM-16 ↔ US12 retrouvé dans l'historique (« US12 — Passer un QCM »)
- **Sources** : doc technique §2.2, §6.3, §6.7 ; services/quiz_attempts.py ; routes/student.py ; queries/qcm (…_and_user)

### SCRUM-17 · US13 — Consulter les notes et résultats (meilleur score par QCM)

- **État** : Implémentée (PR #24) : statut et meilleur score par QCM, recherche, filtre. Écart Jira : date des tentatives non affichée ; compteurs non affichés
- **Routes** : /admin/notes-resultats (GET, ?status=, ?q=)
- **Identifiants** : SCRUM-17 ↔ US13 (Jira, 29/11)
- **Sources** : routes/admin.py (admin_results) ; administration.list_quiz_results ; queries/results/list_results.sql ; vue student_quiz_results

### SCRUM-18 · US18 — Réinitialiser son mot de passe (lien sécurisé)

- **État** : Lien par e-mail avec jeton : non réalisé (aucun canal d'envoi choisi). Repli implémenté au lot 2 (A09) : l'administrateur réinitialise le mot de passe
- **Routes** : /mot-de-passe-oublie (GET, POST) ; /admin/utilisateurs/reinitialiser-mot-de-passe (POST)
- **Identifiants** : SCRUM-18 ↔ US18 (Jira, 29/11 : ticket « À faire »)
- **Sources** : doc technique §2.2 (A09), §4.4 ; routes/auth.py ; routes/admin.py ; services/password_reset.py ; ai.yaml (undecided)

### SCRUM-19 · US23 — Connexion et déconnexion

- **État** : Implémentée ; limitation des essais ajoutée par B-18 (PR #21), déconnexion en POST avec CSRF ; audit DevSecOps du 15/12 (hors Jira) : cookie de session limité à 12 h, sans e-mail ni nom de famille, corps de requête limité à 128 Kio
- **Routes** : /login (GET, POST) ; /logout (POST)
- **Identifiants** : SCRUM-19 ↔ US23 (Jira, 29/11)
- **Sources** : doc technique §4.4, §6.7 ; routes/auth.py ; services/users.py ; services/login_throttle.py

### SCRUM-20 · US05 — Modifier une leçon (titre, contenu, médias)

- **État** : Implémentée (commit d6fa91f) : titre, HTML assaini et nouveaux médias, administrateur seulement. Le formulaire de cours (titre, catégorie, description) est un complément hors US05. Audit DevSecOps du 15/12 (hors Jira) : la limite de taille est posée avant la lecture du formulaire et le texte de la leçon peut atteindre 1 Mo
- **Routes** : /admin/cours/<id>/modifier (POST), /admin/lecons/<id>/modifier (GET, POST), /admin/lecons/<id>/apercu (GET)
- **Identifiants** : SCRUM-20 ↔ US05 (Jira, 29/11)
- **Sources** : doc technique §6.4 ; services/lesson_edit.py ; services/administration.py (update_course_details) ; routes/admin.py

### SCRUM-21 · US08 — Définir le seuil de réussite

- **État** : Seuil validé (0 à 100, 70 par défaut), enregistré, comparé au score en SQL, figé à la soumission et affiché à l'élève avant le QCM. Écart Jira : seuil réglable seulement dans le JSON d'import, aucun écran pour le modifier (requête qcm/update_quiz_pass_threshold jamais appelée)
- **Routes** : /admin/qcm/import (POST) ; /qcm/<id>, /qcm/tentatives/<id>
- **Identifiants** : SCRUM-21 ↔ US08 (Jira, 29/11)
- **Sources** : services/quiz_import.py (_pass_threshold) ; qcm/update_attempt_submission ; templates qcm.html, qcm_resultat.html

### SCRUM-22 · US09 — Consulter sa progression

- **État** : Avancement enregistré (leçons terminées, tentatives) et recalculé par la vue student_course_progress ; affiché par cours, étapes faites et restantes
- **Routes** : /progression, /mes-cours, /cours/<id>, /tableau-de-bord
- **Identifiants** : SCRUM-22 ↔ US09 (Jira, 29/11)
- **Sources** : vues student_course_steps, student_course_progress ; routes/student.py ; services/lesson_reading.py

### SCRUM-23 · US10 — Gérer une étape échouée (nouvelle tentative, rattrapage, bonus)

- **État** : Statut Échoué conservé, nouvelle tentative si repassable, blocage sinon, leçon de rattrapage après le QCM final (PR #26). Écart Jira : aucun message explicatif après un échec ; révision seulement pour le QCM final
- **Routes** : /admin/cours/import, /professeur/cours/import ; /cours/<id>, /lecons/<id>
- **Identifiants** : SCRUM-23 ↔ US10 « Gérer une étape échouée » (Jira, 29/11)
- **Sources** : doc technique §6.2, §6.3, §6.6 ; services/course_import.py ; course_html.py ; vue student_special_lessons

### SCRUM-24 · US16 — Tableau de bord administrateur

- **État** : Statistiques utilisateurs, groupes, cours, QCM et tickets, graphiques et listes récentes, toutes lues en base (8 requêtes) ; réservé à l'administrateur
- **Routes** : /admin/tableau-de-bord
- **Identifiants** : SCRUM-24 ↔ US16 (Jira, 29/11) ; graphiques et statistiques : SCRUM-64, 65, 66, 67
- **Sources** : routes/admin.py (admin_dashboard) ; queries/dashboard/*.sql ; templates/admin/dashboard.html

### SCRUM-25 · US17 — Tableau de bord étudiant

- **État** : Cours accessibles, progression, prochaine étape, activité récente avec les scores, accès rapides, données de l'élève connecté seulement. Défaut P1 : la carte « Continue sur ta lancée » peut mêler deux cours
- **Routes** : /tableau-de-bord
- **Identifiants** : SCRUM-25 ↔ US17 (Jira, 29/11) ; interface : SCRUM-49
- **Sources** : routes/student.py (_get_student_dashboard_data) ; queries/dashboard/*_by_student.sql ; templates/tableau_de_bord.html

### SCRUM-26 · US19 — Reprendre un cours

- **État** : La reprise ouvre la prochaine étape à faire, recalculée depuis la progression enregistrée : elle survit à la déconnexion et respecte les accès. Écart Jira : la dernière étape consultée n'est pas enregistrée (ouvrir une leçon sans la terminer n'est pas mémorisé)
- **Routes** : /tableau-de-bord, /mes-cours (boutons « Commencer le cours », « Reprendre la leçon », « Passer le QCM »)
- **Identifiants** : SCRUM-26 ↔ US19 (Jira, 29/11)
- **Sources** : queries/dashboard/list_next_steps_by_student.sql ; routes/student.py (_get_course_resume_target)

### SCRUM-27 · US24 — Activer un compte importé

- **État** : Compte créé par CSV avec un rôle imposé et un mot de passe temporaire, activé au choix du premier mot de passe. Écart : une page publique /inscription (provisoire, répond 501) existe encore, avec un lien « Créer un compte » sur la connexion
- **Routes** : /admin/utilisateurs/import ; /login ; /premier-mot-de-passe ; /inscription (provisoire)
- **Identifiants** : SCRUM-27 ↔ US24 (Jira, 29/11 : « Revue en cours », fusion possible avec SCRUM-9 et SCRUM-12)
- **Sources** : services/user_import.py ; routes/auth.py (first_password, show_registration_form) ; templates/login.html

### SCRUM-28 · US25 — Créer et consulter ses tickets

- **État** : Implémentée (SCRUM-37, SCRUM-38 : page commune routes/support_page.py)
- **Routes** : /assistance, /assistance/<id> ; /professeur/assistance, /professeur/assistance/<id>
- **Identifiants** : SCRUM-28 ↔ US25 (Jira, 29/11)
- **Sources** : routes/support_page.py ; services/support_tickets.py ; requêtes tickets/…_and_user

### SCRUM-29 · US26 — Répondre aux tickets

- **État** : Implémentée (SCRUM-36)
- **Routes** : /admin/tickets, /admin/tickets/<id>, POST /admin/tickets/<id>/repondre
- **Identifiants** : SCRUM-29 ↔ US26 (Jira, 29/11)
- **Sources** : routes/admin.py ; services/administration.py (reply_to_ticket)

### SCRUM-30 · US27 — Résoudre, archiver et restaurer un ticket

- **État** : Résolution et archivage implémentés ; restauration ajoutée au lot 2 (option B, décision provisoire du 29/11) ; aucune suppression
- **Routes** : /admin/tickets/<id>/resoudre, /archiver, /restaurer (POST) ; /admin/tickets?status=…
- **Identifiants** : SCRUM-30 ↔ US27 (Jira, 29/11)
- **Sources** : ai.yaml (ticket_retention_policy) ; doc technique §6.1, §6.4 ; services/administration.py (archive_ticket, restore_ticket)

### SCRUM-31 · US07 — Programmer la disponibilité (réalisé : ouverture d'un cours par groupe)

- **État** : Jira demande la disponibilité d'une leçon ; le code programme l'ouverture d'un cours entier, par groupe (date et heure, contrôle avant accès, état affiché à l'admin). Aucune date par leçon
- **Routes** : /admin/groupes/associer-cours, /admin/groupes/horaire-cours (POST) ; flask announce-openings
- **Identifiants** : SCRUM-31 ↔ US07 « Programmer la disponibilité d'une leçon » (Jira, 29/11)
- **Sources** : doc technique §6.3, §6.8 ; services/administration.py ; backend/opening_dates.py

### SCRUM-32 · US14 — Retour valorisant après un test réussi

- **État** : Message « Bravo, vous avez réussi ce test ! » affiché avec le score, le seuil, le statut et la correction (commit f375db3)
- **Routes** : /qcm/tentatives/<id>
- **Identifiants** : SCRUM-32 ↔ US14 (Jira, 29/11)
- **Sources** : templates/qcm_resultat.html ; routes/student.py (show_quiz_result)

### SCRUM-33 · US15 — Publier un cours et notifier les élèves (notifications internes)

- **État** : Brouillon puis publication, notification new_course aux seuls groupes ouverts, sans doublon : conforme à US15. Envoi Teams désactivé (29/11) ; type quiz_passed jamais créé
- **Routes** : /notifications (GET) ; /notifications/<id>/lue (POST) ; flask deliver-notifications, announce-openings
- **Identifiants** : SCRUM-33 ↔ US15 « Notifier la publication d'un cours » (Jira, 29/11) ; inclut la publication (ancien fichier SCRUM-XX_US15)
- **Sources** : doc technique §6.6, §6.8 ; services/administration.py ; services/quiz_import.py ; services/certificates.py ; services/notification_delivery.py ; routes/student.py

### SCRUM-34 · US20 — Obtenir et télécharger un certificat PDF

- **État** : Implémentée au lot 2 (PR #29, A03) : éligibilité = 100 % et QCM final réussi (règle à confirmer par l'équipe pour un cours qui finit par une leçon)
- **Routes** : /certificats, /progression (GET) ; /certificats/<id>/telecharger (GET) ; /admin/certificats/<id>/telecharger (GET)
- **Identifiants** : SCRUM-34 ↔ US20 (Jira, 29/11)
- **Sources** : doc technique §2.2, §6.3 ; services/certificates.py ; certificate_pdf.py ; routes/certificate_download.py ; queries/certificates

### SCRUM-35 · US21 — Ajouter un mode sombre

- **État** : Bouton « Mode sombre » dans les trois espaces, choix gardé dans le navigateur (localStorage). Écarts : les contrôles natifs restent clairs (boutons radio du QCM peu lisibles, P1), choix non lié au compte, pages publiques non concernées
- **Routes** : Toutes les pages privées (bouton de la barre latérale)
- **Identifiants** : SCRUM-35 ↔ US21 (Jira, 29/11)
- **Sources** : templates/base.html ; static/js/theme.js ; static/css/ui.css (règle color-scheme) ; audit UI/UX

### SCRUM-36 · ROLE-01 — Définir les permissions de l'administrateur

- **État** : Implémentée (PR #17) : CSRF sur toutes les mutations, messages par flash, attribution des groupes des professeurs
- **Routes** : Routes /admin/… (matrice : doc technique §6.4)
- **Identifiants** : « ROLE-01 — Définir les permissions de l'administrateur » (historique) ; story de permissions, pas une US numérotée
- **Sources** : doc technique §2.2, §6.4, §6.7 ; routes/admin.py ; services/administration.py ; security.py (csrf_protected)

### SCRUM-37 · ROLE-02 — Définir et tester les permissions du professeur

- **État** : Implémentée (PR #18) ; pages professeur sur les données de ses seuls groupes, import de cours en brouillon, tickets
- **Routes** : /professeur/… (tableau de bord, groupes, étudiants, cours, résultats, cours/import, assistance)
- **Identifiants** : « ROLE-02 — Définir et tester les permissions du professeur » (historique) ; story de permissions, pas une US numérotée
- **Sources** : doc technique §2.2, §5.4, §6.4 ; routes/teacher.py ; services/teacher_space.py ; routes/course_import_page.py

### SCRUM-38 · ROLE-03 — Définir et tester les permissions de l'étudiant

- **État** : Implémentée (PR #19) : contrôles dans le SQL ; l'assistance est détaillée dans SCRUM-28
- **Routes** : Routes de l'espace élève ; /assistance (GET, POST) ; /assistance/<id> (GET)
- **Identifiants** : « ROLE-03 — Définir et tester les permissions de l'étudiant » (historique) ; story de permissions, pas une US numérotée
- **Sources** : doc technique §2.2, §5.2, §6.4 ; routes/student.py ; routes/support_page.py ; services/support_tickets.py

### SCRUM-39 · ROLE-04 — Mettre en place le contrôle des accès

- **État** : Implémentée (PR #11) ; balayage E2E de 616 requêtes sans erreur (audit du 29/11) ; audit DevSecOps du 15/12 (hors Jira) : aucune faille d'autorisation trouvée, en-têtes et cache des pages privées ajoutés
- **Routes** : Toutes les routes : before_request (classement) puis @role_required
- **Identifiants** : « SCRUM-39 — ROLE-04 — Mettre en place le contrôle des accès » (prompt du ticket) ; story de permissions, pas une US numérotée
- **Sources** : doc technique §2.2, §6.4, §6.7, §9 ; backend/security.py ; services/users.py (find_session_user) ; tests/backend/routes/test_routes.py (ACCESS_RULES) ; tests/backend/routes/test_access_boundaries.py

### HORS-JIRA · SANS-US — Dupliquer un cours ou une leçon

- **État** : Implémentée (commit 5252b8e, copie de leçon sécurisée par l'audit du 29/11, A01) ; aucune User Story Jira ne la décrit
- **Routes** : /admin/cours/<id>/dupliquer (POST), /admin/lecons/<id>/dupliquer (POST)
- **Identifiants** : Hors Jira : fonctionnalité réelle sans ticket (aucun identifiant inventé)
- **Sources** : doc technique §2.2 (A01), §6.4 ; services/course_duplication.py ; routes/admin.py
