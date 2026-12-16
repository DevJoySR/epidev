-- Retourne la meilleure tentative soumise d'un élève à un QCM : réussie d'abord, puis meilleur score, puis la plus ancienne.
SELECT id, score_percent, passed, pass_threshold_at_submission, submitted_at
FROM attempts
WHERE quiz_id = :quiz_id AND user_id = :user_id AND submitted_at IS NOT NULL
ORDER BY passed DESC, score_percent DESC, submitted_at, id
LIMIT 1;
