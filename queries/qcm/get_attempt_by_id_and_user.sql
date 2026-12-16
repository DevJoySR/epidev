-- Retourne une tentative de QCM seulement si elle appartient à cet élève (espace élève).
SELECT id, user_id, quiz_id, started_at, submitted_at, score_percent, passed, pass_threshold_at_submission
FROM attempts
WHERE id = :id AND user_id = :user_id;
