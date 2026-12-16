-- Retourne la prochaine étape accessible non terminée de chaque cours étudiant.
-- lesson_kind : NULL pour un bloc du parcours, « bonus » ou « remedial » pour une leçon spéciale.
WITH available_steps AS (
    SELECT
        user_id,
        course_id,
        position,
        step_type,
        lesson_id,
        quiz_id,
        title,
        NULL AS lesson_kind
    FROM student_course_steps
    WHERE user_id = :user_id AND is_open = 1 AND is_done = 0

    UNION ALL

    SELECT
        user_id,
        course_id,
        NULL AS position,
        'lesson' AS step_type,
        lesson_id,
        NULL AS quiz_id,
        title,
        kind AS lesson_kind
    FROM student_special_lessons
    WHERE user_id = :user_id AND is_unlocked = 1 AND is_done = 0
),
ranked_steps AS (
    SELECT
        available_steps.*,
        ROW_NUMBER() OVER (
            PARTITION BY available_steps.course_id
            ORDER BY
                available_steps.position IS NULL,
                available_steps.position,
                available_steps.step_type
        ) AS step_rank
    FROM available_steps
)
SELECT
    ranked_steps.course_id,
    courses.title AS course_title,
    ranked_steps.step_type,
    ranked_steps.lesson_id,
    ranked_steps.quiz_id,
    ranked_steps.lesson_kind,
    ranked_steps.title AS step_title
FROM ranked_steps
JOIN courses ON courses.id = ranked_steps.course_id
WHERE ranked_steps.step_rank = 1
ORDER BY courses.title;
