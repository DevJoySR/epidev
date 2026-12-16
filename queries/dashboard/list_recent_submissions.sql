-- Liste les tentatives QCM soumises récemment, de la plus récente à la plus ancienne.
SELECT
    u.first_name,
    u.last_name,
    c.title AS course_title,
    q.title AS quiz_title,
    a.score_percent,
    a.passed,
    a.submitted_at
FROM attempts a
JOIN users u ON u.id = a.user_id
JOIN quizzes q ON q.id = a.quiz_id
JOIN courses c ON c.id = q.course_id
WHERE a.submitted_at IS NOT NULL
ORDER BY a.submitted_at DESC, a.id DESC
LIMIT :limit;
