-- Crée les 19 tables de la base EpiDev, leurs index, les triggers d'intégrité et les vues (init-db, peut être relancé sans danger).

-- Booléens en INTEGER 0/1, dates en TEXT 'AAAA-MM-JJ HH:MM:SS' (UTC, comparables à CURRENT_TIMESTAMP).
CREATE TABLE IF NOT EXISTS user_groups (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS users (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    public_id            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),  -- identifiant aléatoire à afficher dans les URL et le HTML, jamais id
    email                TEXT NOT NULL UNIQUE COLLATE NOCASE,  -- Emma@x.eu = emma@x.eu
    first_name           TEXT NOT NULL,
    last_name            TEXT NOT NULL,
    password_hash        TEXT NOT NULL,
    level                INTEGER NOT NULL DEFAULT 0 CHECK (level IN (0, 1, 2)),  -- 0 élève, 1 prof, 2 admin
    group_id             INTEGER REFERENCES user_groups(id),
    must_change_password INTEGER NOT NULL DEFAULT 1 CHECK (must_change_password IN (0, 1)),
    created_at           TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (level = 0 OR group_id IS NULL)  -- seul un élève a un groupe
);

-- Groupes suivis par chaque professeur.
CREATE TABLE IF NOT EXISTS teacher_groups (
    user_id  INTEGER NOT NULL REFERENCES users(id),
    group_id INTEGER NOT NULL REFERENCES user_groups(id),
    PRIMARY KEY (user_id, group_id)
);

CREATE TABLE IF NOT EXISTS courses (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    description  TEXT,
    category     TEXT,  -- ex. FRONT-END, PROGRAMMATION
    is_published INTEGER NOT NULL DEFAULT 0 CHECK (is_published IN (0, 1)),  -- 0 : brouillon, jamais visible par les élèves
    created_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Cours attribués à chaque groupe.
CREATE TABLE IF NOT EXISTS group_courses (
    group_id            INTEGER NOT NULL REFERENCES user_groups(id),
    course_id           INTEGER NOT NULL REFERENCES courses(id),
    available_at        TEXT,  -- ouverture du cours pour ce groupe ; NULL : tout de suite
    opening_notified_at TEXT,  -- ouverture annoncée aux élèves du groupe ; NULL : pas encore
    PRIMARY KEY (group_id, course_id)
);

-- Leçon normale (bloc du parcours) ou leçon spéciale (rattrapage, bonus), affichée après le QCM final.
CREATE TABLE IF NOT EXISTS lessons (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id        INTEGER NOT NULL REFERENCES courses(id),
    title            TEXT NOT NULL,
    html_content     TEXT NOT NULL,
    kind             TEXT NOT NULL DEFAULT 'normal' CHECK (kind IN ('normal', 'remedial', 'bonus')),
    unlock_threshold INTEGER CHECK (unlock_threshold BETWEEN 0 AND 100),  -- % du QCM final qui débloque une leçon spéciale
    UNIQUE (course_id, id),  -- cible de la clé étrangère de course_steps
    CHECK ((kind = 'normal') = (unlock_threshold IS NULL))
);

CREATE TABLE IF NOT EXISTS quizzes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id      INTEGER NOT NULL REFERENCES courses(id),
    title          TEXT NOT NULL,
    pass_threshold INTEGER NOT NULL DEFAULT 70 CHECK (pass_threshold BETWEEN 0 AND 100),  -- % minimum pour réussir
    is_retakable   INTEGER NOT NULL DEFAULT 1 CHECK (is_retakable IN (0, 1)),  -- 0 : plus de tentative après une tentative soumise
    UNIQUE (course_id, id)  -- cible de la clé étrangère de course_steps
);

-- Fichiers d'un cours (feuille de style, images, vidéos), stockés sur le disque sous un nom aléatoire choisi par le Python.
CREATE TABLE IF NOT EXISTS course_assets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id   INTEGER NOT NULL REFERENCES courses(id),
    kind        TEXT NOT NULL CHECK (kind IN ('stylesheet', 'image', 'video')),
    file_name   TEXT NOT NULL,  -- nom d'origine, cité par le HTML du cours
    stored_name TEXT NOT NULL UNIQUE,
    mime_type   TEXT NOT NULL,
    size_bytes  INTEGER NOT NULL CHECK (size_bytes >= 0),
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (course_id, file_name)
);

-- Ordre d'un cours (seule source de l'ordre) : chaque bloc est une leçon normale ou un QCM de ce cours.
CREATE TABLE IF NOT EXISTS course_steps (
    course_id INTEGER NOT NULL REFERENCES courses(id),
    position  INTEGER NOT NULL CHECK (position >= 1),
    lesson_id INTEGER UNIQUE,
    quiz_id   INTEGER UNIQUE,
    PRIMARY KEY (course_id, position),
    CHECK ((lesson_id IS NULL) <> (quiz_id IS NULL)),
    FOREIGN KEY (course_id, lesson_id) REFERENCES lessons(course_id, id),
    FOREIGN KEY (course_id, quiz_id) REFERENCES quizzes(course_id, id)
);

CREATE TABLE IF NOT EXISTS questions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id      INTEGER NOT NULL REFERENCES quizzes(id),
    position     INTEGER NOT NULL,
    text         TEXT NOT NULL,
    code_snippet TEXT,
    is_multiple  INTEGER NOT NULL DEFAULT 0 CHECK (is_multiple IN (0, 1)),  -- 0 : une seule bonne réponse, une seule réponse cochée
    lesson_id    INTEGER REFERENCES lessons(id),  -- leçon du même cours dont vient la question (facultatif)
    UNIQUE (quiz_id, position)
);

CREATE TABLE IF NOT EXISTS options (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES questions(id),
    position    INTEGER NOT NULL,
    text        TEXT NOT NULL,
    is_correct  INTEGER NOT NULL DEFAULT 0 CHECK (is_correct IN (0, 1)),  -- ne jamais envoyer au navigateur
    UNIQUE (question_id, position),
    UNIQUE (question_id, id)  -- cible de la clé étrangère de attempt_answers
);

-- Une ligne = une leçon terminée par un élève.
CREATE TABLE IF NOT EXISTS lesson_completions (
    user_id      INTEGER NOT NULL REFERENCES users(id),
    lesson_id    INTEGER NOT NULL REFERENCES lessons(id),
    completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, lesson_id)
);

-- En cours : submitted_at, score_percent et passed sont vides ; soumise : les trois sont remplis. Au plus une tentative en cours par élève et par QCM.
CREATE TABLE IF NOT EXISTS attempts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    quiz_id       INTEGER NOT NULL REFERENCES quizzes(id),
    started_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    submitted_at  TEXT,
    score_percent REAL CHECK (score_percent BETWEEN 0 AND 100),
    passed        INTEGER CHECK (passed IN (0, 1)),
    pass_threshold_at_submission INTEGER CHECK (pass_threshold_at_submission BETWEEN 0 AND 100),
    CHECK ((submitted_at IS NULL) = (score_percent IS NULL)
       AND (submitted_at IS NULL) = (passed IS NULL)
       AND (submitted_at IS NULL) = (pass_threshold_at_submission IS NULL))
);

CREATE TABLE IF NOT EXISTS attempt_answers (
    attempt_id  INTEGER NOT NULL REFERENCES attempts(id),
    question_id INTEGER NOT NULL REFERENCES questions(id),
    option_id   INTEGER NOT NULL,
    PRIMARY KEY (attempt_id, question_id, option_id),
    FOREIGN KEY (question_id, option_id) REFERENCES options(question_id, id)  -- le choix appartient à la question
);

CREATE TABLE IF NOT EXISTS certificates (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id   INTEGER NOT NULL REFERENCES users(id),
    course_id INTEGER NOT NULL REFERENCES courses(id),
    issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    final_score_percent INTEGER CHECK (final_score_percent BETWEEN 0 AND 100),  -- meilleur score au QCM final à la délivrance, figé
    UNIQUE (user_id, course_id)
);

CREATE TABLE IF NOT EXISTS tickets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    subject     TEXT NOT NULL,
    category    TEXT,
    status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'resolved')),
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    resolved_at TEXT,
    archived_at TEXT,
    CHECK (status = 'active' OR resolved_at IS NOT NULL)  -- un ticket résolu a une date de résolution
);

CREATE TABLE IF NOT EXISTS ticket_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id  INTEGER NOT NULL REFERENCES tickets(id),
    author_id  INTEGER NOT NULL REFERENCES users(id),
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS notifications (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER NOT NULL REFERENCES users(id),
    related_course_id INTEGER REFERENCES courses(id),
    type              TEXT NOT NULL CHECK (type IN ('new_course', 'schedule_change', 'quiz_added', 'quiz_passed', 'ticket_reply', 'certificate')),
    title             TEXT NOT NULL,
    message           TEXT,
    is_read           INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at        TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    pushed_at         TEXT  -- envoi par le canal externe (e-mail, Discord…) ; NULL : pas encore envoyée
);

-- Limiteur de la connexion : clés HMAC de la source (réseau, ou appareil connu par son cookie signé) et de l'adresse e-mail.
-- Jamais d'adresse IP, d'e-mail ni de mot de passe en clair. Dates : horodatages Unix en secondes (REAL), donnés par l'application.
CREATE TABLE IF NOT EXISTS login_failures (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key  TEXT NOT NULL,
    account_key TEXT NOT NULL,
    failed_at   REAL NOT NULL  -- échec, ou tentative en cours de vérification (effacée si le mot de passe est bon)
);

CREATE INDEX IF NOT EXISTS idx_users_group_id ON users(group_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_lessons_one_special_kind_per_course ON lessons(course_id, kind) WHERE kind <> 'normal';  -- au plus un rattrapage et un bonus par cours
DROP INDEX IF EXISTS idx_options_one_correct_per_question;  -- remplacé par les triggers des choix (questions à choix multiples)
CREATE INDEX IF NOT EXISTS idx_attempts_user_id ON attempts(user_id);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz_id ON attempts(quiz_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_attempts_one_in_progress ON attempts(user_id, quiz_id) WHERE submitted_at IS NULL;  -- jamais deux tentatives en cours
CREATE INDEX IF NOT EXISTS idx_lesson_completions_lesson_id ON lesson_completions(lesson_id);
CREATE INDEX IF NOT EXISTS idx_group_courses_course_id ON group_courses(course_id);
CREATE INDEX IF NOT EXISTS idx_certificates_course_id ON certificates(course_id);
CREATE INDEX IF NOT EXISTS idx_tickets_user_id ON tickets(user_id);
CREATE INDEX IF NOT EXISTS idx_ticket_messages_ticket_id ON ticket_messages(ticket_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user_id ON notifications(user_id);
CREATE INDEX IF NOT EXISTS idx_notifications_unpushed ON notifications(created_at, id) WHERE pushed_at IS NULL;  -- file d'envoi
CREATE INDEX IF NOT EXISTS idx_login_failures_source_key_account_key ON login_failures(source_key, account_key, failed_at);  -- couple, et source seule par préfixe
CREATE INDEX IF NOT EXISTS idx_login_failures_account_key ON login_failures(account_key, failed_at);
CREATE INDEX IF NOT EXISTS idx_login_failures_failed_at ON login_failures(failed_at);  -- nettoyage des échecs expirés

-- Une leçon spéciale reste hors du parcours : un bloc ne peut pas la désigner (réordonner = supprimer puis réinsérer les blocs).
CREATE TRIGGER IF NOT EXISTS trg_course_steps_refuse_special_lesson
BEFORE INSERT ON course_steps
WHEN NEW.lesson_id IS NOT NULL AND (SELECT kind FROM lessons WHERE id = NEW.lesson_id) <> 'normal'
BEGIN
    SELECT RAISE(ABORT, 'a course step cannot reference a special lesson');
END;

-- Une question ne peut venir que d'une leçon du cours de son QCM.
CREATE TRIGGER IF NOT EXISTS trg_questions_refuse_lesson_of_another_course
BEFORE INSERT ON questions
WHEN NEW.lesson_id IS NOT NULL
 AND (SELECT course_id FROM lessons WHERE id = NEW.lesson_id) IS NOT (SELECT course_id FROM quizzes WHERE id = NEW.quiz_id)
BEGIN
    SELECT RAISE(ABORT, 'a question cannot come from a lesson of another course');
END;

-- Une question à choix unique a une seule bonne réponse (à l'insertion d'un choix comme à sa modification).
CREATE TRIGGER IF NOT EXISTS trg_options_refuse_second_correct_answer
BEFORE INSERT ON options
WHEN NEW.is_correct = 1
 AND (SELECT is_multiple FROM questions WHERE id = NEW.question_id) = 0
 AND EXISTS (SELECT 1 FROM options WHERE question_id = NEW.question_id AND is_correct = 1)
BEGIN
    SELECT RAISE(ABORT, 'a single-choice question cannot have two correct answers');
END;

CREATE TRIGGER IF NOT EXISTS trg_options_refuse_second_correct_answer_on_update
BEFORE UPDATE OF is_correct ON options
WHEN NEW.is_correct = 1 AND OLD.is_correct = 0
 AND (SELECT is_multiple FROM questions WHERE id = NEW.question_id) = 0
 AND EXISTS (SELECT 1 FROM options WHERE question_id = NEW.question_id AND is_correct = 1 AND id <> NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'a single-choice question cannot have two correct answers');
END;

-- Les vues sont recréées à chaque init-db ; chacune donne la seule définition d'une règle de l'espace élève.
DROP VIEW IF EXISTS student_course_results;
DROP VIEW IF EXISTS student_quiz_results;
DROP VIEW IF EXISTS student_course_progress;
DROP VIEW IF EXISTS student_special_lessons;
DROP VIEW IF EXISTS student_course_steps;
DROP VIEW IF EXISTS student_courses;
DROP VIEW IF EXISTS open_group_courses;
DROP VIEW IF EXISTS attempt_question_results;

-- Cours ouverts à chaque groupe : attribués, publiés et dont la date d'ouverture est vide ou passée.
CREATE VIEW open_group_courses AS
SELECT gc.group_id, gc.course_id, gc.available_at, gc.opening_notified_at
FROM group_courses gc
JOIN courses c ON c.id = gc.course_id
WHERE c.is_published = 1
  AND (gc.available_at IS NULL OR gc.available_at <= CURRENT_TIMESTAMP);

-- Cours accessibles à chaque élève : les cours ouverts à son groupe.
CREATE VIEW student_courses AS
SELECT u.id AS user_id, u.group_id, ogc.course_id, ogc.available_at
FROM users u
JOIN open_group_courses ogc ON ogc.group_id = u.group_id
WHERE u.level = 0;

-- Résultat de chaque question pour chaque tentative : réussie seulement si toutes ses bonnes réponses et aucune mauvaise sont cochées.
CREATE VIEW attempt_question_results AS
SELECT a.id AS attempt_id, a.user_id, a.quiz_id, a.submitted_at, q.id AS question_id,
       EXISTS (SELECT 1 FROM attempt_answers aa WHERE aa.attempt_id = a.id AND aa.question_id = q.id)
       AND NOT EXISTS (SELECT 1 FROM options o
                       WHERE o.question_id = q.id AND o.is_correct = 1
                         AND NOT EXISTS (SELECT 1 FROM attempt_answers aa
                                         WHERE aa.attempt_id = a.id AND aa.question_id = q.id AND aa.option_id = o.id))
       AND NOT EXISTS (SELECT 1 FROM attempt_answers aa
                       JOIN options o ON o.id = aa.option_id
                       WHERE aa.attempt_id = a.id AND aa.question_id = q.id AND o.is_correct = 0) AS is_question_correct
FROM attempts a
JOIN questions q ON q.quiz_id = a.quiz_id;

-- Blocs des cours accessibles : un bloc est fait (leçon terminée, QCM réussi) et ouvert quand tous les blocs précédents sont faits ;
-- un QCM peut être commencé s'il est ouvert, sans tentative en cours, et repassable ou jamais soumis.
CREATE VIEW student_course_steps AS
WITH step_states AS (
    SELECT sc.user_id, cs.course_id, cs.position,
           CASE WHEN cs.lesson_id IS NOT NULL THEN 'lesson' ELSE 'quiz' END AS step_type,
           cs.lesson_id, cs.quiz_id, COALESCE(l.title, q.title) AS title,
           cs.quiz_id IS NOT NULL
               AND cs.position = (SELECT MAX(last_step.position) FROM course_steps last_step
                                  WHERE last_step.course_id = cs.course_id) AS is_final_quiz,
           CASE
               WHEN cs.lesson_id IS NOT NULL
                   THEN EXISTS (SELECT 1 FROM lesson_completions lc
                                WHERE lc.lesson_id = cs.lesson_id AND lc.user_id = sc.user_id)
               ELSE EXISTS (SELECT 1 FROM attempts a
                            WHERE a.quiz_id = cs.quiz_id AND a.user_id = sc.user_id AND a.passed = 1)
           END AS is_done
    FROM student_courses sc
    JOIN course_steps cs ON cs.course_id = sc.course_id
    LEFT JOIN lessons l ON l.id = cs.lesson_id
    LEFT JOIN quizzes q ON q.id = cs.quiz_id
)
SELECT user_id, course_id, position, step_type, lesson_id, quiz_id, title, is_final_quiz, is_done, is_open,
       CASE
           WHEN quiz_id IS NULL THEN NULL
           ELSE is_open = 1
                AND NOT EXISTS (SELECT 1 FROM attempts a
                                WHERE a.quiz_id = opened_steps.quiz_id AND a.user_id = opened_steps.user_id
                                  AND a.submitted_at IS NULL)
                AND ((SELECT is_retakable FROM quizzes WHERE id = opened_steps.quiz_id) = 1
                     OR NOT EXISTS (SELECT 1 FROM attempts a
                                    WHERE a.quiz_id = opened_steps.quiz_id AND a.user_id = opened_steps.user_id
                                      AND a.submitted_at IS NOT NULL))
       END AS can_start_attempt
FROM (
    SELECT user_id, course_id, position, step_type, lesson_id, quiz_id, title, is_final_quiz, is_done,
           COALESCE(MIN(is_done) OVER (PARTITION BY user_id, course_id ORDER BY position
                                       ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 1) AS is_open
    FROM step_states
) AS opened_steps;

-- Leçons spéciales des cours accessibles, débloquées d'après le meilleur score soumis au QCM final, ou déjà terminées.
CREATE VIEW student_special_lessons AS
WITH special_lessons AS (
    SELECT sc.user_id, l.course_id, l.id AS lesson_id, l.title, l.kind, l.unlock_threshold,
           (SELECT MAX(a.score_percent)
            FROM student_course_steps final_step
            JOIN attempts a ON a.quiz_id = final_step.quiz_id AND a.user_id = final_step.user_id
            WHERE final_step.user_id = sc.user_id AND final_step.course_id = l.course_id
              AND final_step.is_final_quiz = 1 AND a.submitted_at IS NOT NULL) AS best_final_score_percent,
           EXISTS (SELECT 1 FROM lesson_completions lc
                   WHERE lc.lesson_id = l.id AND lc.user_id = sc.user_id) AS is_done
    FROM student_courses sc
    JOIN lessons l ON l.course_id = sc.course_id AND l.kind <> 'normal'
)
SELECT user_id, course_id, lesson_id, title, kind, unlock_threshold, best_final_score_percent,
       CASE
           WHEN is_done = 1 THEN 1
           WHEN best_final_score_percent IS NULL THEN 0
           WHEN kind = 'remedial' THEN best_final_score_percent < unlock_threshold
           ELSE best_final_score_percent >= unlock_threshold
       END AS is_unlocked,
       is_done
FROM special_lessons;

-- Avancement de chaque élève dans chaque cours accessible : blocs faits / blocs du cours (les leçons spéciales ne comptent pas).
CREATE VIEW student_course_progress AS
WITH step_counts AS (
    SELECT sc.user_id, sc.group_id, sc.course_id, c.title AS course_title, c.category,
           COUNT(st.position) AS step_count,
           COALESCE(SUM(st.is_done), 0) AS done_step_count,
           COALESCE(SUM(st.step_type = 'lesson'), 0) AS lesson_count,
           COALESCE(SUM(st.step_type = 'lesson' AND st.is_done = 1), 0) AS completed_lesson_count,
           COALESCE(SUM(st.step_type = 'quiz'), 0) AS quiz_count,
           COALESCE(SUM(st.step_type = 'quiz' AND st.is_done = 1), 0) AS passed_quiz_count,
           (SELECT MAX(lc.completed_at)
            FROM course_steps cs
            JOIN lesson_completions lc ON lc.lesson_id = cs.lesson_id
            WHERE cs.course_id = sc.course_id AND lc.user_id = sc.user_id) AS last_completed_at
    FROM student_courses sc
    JOIN courses c ON c.id = sc.course_id
    LEFT JOIN student_course_steps st ON st.user_id = sc.user_id AND st.course_id = sc.course_id
    GROUP BY sc.user_id, sc.group_id, sc.course_id, c.title, c.category
)
SELECT user_id, group_id, course_id, course_title, category, step_count, done_step_count,
       lesson_count, completed_lesson_count, quiz_count, passed_quiz_count, last_completed_at,
       CASE WHEN step_count = 0 THEN 0
            ELSE CAST(ROUND(100.0 * done_step_count / step_count) AS INTEGER) END AS progress_percent,
       step_count > 0 AND done_step_count = step_count AS is_completed
FROM step_counts;

-- Résultat de chaque élève à chaque QCM de ses cours accessibles (statut par priorité : passed, in_progress, failed, not_started).
CREATE VIEW student_quiz_results AS
WITH quiz_attempts AS (
    SELECT st.user_id, st.course_id, st.position AS quiz_position, st.quiz_id, st.title AS quiz_title, st.is_final_quiz,
           MAX(CASE WHEN a.passed = 1 THEN 1 ELSE 0 END) AS has_passed_attempt,
           MAX(CASE WHEN a.id IS NOT NULL AND a.submitted_at IS NULL THEN 1 ELSE 0 END) AS has_attempt_in_progress,
           COUNT(a.submitted_at) AS submitted_attempt_count,
           MAX(a.score_percent) AS best_score_percent,
           MAX(a.submitted_at) AS last_submitted_at
    FROM student_course_steps st
    LEFT JOIN attempts a ON a.quiz_id = st.quiz_id AND a.user_id = st.user_id
    WHERE st.step_type = 'quiz'
    GROUP BY st.user_id, st.course_id, st.position, st.quiz_id, st.title, st.is_final_quiz
)
SELECT u.id AS student_id, u.public_id AS student_public_id, u.first_name, u.last_name, u.email,
       g.id AS group_id, g.name AS group_name, c.id AS course_id, c.title AS course_title,
       qa.quiz_position, qa.quiz_id, qa.quiz_title, qa.is_final_quiz, q.pass_threshold,
       CASE
           WHEN qa.has_passed_attempt = 1 THEN 'passed'
           WHEN qa.has_attempt_in_progress = 1 THEN 'in_progress'
           WHEN qa.submitted_attempt_count > 0 THEN 'failed'
           ELSE 'not_started'
       END AS status,
       qa.best_score_percent, qa.last_submitted_at, qa.submitted_attempt_count
FROM quiz_attempts qa
JOIN users u ON u.id = qa.user_id
JOIN user_groups g ON g.id = u.group_id
JOIN courses c ON c.id = qa.course_id
JOIN quizzes q ON q.id = qa.quiz_id;
