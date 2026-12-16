-- Supprime les choix de toutes les questions d'un QCM (réimport) ; refusé si des réponses existent.
DELETE FROM options
WHERE question_id IN (SELECT id FROM questions WHERE quiz_id = :quiz_id);
