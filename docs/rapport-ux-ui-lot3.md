# Rapport UX/UI et responsive — lot 3

<!-- Lot 3 du 29/11/2026 (branche `fix/audit-ux-ui`, basée sur `develop` à `956191e`, lots 1 et 2 inclus) : débordements mobiles, ergonomie, design, accessibilité, tests. -->

- **Périmètre** : gabarits Jinja2, CSS, JavaScript vanilla, documentation et tests. **Aucune route, aucun service, aucune requête SQL, aucune règle d'accès ni règle métier n'a été modifié** (`src/backend`, `src/common` et `queries` sont intacts).
- **Base** : le lot a été réalisé sur `develop` à `c0cc73b`, puis **rejoué sur `956191e`** après la fusion des lots 1 et 2 (voir §0 et §12).
- **Captures** : les planches avant/après et les séries de captures ne sont pas versionnées (poids) ; les mesures sont reproductibles par la méthode du §14.
- **Références** : les codes « A02 », « A04 »… renvoient aux constats de l'audit global du 29/11.

## 0. Intégration avec `develop`

| Contrôle | Résultat |
|---|---|
| Base finale | `develop` à `956191e` (PR #29, lot 2 `8661db8`, et PR #28, lot 1 `ab37cfb`) |
| Réapplication du lot sur cette base | **un seul conflit textuel**, `admin/gestion_cours.html`, résolu à la main (règle du lot 1 conservée, voir §12) ; les autres fichiers communs ont fusionné sans conflit |
| Contributions présentes | SCRUM-15 (`lecon.html`, `cours.html`, `lecon.js`, `test_lesson_reading.py`), travaux de Louann et Ridwan, lot 1 (intégrité et confidentialité) et lot 2 (certificats PDF, réinitialisation de mot de passe, restauration de tickets) |
| Données de test | base SQLite et médias temporaires, comptes fictifs `@epidev.test`, hors dépôt ; les bases réelles ne sont pas utilisées |

## 1. Les 20 débordements initiaux (390 px) et leur correction

Mesure réelle dans le DOM : `scrollWidth − clientWidth` de `<html>`, base fictive identique avant et après. Les 20 écrans de l'audit sont reproduits (les valeurs diffèrent un peu : la base de test contient des contenus plus longs). Trois écrans supplémentaires débordaient aussi (marqués **+**).

| # | Écran | Avant 390 px | Après | Avant 768 px | Après |
|---|---|---|---|---|---|
| 1 | Élève — Tableau de bord | 442 | **0** | 64 | **0** |
| 2 | Élève — Certificats | 482 | **0** | 104 | **0** |
| 3 | Élève — Progression | 173 | **0** | 0 | 0 |
| 4 | Élève — Notifications | 106 | **0** | 0 | 0 |
| 5 | Élève — Assistance | 83 | **0** | 0 | 0 |
| 6 | Élève — Mes cours | 90 | **0** | 33 | **0** |
| 7 | Élève — Résultat du QCM | 279 | **0** | 0 | 0 |
| 8 | Professeur — Import de cours | 299 | **0** | 0 | 0 |
| 9 | Admin — Import de cours | 299 | **0** | 0 | 0 |
| 10 | Admin — Modifier une leçon | 239 | **0** | 0 | 0 |
| 11 | Admin — Tickets | 126 | **0** | 18 | **0** |
| 12 | Admin — Import QCM | 103 | **0** | 0 | 0 |
| 13 | Admin — Leçons & QCM | 97 | **0** | 0 | 0 |
| 14 | Admin — Aperçu d'un cours | 1051 | **0** | 688 | **0** |
| 15 | Admin — Vue d'ensemble | 118 | **0** | 0 | 0 |
| 16 | Admin — Détail d'un ticket | 82 | **0** | 0 | 0 |
| 17 | Admin — Notes | 70 | **0** | 0 | 0 |
| 18 | Admin — Import utilisateurs | 36 | **0** | 0 | 0 |
| 19 | Admin — Utilisateurs | 36 | **0** | 0 | 0 |
| 20 | Admin — Cours & groupes | 17 | **0** | 0 | 0 |
| **+** | Élève — QCM (présentation) | 209 | **0** | 0 | 0 |
| **+** | Élève — Détail d'un ticket | 60 | **0** | 0 | 0 |
| **+** | Admin — Aperçu d'un QCM | 298 | **0** | 0 | 0 |

**Résultat global** (36 écrans × 6 configurations, 216 mesures avant et 216 après) :

| Taille | Thème | Avec débordement avant | Après | Pire avant → après |
|---|---|---|---|---|
| 390 × 844 | clair | 23 / 36 | **0 / 36** | 1051 → 0 px |
| 390 × 844 | sombre | 23 / 36 | **0 / 36** | 1051 → 0 px |
| 768 × 1024 | clair | 5 / 36 | **0 / 36** | 688 → 0 px |
| 1366 × 768 | clair | 1 / 36 | **0 / 36** | 90 → 0 px |
| 1440 × 900 | clair | 1 / 36 | **0 / 36** | 16 → 0 px |
| 1440 × 900 | sombre | 1 / 36 | **0 / 36** | 16 → 0 px |

Contrôles supplémentaires après : **0 / 36** écrans avec défilement horizontal à **320 × 640** (reflow, WCAG 1.4.10) et à **640 × 400** (équivalent d'un zoom de 200 % sur un écran de 1280 px).

**Cause racine, corrigée une seule fois** : sur mobile, la barre latérale gardait ses 250 px fixes et écrasait le contenu dans environ 140 px (les trois espaces, avec trois tentatives de correction différentes et incomplètes). Elle devient une barre supérieure avec un bouton « Menu » (voir §4). Aucun `overflow-x: hidden` n'a été ajouté pour masquer un contenu : les tableaux défilent dans leur cadre, les blocs de code dans leur bloc, le reste passe à la ligne. Les causes locales (grille `auto` sans `minmax(0, 1fr)`, élément « lecteur d'écran » positionné hors cadre, textes sans césure) sont corrigées dans les feuilles concernées.

## 2. Méthode

- **Mesures automatisées** : Playwright 1.45 (Chromium sans interface) sur la base fictive : 36 écrans (5 publics, 11 élève, 7 professeur, 13 administrateur) × 4 tailles (1440×900, 1366×768, 768×1024, 390×844) en clair, + 1440 et 390 en sombre. Débordement mesuré dans le DOM, éléments fautifs listés, erreurs de console et réponses HTTP relevées.
- **Navigateur intégré de VS Code** : vérification visuelle et fonctionnelle du menu mobile (ouverture, fermeture, Échap, retour du focus, navigation, lien d'évitement au clavier).
- **Accessibilité** : axe-core 4.9.1 (règles WCAG 2.0 A/AA, 2.1 AA, 2.2 AA et bonnes pratiques) sur 35 écrans × 4 configurations ; contrôle clavier (14 tabulations par écran), zones tactiles et reflow mesurés.
- **Parcours E2E** : script Playwright sur une base neuve, en bureau et en mobile.

## 3. Problèmes UX et UI identifiés

| # | Constat | Gravité |
|---|---|---|
| U1 | **Mobile inutilisable** : barre latérale de 250 px fixe, contenu écrasé, aucun menu repliable | Majeure |
| U2 | Sur les sous-pages admin (import utilisateurs, import cours, import QCM, aperçus, modification), **aucune entrée du menu n'était active** : l'utilisateur ne sait pas où il est. Idem pour les QCM, résultats et tickets de l'élève et les sous-pages du professeur | Majeure |
| U3 | **Quatre pages admin hors du gabarit commun** (import cours, aperçu cours, modifier leçon, import utilisateurs) : ni pied de page, ni bouton « Mode sombre » fonctionnel (script absent), typographie brute (titres énormes, listes sans puces, boutons sans style, messages sans classe) | Majeure |
| U4 | **Boutons d'action invisibles** : le lien « Consulter la prochaine leçon » des cartes du tableau de bord élève était blanc sur fond blanc | Majeure |
| U5 | **En-têtes de colonnes masqués** dans les tableaux de gestion (`thead { display: none }`) : « Liste des cours » affichait « 2 0 2 » sans libellés | Majeure |
| U6 | Contrôles inertes : boutons « avatar » sans action, double recherche sur « Mes cours » (l'une dans l'en-tête, l'autre dans la barre d'outils), ancres de « Leçons & QCM » menant à des textes « sera disponible ici » | Moyenne |
| U7 | Titres dupliqués sur les pages « Notes et résultats » (administrateur et professeur) ; ordre des titres invalide (h1 puis h3) | Moyenne |
| U8 | Confirmations pauvres : suppression d'un groupe qui annonce « comptes conservés » sans dire que les élèves perdent leurs cours (audit A02), aucune confirmation avant de publier (notifie les élèves), de dupliquer, de retirer un cours ou un professeur d'un groupe | Moyenne |
| U9 | **Contraste insuffisant** : 550 nœuds hors AA sur 35 écrans (gris `#718198` à 3,7:1, bleu de marque `#087ff5` à 3,5–3,9:1, pastilles vert/orange/rouge, texte blanc sur bleu) | Majeure |
| U10 | Focus : `outline: none` sur plusieurs champs, pas de lien d'évitement ; zones tactiles de 14 à 20 px (liens du pied de page, fils d'Ariane, titres de cours), badges à 9–11 px | Moyenne |
| U11 | Icônes hétérogènes : glyphes Unicode (▥ ▤ ◷ ♧), emoji 🔔, glyphe ♧ (assistance) sur la carte de certificat verrouillé (A24) | Mineure |
| U12 | Mode sombre : pied de page resté blanc ; pages publiques à demi sombres ; pastilles claires illisibles sur fond sombre | Moyenne |
| U13 | Gestionnaires en ligne (`onsubmit`, `onchange`, `onclick`) : bloqués par une CSP stricte, déjà appliquée à deux pages, bientôt à toutes (lot 1) | Moyenne |
| U14 | `/favicon.ico` : 404 à chaque page (erreur de console) | Cosmétique |

Parcours évalués (E2E ; nombre d'actions approximatif sur ordinateur, +1 clic « Menu » par navigation sur mobile) :

| Persona | Tâche | Actions | Point de friction restant |
|---|---|---|---|
| Admin | Importer des élèves | 4 (Utilisateurs, Importer un fichier CSV, choisir le fichier, Importer) | — |
| Admin | Créer un cours publié | ≈ 14 (import du cours, import du QCM, publication avec confirmation) : même nombre qu'avant, plus une confirmation | Trois pages, deux imports : un formulaire unique demanderait un changement backend |
| Admin | Traiter un ticket | ≈ 6 (Tickets, ouvrir, écrire, envoyer, résoudre, confirmer) | — |
| Professeur | Retrouver un groupe, consulter ses élèves | 2 (Mes groupes, Voir les élèves) | Pas de fiche individuelle (limite documentée) |
| Professeur | Accéder à un cours | 1 (Cours suivis) | — |
| Élève | Trouver sa prochaine leçon et la terminer | 2 (« Reprendre la leçon », « Terminer la leçon ») | — |
| Élève | Passer le QCM | ≈ 3 + 2 par question (Mes cours, QCM, Commencer, réponse et Suivant par question, Terminer, Soumettre) | — |
| Élève | Comprendre sa progression | 1 (Ma progression) | Statuts de fin de cours contradictoires (A04) : décision métier |
| Nouvel élève | Première connexion | 2 (connexion avec le mot de passe temporaire, choix du mot de passe) | — |

## 4. Améliorations UX réalisées

1. **Menu adaptatif** (≤ 1024 px) : la barre latérale devient une barre fixe en haut avec un bouton « Menu / Fermer » (`aria-expanded`, `aria-controls`), un panneau qui se superpose au contenu, fermeture par Échap (le focus revient au bouton), clic extérieur ou passage au bureau. Sans JavaScript, le menu reste déplié (`ui-nojs.css`). Trois espaces, un seul comportement.
2. **Entrée de menu active partout** : l'administrateur garde « Utilisateurs », « Cours & groupes » ou « Leçons & QCM » sur leurs sous-pages ; l'élève garde « Mes cours » sur les QCM et « Assistance » sur le détail d'un ticket ; le professeur garde « Cours suivis » sur l'import. `aria-current="page"` sur l'entrée courante.
3. **Lien « Aller au contenu »** (visible au focus) et zone principale ciblée.
4. **Quatre pages admin ramenées au gabarit commun** : pied de page, bouton « Mode sombre » fonctionnel (fichier `theme.js` pour les deux pages à CSP stricte), typographie, boutons, messages et formulaires (`.form-field`, `.management-button`, `.management-message`). « Règles de l'import » devient une carte à part ; lien de retour ajouté à l'import de cours.
5. **Tableaux** : en-têtes de colonnes visibles dans les tableaux de gestion ; défilement localisé avec ombres latérales qui annoncent les colonnes cachées ; cadre atteignable au clavier (`tabindex`, `aria-label`) uniquement s'il défile.
6. **Confirmations explicites** (attribut `data-confirm`, sans gestionnaire en ligne) : suppression d'un groupe (« N apprenant(s) et N cours y sont rattachés… perdront l'accès aux cours du groupe »), publication (« seront notifiés »), dépublication, duplication (cours et leçon), retrait d'un cours ou d'un professeur d'un groupe, résolution et archivage d'un ticket (existants, convertis).
7. **Pages simplifiées** : « Leçons & QCM » ne garde que deux cartes d'action qui mènent quelque part (Cours & groupes, Importer un QCM) ; plus de sections « sera disponible ici » ; « Mes cours » n'a plus qu'une recherche ; les avatars inertes deviennent de simples pastilles non focalisables ; titres dupliqués supprimés.
8. **Filtres** : « Mes cours » expose l'état de ses boutons (`aria-pressed`, groupe nommé, compteur annoncé) ; les filtres des tickets et des notes s'envoient par `data-autosubmit` (plus de `onchange`).
9. **Retour** : le lien « Retour à la page précédente » des pages d'information est un vrai lien (repli vers l'accueil quand il n'y a pas d'historique).
10. **Favicon** déclaré (plus de 404 à chaque page).

## 5. Changements graphiques

Sans refonte d'identité (même bleu de marque, même police à empattements, mêmes cartes) :

- **Socle `ui.css`**, chargé en dernier par `base.html` : variables d'espacement et de contraste, en-têtes qui passent à la ligne, titres `h1` à taille fluide (24 → 32 px) au lieu de 25 à 36 px selon la page, champs à 16 px sur mobile (pas de zoom à la saisie), zones tactiles de 44 px, badges relevés à 11 px.
- **Icônes SVG** cohérentes (`components/icons.html`) pour le menu des trois espaces, le thème et la déconnexion, les certificats (médaille, cadenas) ; plus d'emoji ni de glyphes disparates.
- **Contraste AA** : gris de texte `#55657d`, bleu de texte et de fond de bouton `#0a62c9` (le bleu `#087ff5` reste réservé aux décorations), pastilles vert, orange et rouge assombries ; corrections dédiées au mode sombre (liens `#7dbbff`, secondaires `#b6c2d4`).
- **Focus visible** uniforme (anneau de 3 px, blanc dans le menu) ; `prefers-reduced-motion` respecté.
- **Mode sombre** : pied de page sombre, bouton de lancement du cours lisible, pastilles lisibles ; les pages publiques (connexion…) restent claires (un seul thème).
- Pages de leçon et de QCM : table des matières et tableaux de leçon qui défilent sans écraser les colonnes ; correction du QCM sans débordement.

## 6. Pages et fichiers modifiés

**Nouveaux fichiers** : `static/css/ui.css`, `static/css/ui-nojs.css`, `static/js/navigation.js`, `static/js/theme.js`, `static/js/import_files.js`, `templates/components/icons.html`, `tests/backend/test_frontend.py`.

**Gabarits** : `base.html`, `components/sidebar.html`, `sidebar_admin.html`, `sidebar_professeur.html`, `tableau_de_bord.html`, `mes_cours.html`, `certificats.html`, `informations/layout.html`, `teacher/results.html`, `admin/` : `apercu_cours`, `import_cours`, `modifier_lecon`, `import_utilisateurs` (passés sur `base.html`), `lecons_qcm`, `gestion_cours`, `notes_resultats`, `tickets`, `ticket_detail`, `utilisateurs`, `mot_de_passe_reinitialise` (ces deux derniers : lot 2).

**CSS** : `tableau_de_bord.css`, `certificats.css`, `course_import.css`, `lecons_qcm.css`, `notes_resultats.css`, `quiz.css`, `cours.css`. **Documentation** : `README.md`, `ai.yaml`, `docs/documentation-technique.md` (décision « Interface adaptative », arborescence, tests). **Tests** : `tests/backend/routes/test_admin.py`, `tests/backend/routes/test_student.py`.

Toutes les pages sont concernées par le menu, le socle et les contrastes ; les pages dont le contenu a changé sont listées ci-dessus.

## 7. Captures avant / après

- Des planches avant/après (côte à côte, 20 écrans, mobile clair et sombre, bureau clair) et des séries complètes (216 captures avant, 380 après synchronisation : 38 écrans × 5 largeurs × 2 thèmes) ont été produites pendant l'audit. Elles ne sont **pas versionnées** (poids, et elles contiennent des données de démonstration) ; elles peuvent être fournies à la demande.
- Limite des images : les captures pleine page de Chromium sans interface sont fidèles ; les emoji (👋) y apparaissent comme un carré faute de police emoji sur la machine de test, ce qui n'est pas un défaut de l'interface.

## 8. Résultats des tests

| Contrôle | Résultat |
|---|---|
| **pytest complet, base de référence** (`develop` à `956191e`, lots 1 et 2, sans le lot 3) | **3407 passés** |
| **pytest complet, après le lot 3 rejoué sur `956191e`** | **3433 passés** (3407 + 26 nouveaux), 0 échec |
| Nouveaux tests | `tests/backend/test_frontend.py` (24) : menu adaptatif sur chaque espace (dont Ma progression et Utilisateurs), lien d'évitement, une seule entrée active, entrée active sur les sous-pages admin et sur la page « Mot de passe réinitialisé », script de navigation, cohérence `theme.js` / `base.html`, aucun gestionnaire en ligne dans les gabarits, confirmation de suppression de groupe qui reprend la règle du lot 1, confirmations du lot 2 (réinitialisation, restauration) **avec leur jeton CSRF conservé**, confirmation de publication, icônes décoratives, libellés des tableaux en fiches ; `test_admin.py` (2) : pas de script en ligne et chargement de `theme.js` sur l'aperçu d'un cours et la modification d'une leçon |
| Tests existants adaptés | `test_student.py` : 2 assertions sur le gabarit du menu (la déconnexion contient désormais une icône SVG, la cloche est une icône SVG et non l'emoji 🔔) ; le test de confirmation de suppression d'un groupe a été réécrit pour la règle du lot 1 (`test_group_deletion_confirmation_repeats_the_server_rule`) ; aucune autre modification, aucun test supprimé ni désactivé |
| **E2E du lot 3** (administrateur, professeur, élève, nouvel élève ; bureau et mobile) | **36 étapes, 0 échec, 0 erreur JavaScript, 0 réponse 5xx** (import CSV, import cours et QCM, publication avec confirmation, ticket traité, groupes, élèves, résultats, leçon, QCM, progression, notifications, mode sombre, première connexion) |
| **E2E des lots 1 et 2** (script dédié) | **24 étapes, 0 échec, 0 erreur JavaScript, 0 réponse 5xx** : permissions par rôle (403, 302, 200), accès aux certificats (propriétaire, autre élève, rôles), jeton CSRF absent ou faux refusé sans écriture, réinitialisation refusée aux non-administrateurs ; certificat délivré, détail (Échap), **téléchargement du PDF** (statut, type, contenu) depuis Mes certificats, Ma progression et le tableau de bord, notification ; réinitialisation d'un mot de passe (confirmation, page affichée une fois), **session révoquée**, ancien mot de passe refusé, temporaire accepté ; **restauration d'un ticket** archivé ; groupe avec élèves non supprimable, groupe vide supprimé ; import de QCM désactivé pour un cours commencé ; duplication de leçon refusée sur un cours publié |
| Jetons CSRF | 88 formulaires POST rendus sur 38 écrans : **tous** portent `csrf_token` (hors connexion, oubli, inscription), aucun gestionnaire `onsubmit`, `onclick` ou `onchange` en ligne |
| Erreurs JavaScript | 0 (hors la 404 volontaire de la page « introuvable »), 380 chargements d'écran + 10 de la page du mot de passe réinitialisé + 10 du bilan d'import |
| Erreurs 500 | 0 |
| Débordements | **0 / 38 écrans à 320, 390, 768, 1366 et 1440 px, en clair et en sombre** (380 mesures) ; 0 / 38 à 640×400 ; 0 / 10 pour la page « Mot de passe réinitialisé » et 0 / 10 pour le bilan d'import CSV |
| **axe-core** (WCAG 2.2 AA + bonnes pratiques) | Avant le lot : 550 nœuds de contraste, 2 régions défilantes non focalisables, 1 ordre de titres. **Après : 0 violation** sur 38 écrans × 10 configurations (5 largeurs, clair et sombre), plus la page « Mot de passe réinitialisé » et le bilan d'import CSV (5 largeurs × 2 thèmes chacun) |
| Contraste mesuré | tous les textes ≥ 4,5:1 (axe). La synchronisation a révélé des états que la base de test d'origine ne montrait pas (certificat obtenu, ticket résolu ou archivé, élève ayant terminé, bilan d'import) : leurs couleurs ont été ajoutées à la couche « Contrastes » de `ui.css` (`.certificate-download-button`, `.certificate-logo`, `.earned-badge`, `.earned-information p`, `.ticket-status.status-resolved`, `.resolved-notice`, `.students-status.completed`, `.import-alert`). Le contraste des éléments non textuels (pistes de barres, bordures de champs) **n'a pas été mesuré** |
| Focus clavier | 14 tabulations par écran en mobile : un anneau est visible partout ; la vidéo d'un aperçu de cours garde le focus natif de ses commandes ; le lien d'évitement, volontairement placé au-dessus de la barre, est signalé par l'outil comme « masqué » (faux positif) |
| Zones tactiles | plus aucune cible de moins de 24 px hors texte courant (reste un champ de fichier volontairement masqué, atteint par son libellé) ; boutons et liens d'action à 44 px sur écran tactile |
| Sans JavaScript | à 390 px, le bouton « Menu » est absent et la navigation reste déployée (`ui-nojs.css` dans `<noscript>`) : rien n'est caché derrière un bouton inactif |
| `git diff --check` | propre (fichiers suivis et nouveaux) |

## 9. Régressions éventuelles

Aucune régression fonctionnelle détectée (suite complète, E2E des trois lots, mesures). Points d'attention :

- Le gabarit du menu change : toute extension qui ajoute une entrée doit la placer dans la nouvelle structure (`sidebar-top` / `sidebar-panel`).
- Deux assertions de `test_student.py` suivent le nouveau balisage de la déconnexion et de la cloche (voir §8).
- Le script en ligne de `base.html` est **inchangé octet pour octet** (son empreinte CSP et les deux tests qui s'y appuient restent valides) ; il est seulement enveloppé dans un bloc `theme_script`.
- `:has()` est utilisé pour la pastille cochée d'un groupe (import de cours) : Chrome 105+, Safari 15.4+, Firefox 121+ ; sans lui, la case reste cochable et visible.
- Les gestionnaires `onsubmit` ajoutés par le lot 2 (réinitialisation d'un mot de passe, restauration d'un ticket) ont été remplacés par `data-confirm` : le formulaire, le jeton CSRF, les champs et la route sont inchangés, seule la confirmation passe par `navigation.js`. **Sans JavaScript, ces formulaires se soumettent sans confirmation** (comportement de tous les formulaires `data-confirm` du lot) ; la validation reste côté serveur.

## 10. Limites restantes

- **Tableaux sur mobile** : quatre tableaux (liste des utilisateurs, bilan d'import CSV — comptes créés et lignes refusées — et page du mot de passe réinitialisé) deviennent des fiches « libellé / valeur » sous 701 px, parce qu'ils portent une action ou un mot de passe affiché une seule fois. Les autres tableaux défilent horizontalement ; les colonnes cachées sont signalées par une ombre.
- **Repères** : `<aside>` reste dans `<main>` (structure d'origine de 35 gabarits) ; le lien d'évitement cible la zone de contenu.
- **Pages publiques** : un seul thème (clair), volontairement.
- **Largeurs de progression** : sept gabarits écrivent encore `style="width: …%"` (donnée dynamique). Une CSP avec `style-src 'self'` les bloquerait : voir demandes backend.
- **Non testé** : Firefox et Safari, appareils réels (iOS, Android), lecteurs d'écran (NVDA, VoiceOver) ; le zoom de 200 % est simulé par la taille de fenêtre, pas par le zoom du navigateur ; contrastes non textuels (§8). Le PDF de certificat lui-même (rendu par `certificate_pdf.py`) n'est pas dans le périmètre UX/UI : seuls le bouton, la requête et le type de réponse ont été vérifiés.
- Les glyphes `⌕` (recherche) et `▣` (icône de cours) restent des caractères : décoratifs, cachés des lecteurs d'écran, mais non harmonisés avec les icônes SVG.
- Aucune comparaison visuelle automatisée en intégration continue : les tests ajoutés vérifient le balisage et les fichiers, pas le rendu.

## 11. Notes UX et UI

Échelle sur 10, comme l'audit du 29/11 (UX **6**, UI et responsive **4,5**).

| Domaine | Avant | Après | Justification |
|---|---|---|---|
| **UX** | 6 | **7** | Navigation lisible sur les trois espaces (entrée active, menu mobile, lien d'évitement, retours), confirmations qui chiffrent l'impact, pages plus honnêtes (plus de placeholder ni de contrôle inerte), parcours testés de bout en bout en bureau et en mobile. Pas plus haut : les frictions qui viennent du métier ne sont pas traitées ici (statuts de fin de cours contradictoires A04, lien « Créer un compte » qui mène à une impasse A12, création d'un cours en deux imports), et rien n'a été validé auprès d'utilisateurs |
| **UI et responsive** | 4,5 | **8** | 0 débordement sur 380 mesures (320 à 1440 px, clair et sombre), menu mobile unique, contraste AA mesuré par axe sans violation (38 écrans × 10 configurations), focus visible, icônes cohérentes, mode sombre complet pour les espaces connectés, pages d'import ramenées au gabarit, tableaux porteurs d'actions ou de mots de passe en fiches sur mobile. Pas plus haut : les autres tableaux sont seulement défilants sur mobile, glyphes décoratifs restants, pages publiques sans thème sombre, navigateurs et appareils réels non testés |

## 12. Intégration des lots 1 et 2 : ce qui a été fait, ce qui reste à surveiller

Le lot 3 a été rejoué sur `develop` à `956191e` (lots 1 et 2 fusionnés). Aucun écran n'a été inventé : les écrans du lot 2 (certificats PDF, réinitialisation de mot de passe, tickets archivés) ont été vérifiés et adaptés.

Conflit et adaptations :

- **`admin/gestion_cours.html` (seul conflit textuel)** : la règle du lot 1 est conservée (« Seul un groupe sans élève peut être supprimé ; ses professeurs et ses cours en seront détachés »), reprise dans `data-confirm` ; le serveur reste l'autorité (il refuse la suppression d'un groupe qui contient des élèves, vérifié en E2E). Le test devient `test_group_deletion_confirmation_repeats_the_server_rule`.
- **`admin/utilisateurs.html` et `admin/ticket_detail.html`** : les `onsubmit` du lot 2 deviennent `data-confirm` ; `csrf_token`, `user_public_id` et les routes sont inchangés (test paramétré `test_destructive_forms_of_lot_2_confirm_without_losing_csrf`).
- **`certificats.html` / `certificats.css`** : le bouton « Télécharger » est dans un formulaire GET ; `.earned-actions form` reprend la mise en page des boutons (côte à côte au bureau, pleine largeur sur mobile). Le PDF se télécharge (E2E, trois entrées : Mes certificats, Ma progression, tableau de bord). `ui.css` donne à `.certificate-download-button` le bleu `#0a62c9` (contraste du texte blanc).
- **`progression.html` et `tableau_de_bord.html`** : certificats délivrés, lien de téléchargement et contraste vérifiés (axe, E2E) ; `progression.html` n'a eu besoin d'aucune modification.
- **`admin/mot_de_passe_reinitialise.html`** : page rendue par un POST, comprise dans l'audit (5 largeurs × 2 thèmes, axe 0) ; l'entrée « Utilisateurs » du menu reste active (`admin_reset_user_password` dans `users_active` de `sidebar_admin.html`, test dédié) ; sur mobile le tableau devient une fiche pour que **le mot de passe temporaire, affiché une seule fois, ne soit pas caché hors écran** (défaut trouvé pendant la validation).
- **Liste des utilisateurs** : sur mobile, le bouton « Réinitialiser le mot de passe » et le changement de groupe sont directement accessibles (fiches), au lieu d'une colonne hors écran.
- **Tickets** : écrans « archivés » et « restaurer » ajoutés à l'audit (`tickets-archives`, `ticket-detail-archive`) ; la pastille « Archivé » et l'encadré « Ce ticket est archivé » sont conformes AA.

À surveiller pour la suite :

1. **Tout nouveau gabarit** : `{% extends "base.html" %}` ; pas de `<script>` ni de gestionnaire en ligne (`test_frontend.py` le vérifie) ; une page à CSP stricte surcharge le bloc `theme_script` par `theme.js` ; les confirmations passent par `data-confirm`, jamais par `onsubmit`, et le formulaire garde son `csrf_token`.
2. **Nouvelle entrée de menu ou nouvelle sous-page** : l'ajouter aux listes d'endpoints actifs de `sidebar*.html` (`users_active`, etc.) ; `ACCESS_RULES` de `test_routes.py` reste la référence des accès.
3. **Tableau avec un mot de passe ou une action par ligne** : ajouter la classe `table-stack` et un `data-label` par cellule (`test_stacked_tables_label_each_cell_with_its_column_header` le vérifie).
4. **Couleurs** : un texte en `#718198`, `#087ff5` ou un vert pâle (`#16845b`, `#15986d`…) dans une nouvelle feuille échouera au contraste AA : utiliser les variables (`--ui-muted`, `--ui-blue-strong`) ou compléter la couche « Contrastes » de `ui.css`. Contrôle : une analyse axe-core (WCAG 2.2 AA) de chaque écran en clair et en sombre ; penser à l'exécuter avec une base qui contient les états rares (certificat obtenu, ticket résolu, bilan d'import).
5. **Conflits de fusion probables** avec de futures PR : `base.html` (garder le script du mode sombre identique, ou recalculer l'attente des tests de CSP), les trois `sidebar*.html` (réécrits), `test_student.py` (2 assertions), `test_admin.py` (2 tests ajoutés) et `docs/documentation-technique.md`.

## 13. Demandes backend documentées, non réalisées

- **CSP stricte (lot 1, A20)** : les largeurs dynamiques `style="width: …%"` (tableau de bord, Mes cours, progression, certificats, professeur) seraient bloquées ; prévoir `<progress>`/`<meter>` ou des classes par tranche, sans changement de route.
- **A02** : la règle de suppression d'un groupe changée par le lot 1 est désormais reprise dans le texte de confirmation (§12) ; aucune demande restante.
- **A04** : un seul statut de fin de cours (décision métier). **A03** : le lot 2 active « Télécharger » pour un certificat obtenu ; il n'y a pas de bouton désactivé à expliquer.
- **A12** : retirer le lien « Créer un compte » de la page de connexion tant que l'inscription répond 501 (décision produit ; non fait ici).
- Si les statuts d'un cours doivent être vus d'un coup d'œil, exposer au gabarit de « Mes cours » le prénom de l'élève (l'avatar « ET » codé en dur a été retiré, sans besoin backend).

## 14. Reproduire les mesures

Les scripts de mesure ne sont pas versionnés (le projet n'a pas de dépendance JavaScript ni de navigateur automatisé). La méthode est la suivante :

1. Créer une base SQLite et un dossier de médias **temporaires** (`DATABASE_PATH`, `UPLOADS_PATH`), puis `flask --app src/wsgi init-db` et un administrateur fictif.
2. Remplir la base par les vraies routes d'import (utilisateurs, cours, QCM, publication, groupes), puis préparer les états rares : élève qui termine un cours et son QCM final (certificat), ticket résolu puis archivé.
3. Lancer l'application sur un port libre et, avec Playwright (Chromium), ouvrir chaque écran des trois espaces à 320, 390, 768, 1366 et 1440 px, en clair et en sombre ; mesurer `documentElement.scrollWidth − clientWidth` (attendu : 0), relever les erreurs de console et les réponses HTTP ≥ 500.
4. Injecter axe-core (règles WCAG 2.0 A/AA, 2.1 AA, 2.2 AA et bonnes pratiques) sur chaque écran, y compris les pages rendues par un POST (« Mot de passe réinitialisé », bilan d'import CSV) : attendu, 0 violation.
5. Vérifier que chaque `<form method="post">` rendu contient un champ `csrf_token`.
6. Rejouer les parcours (import, publication, QCM, certificat et PDF, réinitialisation de mot de passe, restauration de ticket) en bureau et en mobile, et lancer `pytest`.
