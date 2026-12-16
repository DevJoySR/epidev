-- Historique d'un élève : toutes ses tentatives soumises, avec le cours, le QCM, le score, la réussite et le seuil figés à la soumission, de la plus récente à la plus ancienne.
SELECT a.id, c.id AS course_id, c.title AS course_title, q.id AS quiz_id, q.title AS quiz_title,
       a.score_percent, a.passed, a.pass_threshold_at_submission, a.submitted_at
FROM attempts a
JOIN quizzes q ON q.id = a.quiz_id
JOIN courses c ON c.id = q.course_id
WHERE a.user_id = :user_id AND a.submitted_at IS NOT NULL
ORDER BY a.submitted_at DESC, a.id DESC;
