-- Retourne la tentative en cours (non soumise) la plus récente d'un élève à un QCM, pour la reprendre.
SELECT id, started_at
FROM attempts
WHERE quiz_id = :quiz_id AND user_id = :user_id AND submitted_at IS NULL
ORDER BY started_at DESC, id DESC
LIMIT 1;
