# queries/

Fichiers `.sql` d'EpiDev. Le backend charge chaque requête avec `load_query` (`src/common/data_query.py`), puis l'exécute sur une connexion ouverte par `get_connection` (`src/common/database.py`) : aucun SQL n'est écrit en dur dans le code Python.

## Utilisation

```python
from contextlib import closing

from common.data_query import load_query
from common.database import get_connection

with closing(get_connection()) as connection:
    sql = load_query("users/get_user_with_password_hash_by_email")   # lit queries/users/get_user_with_password_hash_by_email.sql
    user = connection.execute(sql, {"email": email}).fetchone()
```

Ces lignes ouvrent la base par défaut (`epidev.db`). Dans le backend Flask, passer la base configurée : `get_connection(current_app.config["DATABASE"])`.

`load_query(name, queries_dir=QUERIES_DIR)` retourne le texte du fichier `<name>.sql`, sans espaces ni retours à la ligne en début et en fin. Le paramètre `queries_dir` (par défaut le dossier `queries/` du dépôt) sert surtout aux tests.

| Situation | Résultat |
|---|---|
| Nom invalide (voir « Nommage ») | `ValueError`, avant toute lecture du disque |
| Fichier introuvable ou illisible | `OSError` (`FileNotFoundError` si le fichier n'existe pas) |

Dans les deux cas, l'erreur est aussi journalisée.

## Nommage

| Élément | Règle | Exemples |
|---|---|---|
| Fichier | `<domaine>/<verbe>_<entité>[_by_<critère>].sql` : le nom dit à lui seul ce que fait la requête | `users/get_user_by_id.sql`, `groups/list_groups_by_teacher.sql`, `courses/insert_group_course.sql` |
| Verbe | `get` : une seule ligne ou une seule valeur, soit par une clé primaire ou une colonne `UNIQUE`, soit calculée (meilleure tentative, compte, résumé). `list` : plusieurs lignes, toujours avec un `ORDER BY`. Puis `insert`, `update` et `delete` | `get_group_by_name`, `get_best_attempt_by_quiz_and_user`, `list_courses`, `update_course` |
| Entité | Au singulier, sauf avec `list` (au pluriel) et pour une écriture en masse (voir plus bas). Pour une table de liaison, le nom de la table au singulier | `insert_group_course` (table `group_courses`), `insert_teacher_group` (table `teacher_groups`) |
| Écriture en masse | Une écriture qui touche plusieurs lignes d'un coup met l'entité au pluriel | `delete_lessons_by_course`, `insert_new_course_notifications_by_group_and_course` |
| Critère | `_by_<critère>` à la fin, pour le filtre : une colonne (`by_email`, `by_id`) ou le rôle ou l'entité sur lesquels on filtre (`by_student`, `by_teacher`, `by_group`). Le paramètre SQL garde le nom de la colonne. Deux critères se joignent avec `_and_` | `list_courses_by_student` (paramètre `:user_id`), `list_attempts_by_quiz_and_user` (paramètres `:quiz_id` et `:user_id`) |
| Ce que la requête exclut ou filtre | Quand c'est important (mot de passe haché, bonne réponse), cela se lit dans le nom et pas seulement dans l'en-tête | `get_user_with_password_hash_by_email`, `list_options_without_is_correct_by_quiz` |
| Sans critère | Une requête sans `_by_…` liste ou lit tout (écrans administrateur) ; `_by_teacher` la limite aux groupes du professeur | `list_groups` et `list_groups_by_teacher`, `get_dashboard_summary` et `get_dashboard_summary_by_teacher` |
| Non dit par le nom | Les colonnes calculées (comptes) et les jointures : l'en-tête du fichier les décrit | `list_groups` renvoie aussi `student_count` |
| Dossier | Un par domaine : celui de l'entité retournée ou modifiée. Pour une table de liaison, celui de l'entité attachée. Les membres d'un groupe (ses élèves, ses professeurs) se rangent avec le groupe, dans `groups/` | `users`, `groups`, `courses`, `steps`, `assets`, `lessons`, `qcm`, `progress`, `results`, `dashboard`, `certificates`, `tickets`, `notifications`, `login_throttle` ; `schema` pour la création des tables |
| Caractères | Minuscules, chiffres et `_` uniquement | `insert_course` |

`load_query` ne contrôle que les caractères : un nom qui en sort est refusé (`../secret`, `/etc/passwd`, majuscules, accents, extension `.sql`…), ce qui empêche une requête de sortir du dossier `queries/`. Les autres règles (verbe, entité, critère, dossier) se vérifient à la relecture.

## Contenu d'un fichier

| Règle | Pourquoi |
|---|---|
| Une seule requête par fichier | SQLite n'exécute qu'une instruction à la fois |
| Une phrase d'en-tête en commentaire (`-- …`) | Décrire la requête d'un coup d'œil |
| Paramètres nommés (`:nom`) | Format attendu par le module `sqlite3` |
| Jamais de valeur concaténée dans le SQL | Éviter les injections SQL |
| Fichier enregistré en UTF-8 | `load_query` lit les fichiers en UTF-8 et ne gère pas d'autre encodage |
| Un retour à la ligne à la fin du fichier | Convention des fichiers texte : sans lui, git affiche « No newline at end of file » et marque la dernière ligne comme modifiée dès qu'on ajoute une ligne après elle |
| Aucune donnée sensible ni jeu de données réel | Le dépôt est partagé |

**Exception : le fichier de schéma** `schema/create_tables.sql` crée les 19 tables, leurs index, 4 triggers et 7 vues : il contient plusieurs instructions. `load_query("schema/create_tables")` le lit comme les autres, mais il s'exécute avec `connection.executescript(sql)` : `execute()` le refuse. Pour créer les tables, appeler `create_schema()` (`common/database.py`) plutôt que de refaire ces deux étapes. Il utilise `CREATE TABLE IF NOT EXISTS`, donc il se relance sans erreur, mais une table déjà créée n'est jamais modifiée : en développement, supprimer `epidev.db` après un changement du schéma. Les vues font exception : elles sont supprimées puis recréées (`DROP VIEW IF EXISTS` puis `CREATE VIEW`) à chaque `init-db`, donc une modification d'une vue s'applique sans supprimer `epidev.db`. Les triggers sont créés avec `CREATE TRIGGER IF NOT EXISTS`, comme les tables. Les tables sont décrites dans la [documentation technique, §6](../docs/documentation-technique.md#6-modèle-de-données).

```python
from common.database import create_schema

create_schema()   # crée les 19 tables, les triggers et les vues dans epidev.db (sans effet sur celles qui existent déjà)
```

Dans le terminal, la commande `flask --app src/wsgi init-db` appelle cette fonction (voir la [documentation technique, §4.3](../docs/documentation-technique.md#43-application-flask)).

Exemple (`users/get_user_with_password_hash_by_email.sql`) :

```sql
-- Retourne un utilisateur à partir de son adresse e-mail, avec son mot de passe haché (connexion).
SELECT id, email, first_name, last_name, password_hash, level, group_id, must_change_password
FROM users
WHERE email = :email;
```

## Fichiers existants

| Fichier | Rôle | Paramètres |
|---|---|---|
| `schema/create_tables.sql` | Crée les 19 tables, les index, les 4 triggers d'intégrité et les 7 vues (`executescript`) | aucun |
| `schema/add_certificate_final_score_column.sql` | Migration (`create_schema`, relançable) : ajoute `certificates.final_score_percent` aux bases créées avant le score figé des certificats | aucun |
| `users/get_user_by_id.sql` | Retourne un utilisateur avec son `public_id`, sans son mot de passe haché | `:id` |
| `users/get_user_by_public_id.sql` | Retourne un utilisateur à partir de son identifiant public (adresse d'une page, HTML), sans son mot de passe haché | `:public_id` |
| `users/get_user_by_email.sql` | Retourne l'identifiant de l'utilisateur qui a cette adresse, sans distinction de casse (doublons de l'import CSV), sans son mot de passe haché | `:email` |
| `users/get_user_with_password_hash_by_email.sql` | Retourne un utilisateur avec son mot de passe haché (connexion) | `:email` |
| `users/get_user_and_password_hash_by_id.sql` | Retourne un utilisateur (mêmes colonnes que `get_user_by_id`) avec son mot de passe haché : contrôle de la session à chaque requête (`find_session_user`), le hash ne quitte jamais le service | `:id` |
| `users/get_user_with_password_hash_by_id.sql` | Retourne l'`id`, le mot de passe haché et `must_change_password` d'un utilisateur à partir de son identifiant (premier mot de passe) | `:id` |
| `users/insert_user.sql` | Crée un utilisateur (import CSV) ; le mot de passe doit déjà être haché | `:email`, `:first_name`, `:last_name`, `:password_hash`, `:level`, `:group_id` |
| `users/list_teachers.sql` | Liste les professeurs avec leur `public_id` et leur nombre de groupes (`group_count`) | aucun |
| `users/list_users.sql` | Liste les utilisateurs avec leur `public_id`, le nom de leur groupe et `must_change_password` ; recherche optionnelle sur le prénom, le nom, l'e-mail et le nom du groupe | `:search` (`NULL` = pas de filtre) |
| `users/update_user_group.sql` | Change le groupe d'un élève ; 0 ligne pour un professeur, un administrateur ou `:group_id` à `NULL` | `:id`, `:group_id` |
| `users/update_user_password.sql` | Enregistre le nouveau mot de passe haché et met `must_change_password` à 0 | `:id`, `:password_hash` |
| `users/update_user_first_password.sql` | Remplace le mot de passe temporaire par le premier mot de passe haché et met `must_change_password` à 0, en une seule instruction ; 0 ligne si `must_change_password` est déjà à 0 ou si le hash n'est plus `:expected_password_hash` (le hash lu juste avant) | `:id`, `:password_hash`, `:expected_password_hash` |
| `users/update_user_temporary_password.sql` | Enregistre un mot de passe temporaire haché (réinitialisation par l'administrateur) et met `must_change_password` à 1 | `:id`, `:password_hash` |
| `login_throttle/delete_expired_login_failures.sql` | Supprime les échecs sortis de la fenêtre glissante, ou datés de plus d'une fenêtre dans le futur (horloge reculée) | `:cutoff`, `:latest` |
| `login_throttle/list_login_failure_times_by_source_and_account.sql` | Dates des échecs récents d'un couple source (réseau ou appareil connu) + compte, des plus récents aux plus anciens, au plus `:limit` | `:source_key`, `:account_key`, `:since`, `:limit` |
| `login_throttle/list_login_failure_times_by_source.sql` | Idem pour une source (réseau), tous comptes confondus | `:source_key`, `:since`, `:limit` |
| `login_throttle/list_login_failure_times_by_account.sql` | Idem pour un compte, toutes sources confondues | `:account_key`, `:since`, `:limit` |
| `login_throttle/insert_login_failure.sql` | Enregistre une tentative comme un échec, avant la vérification du mot de passe | `:source_key`, `:account_key`, `:failed_at` |
| `login_throttle/delete_login_failure_by_id.sql` | Efface la tentative réservée quand le mot de passe est bon | `:id` |
| `login_throttle/delete_login_failures_by_source_and_account.sql` | Efface les échecs d'un couple après une connexion réussie | `:source_key`, `:account_key` |
| `groups/delete_teacher_group.sql` | Retire un groupe à un professeur | `:user_id`, `:group_id` |
| `groups/delete_teacher_groups_by_group_without_students.sql` | Retire un groupe à tous ses professeurs, seulement s'il n'a plus aucun élève ; première écriture de la suppression, elle prend le verrou d'écriture avant ce contrôle | `:group_id` |
| `groups/delete_group.sql` | Supprime un groupe ; refusé par les clés étrangères tant qu'un élève, un professeur ou un cours y est rattaché (les élèves ne sont jamais détachés : un groupe qui en a n'est pas supprimé) | `:id` |
| `groups/get_group_by_id.sql` | Retourne un groupe à partir de son identifiant | `:id` |
| `groups/get_group_with_student_count_by_id.sql` | Retourne un groupe et le nombre d'élèves qui lui sont encore affectés (refus de sa suppression) | `:id` |
| `groups/get_group_by_name.sql` | Retourne un groupe à partir de son nom (import CSV) | `:name` |
| `groups/get_teacher_group_by_teacher_and_group.sql` | Attribution d'un groupe à un professeur, si elle existe (évite un doublon) | `:user_id`, `:group_id` |
| `groups/insert_group.sql` | Crée un groupe | `:name` |
| `groups/insert_teacher_group.sql` | Attribue un groupe à un professeur | `:user_id`, `:group_id` |
| `groups/list_groups.sql` | Liste tous les groupes avec leur nombre d'élèves | aucun |
| `groups/list_groups_by_teacher.sql` | Liste les groupes attribués à un professeur | `:user_id` |
| `groups/list_groups_with_student_count_by_teacher.sql` | Liste les groupes attribués à un professeur avec leur nombre d'élèves, même sans cours (« Mes groupes ») | `:user_id` |
| `groups/list_students_by_group.sql` | Liste les élèves d'un groupe, avec leur `public_id` | `:group_id` |
| `groups/list_teacher_groups.sql` | **Admin seulement** : chaque groupe de chaque professeur, avec le `public_id` du professeur (jamais son `id`), son nom et le nom du groupe (« Cours & groupes », SCRUM-36) | aucun |
| `courses/delete_group_course.sql` | Retire l'accès d'un groupe à un cours | `:group_id`, `:course_id` |
| `courses/delete_group_courses_by_group.sql` | Retire à un groupe tous ses cours attribués (suppression d'un groupe) | `:group_id` |
| `courses/get_group_course_by_group_and_course.sql` | Attribution d'un cours à un groupe, si elle existe (évite un doublon) | `:group_id`, `:course_id` |
| `courses/get_course_by_id.sql` | **Admin et professeur** : un cours avec son état de publication, sans contrôle d'accès | `:id` |
| `courses/get_course_by_id_and_user.sql` | Un cours (titre, description, catégorie), seulement s'il est accessible à l'élève (vue `student_courses` : publié, attribué à son groupe et ouvert) ; rien sinon | `:id`, `:user_id` |
| `courses/insert_course.sql` | Crée un cours en brouillon (titre, description, catégorie), invisible pour les élèves tant qu'il n'est pas publié | `:title`, `:description`, `:category` |
| `courses/insert_course_copy.sql` | Crée la copie d'un cours (titre suivi de « (copie) », description, catégorie), toujours en brouillon ; le contenu se copie ensuite avec les autres requêtes | `:id` |
| `courses/insert_group_course.sql` | Attribue un cours à un groupe, avec sa date d'ouverture pour ce groupe | `:group_id`, `:course_id`, `:available_at` (`NULL` : tout de suite) |
| `courses/list_assigned_courses_by_group.sql` | Cours attribués à un groupe, avec `is_published` et `available_at` | `:group_id` |
| `courses/list_courses.sql` | Cours avec `is_published`, leur nombre de leçons, de QCM et de groupes, et `is_started` (un élève a terminé une leçon ou tenté un QCM : import d'un QCM interdit, choix désactivé) | aucun |
| `courses/get_course_with_student_activity_by_id.sql` | Un cours avec `is_published` et `is_started` (import d'un QCM : contrôle du bilan et motif d'un refus relu sous le verrou) | `:id` |
| `courses/list_courses_by_student.sql` | Cours accessibles à un élève : publiés, attribués à son groupe et ouverts (vue `student_courses`) | `:user_id` |
| `courses/list_group_courses_by_teacher.sql` | Une ligne par groupe du professeur et par cours de ce groupe : `is_published`, `available_at`, leçons et QCM des blocs, élèves du groupe (« Mes groupes ») | `:user_id` |
| `courses/list_group_course_schedules.sql` | Toutes les attributions groupe × cours avec le nom du groupe, le titre du cours, `is_published` et `available_at` (UTC), triées par groupe puis par cours (écran admin « Ouverture des cours par groupe ») | aucun |
| `courses/list_group_courses_to_announce.sql` | Couples groupe × cours publiés et ouverts dont l'ouverture n'est pas encore annoncée (vue `open_group_courses`, tâche planifiée) | aucun |
| `courses/update_course.sql` | Modifie le titre, la description et la catégorie d'un cours | `:id`, `:title`, `:description`, `:category` |
| `courses/update_course_publication.sql` | Publie (1) ou repasse en brouillon (0) un cours | `:id`, `:is_published` |
| `courses/update_group_course_availability.sql` | Change la date d'ouverture d'un cours pour un groupe ; une date future annule l'annonce déjà faite (`opening_notified_at` remis à `NULL`) ; 0 ligne si le cours n'est pas attribué au groupe | `:group_id`, `:course_id`, `:available_at` (`NULL` : tout de suite) |
| `courses/update_group_course_opening_notified.sql` | Marque l'ouverture d'un cours comme annoncée à un groupe, une seule fois (0 ligne si elle l'est déjà ou si le cours n'est pas attribué au groupe) | `:group_id`, `:course_id` |
| `steps/delete_course_steps_by_course.sql` | Supprime les blocs d'un cours, avant de les réinsérer dans le nouvel ordre ou de réimporter le cours (même transaction) | `:course_id` |
| `steps/insert_course_step.sql` | Place une leçon normale ou un QCM du cours à une position (l'un des deux ; un autre cours, une leçon spéciale ou une position déjà prise sont refusés) | `:course_id`, `:position`, `:lesson_id`, `:quiz_id` |
| `steps/list_course_journey_by_course_and_user.sql` | Parcours d'un élève : blocs dans l'ordre avec `is_done`, `is_open`, `is_final_quiz` et, pour un QCM, `pass_threshold`, `is_retakable`, `best_score_percent`, `is_above_threshold` (`NULL` sans tentative soumise) et `can_start_attempt` ; puis leçons spéciales débloquées ; rien si le cours ne lui est pas accessible | `:course_id`, `:user_id` |
| `steps/list_course_steps_by_course.sql` | Blocs d'un cours dans l'ordre avec leur titre, puis ses leçons spéciales avec leur seuil (écran admin) | `:course_id` |
| `assets/delete_course_asset.sql` | Supprime un fichier d'un cours (le Python efface aussi le fichier du disque) | `:id` |
| `assets/delete_course_assets_by_course.sql` | Supprime tous les fichiers d'un cours (réimport, dans la même transaction que le contenu) | `:course_id` |
| `assets/get_course_asset_by_stored_name.sql` | **Admin seulement** : retourne un fichier de cours à partir de son nom sur le disque, brouillon compris, sans contrôle d'accès (route `/medias/cours/<nom>`) | `:stored_name` |
| `assets/get_course_asset_by_stored_name_and_teacher.sql` | Retourne un fichier de cours à partir de son nom sur le disque, seulement si le cours est attribué à un groupe de ce professeur (`group_courses` × `teacher_groups`), brouillon compris (route `/medias/cours/<nom>`, SCRUM-13) | `:stored_name`, `:user_id` |
| `assets/get_course_asset_by_stored_name_and_user.sql` | Retourne un fichier de cours à partir de son nom sur le disque, seulement si le cours est accessible à cet élève (vue `student_courses`) | `:stored_name`, `:user_id` |
| `assets/insert_course_asset.sql` | Enregistre un fichier d'un cours (`stylesheet`, `image` ou `video`) sous le nom aléatoire choisi par le Python ; un même nom d'origine est refusé deux fois dans un cours | `:course_id`, `:kind`, `:file_name`, `:stored_name`, `:mime_type`, `:size_bytes` |
| `assets/list_course_assets_by_course.sql` | Fichiers d'un cours, par type puis par nom d'origine (écran admin, duplication) | `:course_id` |
| `lessons/delete_lessons_by_course.sql` | Supprime toutes les leçons d'un cours (réimport, après ses blocs) ; refusé dès qu'une leçon a été terminée | `:course_id` |
| `lessons/get_lesson_by_id.sql` | **Admin seulement** (aperçu, brouillon) : une leçon avec son contenu HTML, son type (`kind`) et son seuil de déblocage, sans contrôle d'accès | `:id` |
| `lessons/get_lesson_by_id_and_user.sql` | Lecture d'une leçon par l'élève : mêmes colonnes, seulement si c'est un bloc ouvert pour lui (`student_course_steps.is_open`) ou une leçon spéciale débloquée (`student_special_lessons.is_unlocked`) ; rien sinon (leçon verrouillée, cours brouillon, pas encore ouvert ou d'un autre groupe) | `:id`, `:user_id` |
| `lessons/insert_lesson_copy_unless_course_published_or_started.sql` | Copie une leçon normale dans son cours seulement si ce cours est un brouillon qu'aucun élève n'a commencé (ni leçon terminée ni tentative) ; 0 ligne sinon. Première écriture de la copie, elle prend le verrou d'écriture avant ce contrôle | `:course_id`, `:title`, `:html_content` |
| `lessons/insert_lesson.sql` | Crée une leçon (import HTML) : normale (seuil `NULL`), rattrapage ou bonus (seuil obligatoire, une seule de chaque par cours) | `:course_id`, `:title`, `:html_content`, `:kind`, `:unlock_threshold` |
| `lessons/insert_lesson_completion.sql` | Marque une leçon comme terminée : leçon normale d'un bloc ouvert, ou leçon spéciale débloquée, pour cet élève ; 0 ligne sinon ou si elle l'est déjà | `:user_id`, `:lesson_id` |
| `lessons/list_lesson_progress_by_course_and_user.sql` | Leçons des blocs d'un cours accessible dans l'ordre, avec `is_completed` et `is_open` pour l'élève | `:course_id`, `:user_id` |
| `lessons/list_lesson_summaries_by_course.sql` | Leçons d'un cours sans leur HTML : dans l'ordre des blocs (`position`), puis les leçons spéciales (écran admin) | `:course_id` |
| `lessons/list_lessons_by_course.sql` | Leçons d'un cours avec leur contenu HTML, leur type et leur seuil : dans l'ordre des blocs, puis les leçons spéciales (duplication, écran admin) | `:course_id` |
| `lessons/update_lesson.sql` | Modifie le titre et le contenu HTML d'une leçon | `:id`, `:title`, `:html_content` |
| `qcm/delete_attempt_answers_by_attempt_and_question.sql` | Efface les choix cochés pour une question, pour changer sa réponse avant de soumettre ; 0 ligne si la tentative est soumise ou n'est pas à cet élève | `:attempt_id`, `:user_id`, `:question_id` |
| `qcm/delete_options_by_quiz.sql` | Supprime les choix de toutes les questions d'un QCM (réimport, en premier) ; refusé dès qu'une réponse existe | `:quiz_id` |
| `qcm/delete_questions_by_quiz.sql` | Supprime les questions d'un QCM (réimport, après les choix) | `:quiz_id` |
| `qcm/delete_quizzes_by_course.sql` | Supprime les QCM d'un cours (réimport, après ses blocs et leurs questions) ; refusé dès qu'une tentative existe | `:course_id` |
| `qcm/get_attempt_by_id.sql` | **Admin seulement** : une tentative (élève, QCM, dates, score, réussite et seuil figé à la soumission `pass_threshold_at_submission`), sans contrôle du propriétaire | `:id` |
| `qcm/get_attempt_by_id_and_user.sql` | Mêmes colonnes, seulement si la tentative appartient à cet élève ; rien sinon | `:id`, `:user_id` |
| `qcm/get_attempt_in_progress_by_quiz_and_user.sql` | Tentative en cours (non soumise) la plus récente d'un élève à un QCM, pour la reprendre | `:quiz_id`, `:user_id` |
| `qcm/get_best_attempt_by_quiz_and_user.sql` | Meilleure tentative soumise d'un élève, avec le seuil figé à sa soumission : réussie d'abord, puis meilleur score, puis la plus ancienne | `:quiz_id`, `:user_id` |
| `qcm/get_submitted_attempt_by_id_and_user.sql` | Tentative **soumise** de cet élève avec les titres de son QCM et de son cours : score, réussite et seuil figés à la soumission, `is_retakable` et `is_final_quiz` (le QCM est le dernier bloc du cours : seul celui-là peut valoir un certificat) ; rien pour une tentative en cours ou d'un autre élève (résultat, SCRUM-16) | `:id`, `:user_id` |
| `qcm/get_quiz_by_id.sql` | **Admin seulement** : un QCM avec son titre, son seuil de réussite et `is_retakable`, sans contrôle d'accès | `:id` |
| `qcm/get_quiz_by_id_and_user.sql` | Mêmes colonnes, seulement si le QCM est un bloc ouvert pour l'élève (`student_course_steps.is_open`) ; rien sinon | `:id`, `:user_id` |
| `qcm/get_quiz_step_by_id_and_user.sql` | Bloc d'un QCM pour un élève, seulement s'il est ouvert : position, `is_final_quiz`, `is_done`, `can_start_attempt`, statut de note, meilleur score soumis et nombre de tentatives soumises (vues `student_course_steps` et `student_quiz_results`), jamais `is_correct` (présentation du QCM, SCRUM-16) | `:quiz_id`, `:user_id` |
| `qcm/insert_attempt.sql` | Démarre une tentative, seulement si l'élève peut commencer ce QCM (`can_start_attempt`) : bloc ouvert, aucune tentative en cours, repassable ou jamais soumis (0 ligne sinon) | `:user_id`, `:quiz_id` |
| `qcm/insert_attempt_answer.sql` | Coche un choix pour une tentative en cours de cet élève : choix d'une question de ce QCM, un seul par question à choix unique ; 0 ligne sinon ou si ce choix est déjà coché | `:attempt_id`, `:user_id`, `:question_id`, `:option_id` |
| `qcm/insert_option.sql` | Crée un choix de réponse (import JSON) ; une deuxième bonne réponse est refusée sur une question à choix unique | `:question_id`, `:position`, `:text`, `:is_correct` |
| `qcm/insert_question.sql` | Crée une question (import JSON) : choix unique (`is_multiple = 0`, une seule bonne réponse) ou multiples ; reliée ou non à une leçon du même cours (une leçon d'un autre cours est refusée) | `:quiz_id`, `:position`, `:text`, `:code_snippet`, `:is_multiple`, `:lesson_id` (`NULL` autorisé) |
| `qcm/insert_quiz_unless_title_used_or_course_started.sql` | Crée un QCM (import JSON, SCRUM-14) si le cours existe, n'a aucun QCM du même titre exact et n'a été commencé par aucun élève (ni leçon terminée ni tentative ; règle du 29/11) ; 0 ligne sinon. Première écriture de la transaction d'import : elle prend le verrou d'écriture avant ces contrôles, donc un import concurrent du même titre ou une première activité d'élève simultanée le fait refuser | `:course_id`, `:title`, `:pass_threshold`, `:is_retakable` |
| `qcm/insert_quiz.sql` | Crée un QCM dans un cours (import JSON), repassable ou non ; un cours peut en avoir plusieurs | `:course_id`, `:title`, `:pass_threshold`, `:is_retakable` |
| `qcm/list_attempts_by_user.sql` | Historique d'un élève : toutes ses tentatives **soumises** (cours, QCM, score, réussite et seuil figés à la soumission, date), de la plus récente à la plus ancienne, même si le cours n'est plus accessible | `:user_id` |
| `qcm/list_attempt_answers_by_attempt_and_user.sql` | Choix cochés d'une tentative (`question_id`, `option_id`), dans l'ordre des questions et des choix, **jamais** `is_correct`, seulement si la tentative est à l'élève ; rien sinon (reprise d'un QCM) | `:attempt_id`, `:user_id` |
| `qcm/list_attempts_by_quiz_and_user.sql` | Tentatives d'un élève à un QCM, en cours comprises (seuil figé `NULL` tant qu'elle n'est pas soumise), de la plus récente à la plus ancienne | `:quiz_id`, `:user_id` |
| `qcm/list_corrections_by_attempt.sql` | **Admin seulement** : correction d'une tentative **soumise**, une ligne par question et par choix, avec `is_correct`, `is_chosen` et `is_question_correct` ; rien tant qu'elle n'est pas soumise ; sans contrôle du propriétaire | `:attempt_id` |
| `qcm/list_corrections_by_attempt_and_user.sql` | Même correction pour l'élève, avec le code de chaque question (`question_code`), seulement si la tentative est à lui et soumise ; rien sinon | `:attempt_id`, `:user_id` |
| `qcm/list_options_by_quiz_and_user.sql` | Choix de toutes les questions d'un QCM dans l'ordre, **jamais** `is_correct`, seulement si le QCM est un bloc ouvert pour l'élève ; rien sinon (passage du QCM) | `:quiz_id`, `:user_id` |
| `qcm/list_options_with_is_correct_by_quiz.sql` | Choix de toutes les questions d'un QCM **avec** `is_correct` (duplication, écran admin ; jamais pour l'élève) | `:quiz_id` |
| `qcm/list_options_without_is_correct_by_quiz.sql` | **Admin seulement** (aperçu d'un cours) : choix de toutes les questions d'un QCM, **sans** `is_correct` ni contrôle d'accès | `:quiz_id` |
| `qcm/list_questions_by_quiz.sql` | **Admin seulement** (aperçu d'un cours) : questions d'un QCM dans l'ordre, avec `is_multiple`, `lesson_id` et le titre de la leçon liée, sans contrôle d'accès | `:quiz_id` |
| `qcm/list_questions_by_quiz_and_user.sql` | Questions d'un QCM dans l'ordre (texte, code, `is_multiple`, sans leçon liée), seulement si le QCM est un bloc ouvert pour l'élève ; rien sinon (passage du QCM) | `:quiz_id`, `:user_id` |
| `qcm/list_quizzes_by_course.sql` | QCM d'un cours dans l'ordre de leurs blocs, avec leur seuil de réussite et `is_retakable` | `:course_id` |
| `qcm/list_quiz_steps_by_user.sql` | QCM des cours accessibles d'un élève dans l'ordre des blocs : `is_open`, statut de note, meilleur score soumis, seuil ; jamais `is_correct` (« Mes cours », SCRUM-16) | `:user_id` |
| `qcm/update_attempt_submission.sql` | Soumet la tentative en cours d'un élève. La requête calcule le score (arrondi de 100 × questions réussies ÷ questions du QCM, tout ou rien, vue `attempt_question_results`) et la réussite (score ≥ seuil), et fige le seuil (`pass_threshold_at_submission`), une seule fois ; 0 ligne si la tentative n'est pas à cet élève, est déjà soumise ou si le QCM n'a aucune question | `:id`, `:user_id` |
| `qcm/update_quiz_pass_threshold.sql` | Modifie le seuil de réussite d'un QCM (0 à 100, refusé sinon) ; les tentatives soumises gardent leur résultat et leur seuil figé | `:id`, `:pass_threshold` |
| `qcm/update_quiz_retakable.sql` | Rend un QCM repassable (1) ou non (0) ; non repassable, il ne peut plus être commencé après une tentative soumise | `:id`, `:is_retakable` |
| `progress/get_course_progress_by_course_and_user.sql` | Avancement d'un élève dans un cours (blocs, leçons, QCM, `progress_percent`, `is_completed`) ; rien si le cours ne lui est pas accessible (vérification d'accès) | `:user_id`, `:course_id` |
| `progress/get_step_to_resume_by_user.sql` | Prochain bloc ouvert et non fait (leçon ou QCM) du cours où l'élève a terminé une leçon le plus récemment, avec l'avancement du cours ; rien sans activité ou si tout est fait | `:user_id` |
| `progress/list_student_progress_by_teacher.sql` | **Professeur** : élèves de ses groupes avec leur avancement dans chaque cours accessible (une ligne sans cours si aucun n'est ouvert), sans e-mail (« Mes élèves ») | `:user_id`, `:group_id` (`NULL` = tous ses groupes) |
| `progress/list_course_progress_by_user.sql` | Avancement d'un élève dans chaque cours accessible, avec la description du cours ; recherche optionnelle sur le titre, la description et la catégorie (« Mes cours », Progression) | `:user_id`, `:search` (`NULL` = pas de filtre) |
| `results/list_question_success_rates_by_quiz.sql` | Questions d'un QCM avec le titre de la leçon liée, le nombre de tentatives soumises et le pourcentage de réussite (`NULL` sans tentative soumise ; écran admin) | `:quiz_id` |
| `results/list_quiz_score_distribution_by_quiz.sql` | Histogramme d'un QCM : nombre d'élèves par tranche de 10 % de leur meilleur score soumis (`min_percent`, `max_percent`, `student_count`) ; toujours 10 lignes, 0-9 … 90-100 (100 % dans la dernière, décimales tronquées) | `:quiz_id` |
| `results/list_quiz_score_distribution_by_quiz_and_teacher.sql` | Même chose, limitée aux élèves des groupes du professeur | `:quiz_id`, `:user_id` |
| `results/list_quiz_stats_by_course.sql` | Une ligne par QCM placé dans les blocs d'un cours, dans leur ordre : `student_count` (élèves qui voient le cours), `submitted_student_count`, `submitted_attempt_count`, moyenne (1 décimale), min et max des meilleurs scores, `success_rate_percent` (réussis ÷ ayant soumis, entier) ; `NULL` sans soumission (écran admin) | `:course_id` |
| `results/list_quiz_stats_by_course_and_teacher.sql` | Même chose, limitée aux élèves des groupes du professeur | `:course_id`, `:user_id` |
| `results/list_recent_results.sql` | Mêmes colonnes que `list_results`, sans filtre, triées par dernière tentative soumise (les lignes sans tentative soumise en dernier) (dashboard admin) | `:limit` |
| `results/list_recent_results_by_teacher.sql` | Même chose, limitée aux élèves des groupes du professeur, avec leur progression dans le cours (`progress_percent`, `done_step_count`, `step_count`, lus dans `student_course_progress`) à côté du meilleur score (« Suivi de mes élèves ») | `:user_id`, `:limit` |
| `results/list_results.sql` | Statut et meilleur score de chaque élève à chaque QCM de ses cours accessibles (vue `student_quiz_results`), avec `student_public_id` (écran admin) ; filtres optionnels | `:status`, `:search` (`NULL` = pas de filtre) |
| `results/list_results_by_teacher.sql` | Même chose, limitée aux élèves des groupes attribués au professeur | `:user_id`, `:status`, `:search` (`NULL` = pas de filtre) |
| `certificates/get_certificate_by_id.sql` | **Admin seulement**, sans contrôle du propriétaire. Certificat pour le PDF : numéro `CERT-001` calculé depuis `id`, élève (avec `user_public_id`), cours, date, meilleur score au QCM final figé à la délivrance (`best_score_percent` ; à défaut, le meilleur score actuel) | `:id` |
| `certificates/get_certificate_by_id_and_user.sql` | Mêmes colonnes, seulement si le certificat est à l'élève ; rien sinon (PDF) | `:id`, `:user_id` |
| `certificates/insert_certificate.sql` | Délivre le certificat d'un cours à un élève qui l'a terminé : tous les blocs faits (`student_course_progress.is_completed = 1`) **et** un QCM final réussi (décision du 20/10 : sans QCM final, rien n'est délivré) ; fige le meilleur score au QCM final (`final_score_percent`) ; ne fait rien s'il l'a déjà (0 ligne = refus ou déjà délivré) | `:user_id`, `:course_id` |
| `certificates/list_certificates_by_user.sql` | Certificats d'un élève, du plus récent au plus ancien, avec `final_score_percent` (figé à la délivrance) | `:user_id` |
| `certificates/list_course_certificate_status_by_user.sql` | Cours accessibles d'un élève avec leur avancement (`is_completed`, `progress_percent`), `is_certifiable` (100 % et QCM final réussi : mêmes conditions que `insert_certificate`, pour ne tenter une délivrance que si elle peut aboutir) et, s'il existe, leur certificat (`certificate_id`, `certificate_number`, `issued_at`) : état unique de « Ma progression », « Mes certificats » et du tableau de bord | `:user_id` |
| `notifications/get_unread_notification_count_by_user.sql` | Nombre de notifications non lues (`unread_count`) | `:user_id` |
| `notifications/insert_new_course_notifications_by_group_and_course.sql` | Crée une notification `new_course` pour chaque élève du groupe, seulement si le cours est publié et attribué au groupe ; ignore une notification déjà associée à ce cours | `:group_id`, `:course_id`, `:title`, `:message` |
| `notifications/insert_notification.sql` | Crée une notification non lue (`type` : `new_course`, `schedule_change`, `quiz_added`, `quiz_passed`, `ticket_reply` ou `certificate`) | `:user_id`, `:type`, `:title`, `:message` (`NULL` autorisé) |
| `notifications/insert_quiz_added_notifications_by_course.sql` | Crée une notification `quiz_added` pour chaque élève qui voit déjà le cours (vue `student_courses`) | `:course_id`, `:title`, `:message` |
| `notifications/insert_schedule_change_notifications_by_group_and_course.sql` | Crée une notification `schedule_change` pour chaque élève du groupe, seulement si le cours est publié et attribué à ce groupe (0 ligne sinon) | `:group_id`, `:course_id`, `:title`, `:message` |
| `notifications/list_notifications_by_user.sql` | Dernières notifications d'un utilisateur, de la plus récente à la plus ancienne | `:user_id`, `:limit` (toujours fourni) |
| `notifications/list_unpushed_notifications.sql` | File d'envoi : notifications pas encore envoyées par le canal externe (`pushed_at` vide), avec l'e-mail et le prénom du destinataire, des plus anciennes aux plus récentes | `:limit` |
| `notifications/update_notification_pushed.sql` | Marque une notification comme envoyée par le canal externe, une seule fois (0 ligne si elle l'est déjà) | `:id` |
| `notifications/update_notification_read.sql` | Marque une notification comme lue, seulement si elle appartient à l'utilisateur (0 ligne sinon) | `:id`, `:user_id` |
| `notifications/update_notifications_read_by_user.sql` | Marque comme lues toutes les notifications d'un utilisateur | `:user_id` |
| `tickets/archive_ticket.sql` | Archive un ticket résolu sans supprimer le ticket ni son historique | `:id` |
| `tickets/get_ticket_by_id.sql` | **Admin seulement**, sans contrôle du propriétaire. Ticket avec son numéro `TK-001` (calculé depuis `id`), son horodatage d'archivage et l'utilisateur qui l'a ouvert (avec `user_public_id`) | `:id` |
| `tickets/get_ticket_by_id_and_user.sql` | Mêmes colonnes, seulement si le ticket est à l'utilisateur (élève ou professeur) ; rien sinon | `:id`, `:user_id` |
| `tickets/get_ticket_status_counts.sql` | Nombre de tickets actifs (`active_count`) et résolus (`resolved_count`) | aucun |
| `tickets/get_admin_ticket_status_counts.sql` | Compteurs admin des tickets (`total`, `active`, `resolved` non archivés, `archived`), parmi ceux que la recherche trouve ; jamais `NULL` | `:search` (motif `LIKE` échappé, ou `NULL` pour tous) |
| `tickets/insert_ticket.sql` | Ouvre un ticket actif, seulement pour un élève ou un professeur, jamais un administrateur (0 ligne sinon) ; la description est le premier message | `:user_id`, `:subject`, `:category` |
| `tickets/insert_ticket_message.sql` | Ajoute un message à un ticket **actif**, seulement de la part de son propriétaire (élève ou professeur) ou d'un administrateur (0 ligne sinon) | `:ticket_id`, `:author_id`, `:message` |
| `tickets/list_ticket_messages_by_ticket.sql` | **Admin seulement**, sans contrôle du propriétaire. Messages d'un ticket dans l'ordre chronologique, avec le nom, le niveau et le `author_public_id` de l'auteur | `:ticket_id` |
| `tickets/list_admin_tickets.sql` | Liste admin des tickets actifs ou résolus non archivés, des archivés, ou de tous, filtrée par une recherche facultative (référence `TK-007`, sujet, nom du demandeur dans les deux ordres) ; inclut `ticket_number`, le dernier message et le nombre de messages | `:status` (`active`, `resolved`, `archived` ou `all`), `:search` (motif `LIKE` échappé avec `ESCAPE '\'`, ou `NULL`) |
| `tickets/list_ticket_messages_by_ticket_and_user.sql` | Mêmes colonnes, seulement si le ticket est à l'utilisateur (élève ou professeur) ; rien sinon | `:ticket_id`, `:user_id` |
| `tickets/list_tickets.sql` | Derniers tickets de tous les élèves, avec `user_public_id` (écran admin et tickets récents) | `:status` (`NULL` = tous), `:limit` (toujours fourni) |
| `tickets/list_tickets_by_user.sql` | Tickets d'un utilisateur (élève ou professeur), du plus récent au plus ancien | `:user_id` |
| `tickets/update_ticket_restored_from_archive.sql` | Restaure un ticket archivé (US27, option B) : vide `archived_at` d'un ticket résolu et archivé, sans changer statut, dates ni messages ; 0 ligne s'il n'est pas archivé | `:id` |
| `tickets/update_ticket_status.sql` | Résout (`resolved_at` = date du jour) ou rouvre (`resolved_at` = `NULL`) un ticket ; ne fait rien si le statut est déjà celui demandé | `:id`, `:status` |
| `dashboard/get_dashboard_summary.sql` | Indicateurs admin : `student_count` et `new_student_count`, `active_course_count` et `new_course_count` (cours publiés), `completed_quiz_count` et `completed_quiz_count_this_month` (tentatives soumises), `active_ticket_count` et `new_ticket_count` | `:month` (`'AAAA-MM'`, UTC) |
| `dashboard/get_admin_dashboard_statistics.sql` | Totaux utilisateurs, étudiants, professeurs, administrateurs, cours publiés, brouillons et groupes (tableau de bord admin) | — |
| `dashboard/get_admin_quiz_outcomes.sql` | Nombre de tentatives QCM soumises, réussies et échouées (graphique admin) | — |
| `dashboard/list_admin_quiz_score_bands.sql` | Nombre de tentatives QCM soumises par tranche de note, y compris les tranches vides (graphique admin) | — |
| `dashboard/list_recent_learners.sql` | Derniers comptes étudiants créés pour le tableau de bord admin | `:limit` |
| `dashboard/list_recent_submissions.sql` | Dernières tentatives QCM soumises, avec l'auteur, le cours, le QCM et le score (tableau de bord admin) | `:limit` |
| `dashboard/list_recent_tickets.sql` | Derniers tickets avec leur auteur (tableau de bord admin) | `:limit` |
| `dashboard/list_group_lesson_progress.sql` | Progression moyenne des leçons par groupe et cours publié : chaque élève compte, les QCM sont exclus ; `NULL` sans élève ou avant l'ouverture du cours | — |
| `dashboard/get_dashboard_summary_by_teacher.sql` | Indicateurs professeur, limités à ses groupes : `student_count`, `group_count`, `submitted_quiz_count` et `submitted_quiz_count_this_month`, `average_progress_percent` (`NULL` sans élève) | `:user_id`, `:month` |
| `dashboard/list_group_progress.sql` | Une ligne par groupe et par cours publié de ce groupe, tous groupes confondus : `student_count` et `average_progress_percent` (cours non commencé = 0 %, `NULL` sans élève ou avant l'ouverture ; écran admin) | — |
| `dashboard/list_group_progress_by_teacher.sql` | Une ligne par groupe du professeur et par cours publié de ce groupe : `student_count` et `average_progress_percent` (cours non commencé = 0 %, `NULL` sans élève ou avant l'ouverture) | `:user_id` |
| `dashboard/list_student_courses.sql` | Cours accessibles à l'élève, avec description et avancement (cartes du tableau de bord élève) | `:user_id` |
| `dashboard/list_next_steps_by_student.sql` | Prochaine étape de chaque cours accessible : premier bloc ouvert et non fait, sinon première leçon spéciale débloquée et non faite ; **seule règle de prochaine étape** (tableau de bord, « Mes cours », page du cours, SCRUM-15) | `:user_id` |
| `dashboard/get_last_completed_lesson_by_student.sql` | Dernière leçon terminée par l'élève dans ses cours accessibles, avec `course_id`, le titre du cours et son avancement (reprise du tableau de bord) | `:user_id` |
| `dashboard/list_recent_activities_by_student.sql` | Cinq dernières activités de l'élève : leçons terminées, QCM commencés ou soumis (score et réussite) | `:user_id` |

**Côté élève, n'utiliser que des requêtes qui prennent `:user_id` et vérifient l'accès ou la propriété dans le SQL ; toutes les autres sont réservées à l'admin ou au professeur.** Ces requêtes ne renvoient rien (lecture) ou 0 ligne (écriture) si la leçon, le QCM, la tentative, le ticket ou la notification n'est pas accessible à l'élève ou n'est pas à lui. Elles s'appuient sur les vues ci-dessous (`student_courses`, `student_course_steps`, `student_special_lessons`…) ou sur la colonne `user_id`.

**Tableau de bord admin** : `dashboard/get_dashboard_summary`, `dashboard/get_admin_dashboard_statistics`, `dashboard/get_admin_quiz_outcomes`, `dashboard/list_admin_quiz_score_bands`, `dashboard/list_recent_learners`, `dashboard/list_recent_submissions`, `dashboard/list_recent_tickets`, `dashboard/list_group_lesson_progress`.

**Requêtes de l'espace élève, par écran** (toutes prennent `:user_id` et vérifient l'accès ou la propriété dans le SQL) :

| Écran | Requêtes |
|---|---|
| Tableau de bord | `users/get_student_by_id` (prénom), `dashboard/list_student_courses` (cartes), `dashboard/list_next_steps_by_student` (prochaine étape de chaque cours), `dashboard/get_last_completed_lesson_by_student` (dernière leçon et cours à reprendre), `dashboard/list_recent_activities_by_student` (activité récente, scores des QCM) |
| Parcours de cours | `courses/get_course_by_id_and_user` (description), `progress/get_course_progress_by_course_and_user`, `steps/list_course_journey_by_course_and_user` |
| Mes cours (QCM de chaque carte) | `qcm/list_quiz_steps_by_user` |
| Mes cours, page du cours et lecture de leçon (SCRUM-15) | `progress/list_course_progress_by_user`, `lessons/list_lesson_progress_by_user` (parcours des leçons des cours accessibles), `dashboard/list_next_steps_by_student` (prochaine étape de chaque cours : règle unique du tableau de bord, de « Mes cours » et de la page du cours), `lessons/get_lesson_by_id_and_user`, `courses/get_course_by_id_and_user` (fil d'Ariane), `progress/get_course_progress_by_course_and_user` et `steps/list_course_journey_by_course_and_user` (programme et sommaire), `lessons/insert_lesson_completion` (validation, sans doublon), `assets/get_course_asset_by_stored_name_and_user` (médias) |
| QCM | `qcm/get_quiz_by_id_and_user`, `qcm/list_questions_by_quiz_and_user`, `qcm/list_options_by_quiz_and_user`, `qcm/insert_attempt`, `qcm/get_attempt_in_progress_by_quiz_and_user`, `qcm/list_attempt_answers_by_attempt_and_user` (reprise), `qcm/insert_attempt_answer`, `qcm/delete_attempt_answers_by_attempt_and_question`, `qcm/update_attempt_submission`, `qcm/get_quiz_step_by_id_and_user` (présentation), `qcm/get_attempt_by_id_and_user` (contrôle sous verrou) |
| Résultat QCM | `qcm/get_submitted_attempt_by_id_and_user`, `qcm/get_attempt_by_id_and_user`, `qcm/list_corrections_by_attempt_and_user`, `qcm/get_best_attempt_by_quiz_and_user`, `qcm/list_attempts_by_quiz_and_user` |
| Notifications | `notifications/list_notifications_by_user`, `notifications/get_unread_notification_count_by_user`, `notifications/update_notification_read`, `notifications/update_notifications_read_by_user` |
| Progression et certificats | `progress/list_course_progress_by_user`, `certificates/list_course_certificate_status_by_user` (état de chaque cours), `certificates/list_certificates_by_user`, `certificates/insert_certificate`, `certificates/get_certificate_by_id_and_user` (PDF) |
| Mes tickets / Créer un ticket / Détail d'un ticket (SCRUM-38, service `support_tickets`) | `tickets/list_tickets_by_user`, `tickets/insert_ticket`, `tickets/get_ticket_by_id_and_user`, `tickets/list_ticket_messages_by_ticket_and_user`, `tickets/insert_ticket_message` (propriétaire vérifié par `:author_id`) |
| Profil et mot de passe | `users/get_user_by_id`, `users/update_user_password` (voir la règle de l'identifiant de session) ; premier mot de passe : `users/get_user_with_password_hash_by_id`, `users/update_user_first_password` |

**Identifiant de session** : `users/get_user_by_id`, `users/get_user_with_password_hash_by_id`, `users/update_user_password` et `users/update_user_first_password` ne reçoivent que l'`id` de la session (`:id`), jamais une valeur venue de la requête HTTP (URL, formulaire, JSON).

**Requêtes de l'espace professeur, par écran** (SCRUM-37 ; toutes prennent `:user_id`, l'`id` du professeur relu en base, et joignent `teacher_groups` : un groupe qui ne lui est pas attribué n'est jamais lu) :

| Écran | Requêtes |
|---|---|
| Tableau de bord | `dashboard/get_dashboard_summary_by_teacher`, `results/list_recent_results_by_teacher`, `dashboard/list_group_progress_by_teacher`, `groups/list_groups_by_teacher` |
| Mes groupes / Cours suivis | `groups/list_groups_with_student_count_by_teacher` (Mes groupes), `groups/list_groups_by_teacher`, `courses/list_group_courses_by_teacher`, `dashboard/list_group_progress_by_teacher` |
| Mes élèves | `groups/list_groups_by_teacher` (filtre `?groupe=` contrôlé), `progress/list_student_progress_by_teacher` |
| Résultats | `results/list_results_by_teacher` |
| Import d'un cours | celles de l'import administrateur ; groupes autorisés lus par `groups/list_groups_by_teacher` |
| Mes tickets | `tickets/list_tickets_by_user`, `tickets/insert_ticket`, `tickets/insert_ticket_message`, `tickets/get_ticket_by_id_and_user`, `tickets/list_ticket_messages_by_ticket_and_user` |

### Vues de l'espace élève

Chaque règle de l'espace élève et de la correction est écrite une seule fois, dans une vue ; les requêtes lisent ces vues au lieu de recopier la règle.

| Vue | Une ligne par | Règle |
|---|---|---|
| `open_group_courses` | Groupe × cours ouvert | Cours attribué au groupe, publié (`is_published = 1`) et ouvert (`available_at` vide ou passée), avec `opening_notified_at` |
| `student_courses` | Élève × cours accessible | Les cours ouverts à son groupe (`open_group_courses`). Toute règle d'accès élève passe par cette vue |
| `student_course_steps` | Élève × bloc de ses cours accessibles | `is_done` : leçon terminée ou QCM réussi par au moins une tentative soumise. `is_open` : tous les blocs de position inférieure sont faits. `is_final_quiz` : QCM du bloc de plus grande position. `can_start_attempt` (QCM seulement) : bloc ouvert, aucune tentative en cours, et QCM repassable ou jamais soumis |
| `attempt_question_results` | Tentative × question de son QCM | `is_question_correct` : toutes les bonnes réponses cochées et aucune mauvaise (tout ou rien) ; une question sans réponse est ratée |
| `student_special_lessons` | Élève × leçon spéciale de ses cours accessibles | `best_final_score_percent` : meilleur score soumis au QCM final. `is_unlocked` : rattrapage si ce score est `< unlock_threshold`, bonus s'il est `>= unlock_threshold`, ou leçon déjà terminée |
| `student_course_progress` | Élève × cours accessible | `progress_percent` = arrondi de 100 × blocs faits ÷ blocs du cours (0 sans bloc) ; `is_completed` quand tous les blocs sont faits. Les leçons spéciales ne comptent pas |
| `student_quiz_results` | Élève × QCM de ses cours accessibles | `status`, du plus prioritaire au moins prioritaire : `passed` (au moins une tentative soumise réussie), `in_progress` (une tentative commencée, non soumise), `failed` (des tentatives soumises, aucune réussie), `not_started` (aucune tentative) ; le Python les traduit en « Réussi », « En cours », « Échoué », « Non commencé ». Aussi `best_score_percent`, `last_submitted_at`, `submitted_attempt_count`, `student_public_id` |

`:search` (requêtes `results/`, `progress/list_course_progress_by_user`, `users/list_users`) cherche avec `LIKE` (insensible à la casse pour les lettres sans accent ; `%` et `_` restent des jokers).

**File d'envoi des notifications** (e-mail, Discord…) : aucun consommateur depuis le 29/11 (envoi externe désactivé, doc technique §6.8). Prévue ainsi : une tâche Python planifiée lit `notifications/list_unpushed_notifications`, envoie chaque notification par le canal externe, puis appelle `notifications/update_notification_pushed`. Ce marquage ne vaut qu'une fois (0 ligne si la notification est déjà envoyée), ce qui évite un double envoi si deux tâches tournent en même temps.

**Annonce d'ouverture** : `announce_open_courses` (`services/administration.py`) lit `courses/list_group_courses_to_announce` (cours publiés, ouverts et pas encore annoncés au groupe), crée les notifications `new_course` avec `notifications/insert_new_course_notifications_by_group_and_course`, puis appelle `courses/update_group_course_opening_notified`, dans la même transaction. Elle est appelée à la publication, à l'association et au changement de date d'un cours, par la commande `flask announce-openings` et au chargement du tableau de bord et des notifications de l'élève ; rappelée, elle ne crée aucun doublon. Repousser la date d'ouverture dans le futur (`courses/update_group_course_availability`) annule l'annonce : le cours sera annoncé à sa nouvelle date, sans doublon pour un élève déjà prévenu.

**Dupliquer un cours** : `courses/insert_course_copy` crée la copie en brouillon, puis le Python relit le cours avec les requêtes admin (`lessons/list_lessons_by_course`, `qcm/list_quizzes_by_course`, `qcm/list_questions_by_quiz`, `qcm/list_options_with_is_correct_by_quiz`, `steps/list_course_steps_by_course`, `assets/list_course_assets_by_course`) et réinsère chaque élément dans la copie, dans une transaction ; chaque fichier est copié sur le disque sous un nouveau nom aléatoire.

Réordonner un cours : dans une transaction, `steps/delete_course_steps_by_course` puis un `steps/insert_course_step` par bloc. Réimporter un cours : dans une transaction, ses blocs, puis pour chaque QCM `qcm/delete_options_by_quiz` et `qcm/delete_questions_by_quiz`, puis `qcm/delete_quizzes_by_course`, `lessons/delete_lessons_by_course` et `assets/delete_course_assets_by_course` ; les clés étrangères refusent la suppression dès qu'une leçon est terminée ou qu'une tentative existe.

Les noms de colonnes sont en anglais et en `snake_case` (`first_name`, `group_id`, `must_change_password`…). Le niveau d'un utilisateur est la colonne `level` (0 élève, 1 professeur, 2 administrateur). La liste complète des tables est dans la [documentation technique, §6](../docs/documentation-technique.md#6-modèle-de-données).

## Mots de passe

Seul le hash est stocké (`users.password_hash`), jamais le mot de passe lui-même. Le hash se calcule dans le code Python avec `werkzeug.security.generate_password_hash`, avant d'appeler `users/insert_user`, `users/update_user_password` ou `users/update_user_first_password`. La vérification se fait avec `check_password_hash`. Voir [documentation technique, §4.4](../docs/documentation-technique.md#44-mots-de-passe).

## Rappels SQLite

- `PRAGMA foreign_keys = ON` : désactivé par défaut à chaque connexion, mais déjà activé par `get_connection` (il n'est donc pas dans le fichier de schéma).
- Booléens en `INTEGER` (0 / 1), dates en `TEXT` au format `AAAA-MM-JJ HH:MM:SS` (en UTC quand c'est `CURRENT_TIMESTAMP` qui les remplit).
- SQLite est le moteur utilisé : privilégier du SQL standard pour faciliter une migration éventuelle.

Détails : [documentation technique, §4.2](../docs/documentation-technique.md#42-requêtes-sql-et-sqlite).
