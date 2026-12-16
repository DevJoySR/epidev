-- Retourne une leçon avec son contenu HTML, son type et son seuil de déblocage, sans contrôle d'accès (aperçu, brouillon ; admin seulement).
SELECT id, course_id, title, html_content, kind, unlock_threshold
FROM lessons
WHERE id = :id;
