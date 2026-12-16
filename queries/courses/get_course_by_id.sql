-- Retourne un cours à partir de son identifiant, avec son état de publication, sans contrôle d'accès (admin et professeur).
SELECT id, title, description, category, is_published, created_at
FROM courses
WHERE id = :id;
