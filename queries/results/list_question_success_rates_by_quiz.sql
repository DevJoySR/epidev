-- Liste les questions d'un QCM avec la leçon dont elles viennent et leur taux de réussite sur les tentatives soumises (NULL sans tentative ; écran admin).
SELECT q.id AS question_id, q.position, q.text, q.is_multiple, q.lesson_id, l.title AS lesson_title,
       COUNT(r.attempt_id) AS submitted_attempt_count,
       CASE WHEN COUNT(r.attempt_id) = 0 THEN NULL
            ELSE CAST(ROUND(100.0 * SUM(r.is_question_correct) / COUNT(r.attempt_id)) AS INTEGER) END AS success_percent
FROM questions q
LEFT JOIN lessons l ON l.id = q.lesson_id
LEFT JOIN attempt_question_results r ON r.question_id = q.id AND r.submitted_at IS NOT NULL
WHERE q.quiz_id = :quiz_id
GROUP BY q.id, q.position, q.text, q.is_multiple, q.lesson_id, l.title
ORDER BY q.position;
