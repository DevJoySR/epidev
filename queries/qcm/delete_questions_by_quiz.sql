-- Supprime les questions d'un QCM (réimport) ; refusé si des réponses existent.
DELETE FROM questions
WHERE quiz_id = :quiz_id;
