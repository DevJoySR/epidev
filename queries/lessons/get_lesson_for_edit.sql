-- Retourne une leçon et son cours pour le formulaire d'édition administrateur.
SELECT id, course_id, title, html_content, kind, unlock_threshold
FROM lessons
WHERE id = :id;
