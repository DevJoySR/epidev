-- Modifie le seuil de réussite d'un QCM (0 à 100) ; les tentatives déjà soumises gardent leur résultat.
UPDATE quizzes
SET pass_threshold = :pass_threshold
WHERE id = :id;
