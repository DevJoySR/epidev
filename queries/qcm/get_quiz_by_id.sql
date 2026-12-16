-- Retourne un QCM avec son titre, son seuil de réussite et s'il est repassable, sans contrôle d'accès (admin seulement).
SELECT id, course_id, title, pass_threshold, is_retakable
FROM quizzes
WHERE id = :id;
