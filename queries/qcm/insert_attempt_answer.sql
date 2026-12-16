-- Coche un choix pour une tentative en cours de cet élève : choix d'une question de ce QCM, un seul par question à choix unique (0 ligne sinon).
INSERT INTO attempt_answers (attempt_id, question_id, option_id)
SELECT a.id, q.id, o.id
FROM attempts a
JOIN questions q ON q.quiz_id = a.quiz_id AND q.id = :question_id
JOIN options o ON o.question_id = q.id AND o.id = :option_id
WHERE a.id = :attempt_id
  AND a.user_id = :user_id
  AND a.submitted_at IS NULL
  AND (q.is_multiple = 1
       OR NOT EXISTS (SELECT 1 FROM attempt_answers aa WHERE aa.attempt_id = a.id AND aa.question_id = q.id))
ON CONFLICT DO NOTHING;
