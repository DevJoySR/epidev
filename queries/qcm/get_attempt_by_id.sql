-- Retourne une tentative de QCM, sans contrôle du propriétaire (admin seulement).
SELECT id, user_id, quiz_id, started_at, submitted_at, score_percent, passed, pass_threshold_at_submission
FROM attempts
WHERE id = :id;
