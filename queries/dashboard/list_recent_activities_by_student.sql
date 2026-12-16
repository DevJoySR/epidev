-- Liste les activités récentes d'un étudiant, avec les scores des QCM soumis.
SELECT
    'lesson' AS activity_type,
    l.title AS activity_title,
    c.title AS course_title,
    lc.completed_at AS activity_date,
    NULL AS score_percent,
    NULL AS passed
FROM lesson_completions AS lc
JOIN lessons AS l ON l.id = lc.lesson_id
JOIN courses AS c ON c.id = l.course_id
JOIN student_courses AS sc
    ON sc.user_id = lc.user_id
    AND sc.course_id = l.course_id
WHERE lc.user_id = :user_id

UNION ALL

SELECT
    CASE
        WHEN a.submitted_at IS NULL THEN 'quiz_started'
        ELSE 'quiz_submitted'
    END AS activity_type,
    q.title AS activity_title,
    c.title AS course_title,
    COALESCE(a.submitted_at, a.started_at) AS activity_date,
    a.score_percent,
    a.passed
FROM attempts AS a
JOIN quizzes AS q ON q.id = a.quiz_id
JOIN courses AS c ON c.id = q.course_id
JOIN student_courses AS sc
    ON sc.user_id = a.user_id
    AND sc.course_id = q.course_id
WHERE a.user_id = :user_id

ORDER BY activity_date DESC, activity_type DESC
LIMIT 5;
