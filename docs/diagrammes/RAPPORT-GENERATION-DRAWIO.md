# Rapport de génération des diagrammes draw.io — EpiDev

**Mise à jour** : 29/11/2026, après la synthèse des tickets Jira (projet EPIDEV, clé SCRUM) · **Branche** : `docs/user-story-diagrams-ridwan`, créée depuis `origin/docs/user-story-diagrams` (`9813537`, à jour avec `develop` à `709cf3d`) · Reprise du travail d'Adrien.

## 1. Résultat

| | Avant la reprise | Après la 1re passe (sans Jira) | Après la mise en correspondance Jira |
|---|---|---|---|
| Fichiers de User Stories | 20 | 22 | **31** (30 stories Jira + 1 hors Jira) |
| Diagramme global | stub vide (1 bloc) | 2 pages | 2 pages, identifiants US de Jira |
| Pages au total | 41 + 1 | 46 | **56** |
| Défauts de mise en page (moteur draw.io) | non mesuré | 0 | **0** (0 croisement) |
| Index `user-stories/README.md` | absent (stub) | créé | correspondances Jira, conformité, écarts |

Toutes les User Stories et stories de permissions de Jira, de SCRUM-9 à SCRUM-39, ont désormais leur fichier. Les tâches techniques (SCRUM-40 à SCRUM-67) sont rattachées à la page d'architecture, à un diagramme existant ou à l'audit UI/UX (tableau dans l'index).

## 2. État trouvé à la reprise

- Les fichiers étaient commités sur `origin/docs/user-story-diagrams` : 20 diagrammes, le global, le générateur, `manifest.json`, `verification.html` et `global_view.py.new`.
- `global_view.py` et `readme.py` étaient des stubs : le global ne contenait qu'un bloc et l'index n'existait pas. La vraie vue globale était dans `global_view.py.new`, jamais branchée.
- Le générateur est déterministe : relancé sans changement, il reproduit les fichiers commités à l'octet près.
- Une sauvegarde de `docs/diagrammes/` d'origine a été faite hors du dépôt avant toute modification.

## 3. Correspondances Jira corrigées

| Ancien fichier | Nouveau fichier | Motif |
|---|---|---|
| `SCRUM-15_USXX_…` | `SCRUM-15_US11_lecture-validation-lecons` | US11 « Consulter une leçon » |
| `SCRUM-17_USXX_…` | `SCRUM-17_US13_notes-resultats-admin` | US13 |
| `SCRUM-18_USXX_…` | `SCRUM-18_US18_reinitialisation-mot-de-passe` | US18 (ticket « À faire ») |
| `SCRUM-23_USXX_lecons-rattrapage-bonus` | `SCRUM-23_US10_etape-echouee-rattrapage-bonus` | US10 « Gérer une étape échouée » : page « Étape échouée » ajoutée |
| `SCRUM-31_USXX_…` | `SCRUM-31_US07_ouverture-cours-par-groupe` | US07 |
| `SCRUM-33_USXX_notifications` + `SCRUM-XX_US15_publication-cours` | `SCRUM-33_US15_publication-notifications` (3 pages) | **Doublon** : US15 = SCRUM-33 ; publication et notifications deviennent deux sous-flux d'un même fichier |
| `SCRUM-34_USXX_…` | `SCRUM-34_US20_certificats-pdf` | US20 |
| `SCRUM-XX_US23_…` | `SCRUM-19_US23_connexion-deconnexion` | SCRUM-19 |
| `SCRUM-XX_US27_archivage-restauration-tickets` | `SCRUM-30_US27_resolution-archivage-tickets` (2 pages) | SCRUM-30 ; la résolution, auparavant dans ROLE-01, y rejoint l'archivage et la restauration |
| `SCRUM-XX_USXX_modification-cours-lecons` (1re passe) | `SCRUM-20_US05_modifier-lecon` | US05 |
| `SCRUM-XX_USXX_duplication-cours-lecons` (1re passe) | `HORS-JIRA_SANS-US_duplication-cours-lecons` | Aucun ticket : **pas d'identifiant inventé** |

**Pages déplacées pour éviter les doublons** :
- « Créer un ticket et lire les réponses » quitte ROLE-03 (SCRUM-38) pour **SCRUM-28 · US25** ;
- « Répondre à un ticket » quitte ROLE-01 (SCRUM-36) pour **SCRUM-29 · US26**, la résolution allant dans SCRUM-30.

Les fichiers ROLE gardent un renvoi vers ces stories.

**Diagrammes créés** à partir du code réel : SCRUM-21 (US08), SCRUM-22 (US09), SCRUM-24 (US16), SCRUM-25 (US17), SCRUM-26 (US19), SCRUM-27 (US24), SCRUM-28 (US25), SCRUM-29 (US26), SCRUM-32 (US14), SCRUM-35 (US21).

## 4. Jira, code et diagramme, story par story

Décision : **C** conserver · **M** modifier · **A** ajouter · **É** écart signalé dans le diagramme et l'index.

| Ticket | Exigence Jira (synthèse) | Code réel | Écart | Décision |
|---|---|---|---|---|
| SCRUM-9 · US01 | Import CSV validé, doublons, bilan, 1re connexion | Conforme (`user_import.py`) | — (lien d'inscription : voir US24) | C |
| SCRUM-10 · US02 | Groupes, accès, attribution des professeurs | Conforme (changer de groupe, retirer un cours, supprimer un groupe vide) | — | C |
| SCRUM-12 · US03 | Premier mot de passe confirmé, hash, pages bloquées | Conforme | — | C |
| SCRUM-13 · US04 | Import HTML et médias séparés, nettoyage, brouillon | Conforme | — | C |
| SCRUM-14 · US06 | Import QCM validé, rattaché, utilisable | Conforme ; refus si le cours est commencé | — | C |
| SCRUM-15 · US11 | Cours accessibles, leçons, médias, refus par URL | Conforme (404) | — | M (identifiant) |
| SCRUM-16 · US12 | Questions, réponses, score, tentative, résultat | Conforme | — | C |
| SCRUM-17 · US13 | Notes, élèves, QCM, **dates**, recherche, filtres | Statut et meilleur score par QCM, recherche, filtre | Date non affichée ; compteurs non affichés | M + É |
| SCRUM-18 · US18 | Lien par jeton à usage unique et expiration | **Non réalisé** ; repli : réinitialisation par l'admin | Story non réalisée | M + É |
| SCRUM-19 · US23 | Connexion des 3 rôles, sessions, protection, déconnexion | Conforme (+ limitation des essais) | — | M (identifiant) |
| SCRUM-20 · US05 | Modifier titre, contenu, médias d'une leçon | Conforme (admin seulement) | — | M (identifiant) |
| SCRUM-21 · US08 | Seuil configurable, validé, affiché, comparé | Seuil dans le JSON d'import, affiché avant le QCM, figé à la soumission | **Aucun écran pour le modifier** | A + É |
| SCRUM-22 · US09 | Avancement par cours, étapes faites et restantes | Conforme (vues de progression) | — | A |
| SCRUM-23 · US10 | Étape échouée : statut, message, règles, progression | Statut conservé, nouvelle tentative ou blocage, rattrapage du QCM final | **Pas de message explicatif** ; révision seulement pour le QCM final | M + É |
| SCRUM-24 · US16 | Statistiques, résultats, activité, accès admin | Conforme ; 8 requêtes, aucune donnée statique | — | A |
| SCRUM-25 · US17 | Cours, progression, résultats, accès rapides | Conforme, mais carte de reprise défectueuse | **Défaut P1** (deux cours mêlés) | A + É |
| SCRUM-26 · US19 | Dernière étape consultée sauvegardée, reprise | Prochaine étape **calculée** depuis la progression | Dernière étape consultée non mémorisée | A + É |
| SCRUM-27 · US24 | Activation d'un compte CSV, pas d'inscription publique | CSV + premier mot de passe | `/inscription` publique (501) et lien « Créer un compte » | A + É |
| SCRUM-28 · US25 | Créer et consulter ses tickets | Conforme | — | A (page déplacée) |
| SCRUM-29 · US26 | Seul l'admin répond, auteur enregistré | Conforme | — | A (page déplacée) |
| SCRUM-30 · US27 | Résoudre, archiver ou supprimer, admin seulement | Résoudre puis archiver, restauration ; aucune suppression | Restauration : décision provisoire | M |
| SCRUM-31 · US07 | Disponibilité **d'une leçon** à date et heure | Ouverture d'un **cours entier, par groupe** | **Granularité différente** | M + É |
| SCRUM-32 · US14 | Message positif après réussite, sans masquer le résultat | Conforme | — | A |
| SCRUM-33 · US15 | Brouillon, publication, notification sans doublon | Conforme ; Teams désactivé (non représenté comme actif) | — | M (fusion) |
| SCRUM-34 · US20 | Certificat aux éligibles, PDF exact | 100 % et QCM final réussi | Règle d'un cours qui finit par une leçon à confirmer | M (identifiant) |
| SCRUM-35 · US21 | Mode sombre cohérent, lisible, contrastes, formulaires | Bouton dans les 3 espaces, choix gardé par navigateur | **Contrôles natifs restés clairs** (radio du QCM) | A + É |
| SCRUM-36 à 39 · ROLE-01 à 04 | Permissions côté serveur | Conforme (balayage E2E du 29/11) | — | M (pages tickets déplacées) |
| Hors Jira | — | Dupliquer un cours ou une leçon | Fonctionnalité sans ticket | M (nom) |

**SCRUM-61 à 63** (parcours unique et ordonné) : vérifiés dans le code. `course_steps` est la seule source d'ordre, leçons et QCM y sont mêlés, et les statuts Validée / En cours / Verrouillée sont calculés par la vue `student_course_steps`. Représenté dans SCRUM-15 (page 3) et SCRUM-14 (page 3).

**SCRUM-64 à 67** (graphiques et statistiques) : les graphiques et indicateurs du tableau de bord admin viennent de requêtes SQL (`dashboard/get_admin_quiz_outcomes`, `list_admin_quiz_score_bands`, `get_admin_dashboard_statistics`…), sans donnée statique.

## 5. Vérification graphique

Les 56 pages ont été rendues avec le moteur officiel de draw.io (`generator/verification.html`, piloté par Chrome) et contrôlées sur : texte tronqué, blocs superposés, flèches non reliées, obliques, superposées ou traversant un bloc, libellés posés sur une forme ou une flèche. **Résultat : 0 défaut, 0 croisement.**

- Le XML est valide, avec des identifiants uniques et des flèches reliées (contrôle intégré à `generate.py`).
- Chaque fichier s'ouvre et se modifie dans diagrams.net : formes standard, aucune image figée.
- Charte commune (`drawio_builder.py`) : couloirs acteur / serveur / données, mêmes formes et couleurs, légende et encadré « À retenir » sur chaque page.
- Relecture visuelle des rendus pour la logique des branches. Une erreur a été corrigée dans la page « Étape échouée » : le rattrapage se débloque aussi pour un QCM final non repassable.

## 6. Points à arbitrer par l'équipe

- **SCRUM-31** : programmer par leçon (exigence Jira) ou accepter l'ouverture par cours et par groupe (réalisé) ?
- **SCRUM-27** : fusionner avec SCRUM-9 et SCRUM-12 ? Retirer `/inscription` et le lien « Créer un compte » ?
- **SCRUM-18** : non réalisée ; le repli par l'administrateur ne la clôt pas.
- **SCRUM-21, 23, 26, 35** : compléter l'implémentation (écran du seuil, message d'échec, mémorisation de la dernière étape, contrôles natifs en sombre) ou ajuster les critères.
- **Duplication de cours et de leçon** : créer un ticket Jira pour cette fonctionnalité existante ?
- **SCRUM-34** : délivrer un certificat pour un cours qui se termine par une leçon ?

## 7. Régénérer et vérifier

Depuis `docs/diagrammes/generator/` : `python generate.py` réécrit les diagrammes, le manifeste et l'index (ne pas modifier les `.drawio` à la main). Vérification visuelle : servir `docs/diagrammes/` en HTTP, ouvrir `generator/verification.html` et lancer `epidevCheckAll()`. Le script `audit-ui-ux-final/outils/check_diagrams.py` l'automatise avec Playwright.

## 8. Complément du 15/12/2026 (démarche DevSecOps, hors Jira)

Le générateur a été relancé après modification de ses sources (`stories_accounts.py`, `stories_access.py`, `stories_content.py`, `global_view.py`) ; seuls cinq fichiers changent (quatre diagrammes et l'index), tous les autres sont reproduits à l'octet près :

| Fichier | Changement |
|---|---|
| `SCRUM-19_US23_connexion-deconnexion` | session de 12 h sans e-mail ni nom de famille dans le cookie, corps de requête limité à 128 Kio (413), limite connue de la déconnexion |
| `SCRUM-39_ROLE-04_controle-acces` | étape « Réponse » (`Cache-Control: no-store` sur une page privée, `nosniff`, `Referrer-Policy`, cadre interdit), notes sur les frontières entre comptes et sur la limite de taille |
| `SCRUM-20_US05_modifier-lecon` | limite de taille posée avant la lecture du formulaire, texte de la leçon jusqu'à 1 Mo |
| `parcours-global-epidev` (page 2) | commande `create-student`, taille des requêtes dans `security.py`, conteneur non root, contrôles de CI |
| `user-stories/README.md` | index régénéré |

Ces changements viennent de l'audit du 15/12 (`docs/documentation-technique.md`, §9), qui n'a pas de ticket Jira : aucun identifiant n'est inventé. Les autres diagrammes ne décrivent pas de comportement modifié par l'audit. La vérification graphique du §5 (moteur de disposition de draw.io) n'a pas été rejouée : le générateur a seulement validé la structure (identifiants uniques, flèches reliées) et la disposition de ses propres pages.


## 9. Complément du 16/12/2026 (passe de design, hors Jira)

Le générateur a été relancé après modification de `stories_jira.py` et `stories_learning.py` : les boutons de reprise s'appellent désormais « Commencer le cours », « Reprendre la leçon » et « Passer le QCM » (au lieu de « Consulter la leçon » et « Reprendre le cours »), et le sommaire d'une leçon signale la prochaine étape. Trois diagrammes et l'index changent ; tous les autres sont reproduits à l'octet près.

| Fichier | Changement |
|---|---|
| `SCRUM-25_US17_tableau-de-bord-etudiant` | libellés des boutons de la carte de reprise |
| `SCRUM-26_US19_reprendre-cours` | libellés des boutons de reprise de « Mes cours » et du tableau de bord |
| `SCRUM-15_US11_lecture-validation-lecons` | sommaire de la leçon avec sa prochaine étape signalée |
| `user-stories/README.md` | index régénéré |

Comme au §8, la vérification graphique du §5 n'a pas été rejouée : le générateur a seulement validé la structure de ses diagrammes.
