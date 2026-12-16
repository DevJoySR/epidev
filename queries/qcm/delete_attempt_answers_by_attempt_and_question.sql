-- Efface les choix cochés pour une question, pour changer sa réponse avant de soumettre (0 ligne si la tentative est soumise ou n'est pas à cet élève).
DELETE FROM attempt_answers
WHERE attempt_id = :attempt_id
  AND question_id = :question_id
  AND EXISTS (SELECT 1 FROM attempts a
              WHERE a.id = :attempt_id AND a.user_id = :user_id AND a.submitted_at IS NULL);
