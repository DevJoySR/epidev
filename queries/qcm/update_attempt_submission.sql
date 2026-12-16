-- Soumet la tentative en cours d'un élève : score (questions réussies ÷ questions, arrondi), réussite et seuil du QCM calculés et figés une seule fois (0 ligne sinon).
UPDATE attempts
SET submitted_at = CURRENT_TIMESTAMP,
    score_percent = (SELECT ROUND(100.0 * SUM(r.is_question_correct) / COUNT(*))
                     FROM attempt_question_results r
                     WHERE r.attempt_id = attempts.id),
    passed = (SELECT ROUND(100.0 * SUM(r.is_question_correct) / COUNT(*)) >= q.pass_threshold
              FROM attempt_question_results r
              JOIN quizzes q ON q.id = r.quiz_id
              WHERE r.attempt_id = attempts.id),
    pass_threshold_at_submission = (SELECT pass_threshold FROM quizzes WHERE id = attempts.quiz_id)
WHERE id = :id
  AND user_id = :user_id
  AND submitted_at IS NULL
  AND EXISTS (SELECT 1 FROM questions WHERE quiz_id = attempts.quiz_id);
