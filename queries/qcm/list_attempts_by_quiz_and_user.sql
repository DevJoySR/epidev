-- Liste les tentatives d'un élève à un QCM, de la plus récente à la plus ancienne (historique).
SELECT id, started_at, submitted_at, score_percent, passed, pass_threshold_at_submission
FROM attempts
WHERE quiz_id = :quiz_id AND user_id = :user_id
ORDER BY started_at DESC, id DESC;
