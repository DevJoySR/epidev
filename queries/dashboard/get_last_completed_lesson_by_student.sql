-- Retourne la dernière leçon terminée par un étudiant dans ses cours accessibles, avec son cours (reprise du tableau de bord).
SELECT
    l.course_id,
    l.title AS lesson_title,
    c.title AS course_title,
    p.done_step_count,
    p.step_count
FROM lesson_completions AS lc
JOIN lessons AS l ON l.id = lc.lesson_id
JOIN courses AS c ON c.id = l.course_id
JOIN student_courses AS sc
    ON sc.user_id = lc.user_id
    AND sc.course_id = l.course_id
JOIN student_course_progress AS p
    ON p.user_id = lc.user_id
    AND p.course_id = l.course_id
WHERE lc.user_id = :user_id
ORDER BY lc.completed_at DESC, lc.rowid DESC
LIMIT 1;
