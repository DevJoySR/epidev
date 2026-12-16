-- Liste les leçons des cours accessibles à un élève, avec leur état et leur disponibilité.
SELECT *
FROM (
    SELECT
        step.course_id,
        step.lesson_id AS id,
        step.position,
        step.title,
        step.is_done AS is_completed,
        step.is_open,
        'normal' AS kind
    FROM student_course_steps AS step
    WHERE step.user_id = :user_id
      AND step.step_type = 'lesson'

    UNION ALL

    SELECT
        special.course_id,
        special.lesson_id AS id,
        NULL AS position,
        special.title,
        special.is_done AS is_completed,
        special.is_unlocked AS is_open,
        special.kind
    FROM student_special_lessons AS special
    WHERE special.user_id = :user_id
      AND special.is_unlocked = 1
) AS lesson_progress
ORDER BY course_id, position IS NULL, position;
