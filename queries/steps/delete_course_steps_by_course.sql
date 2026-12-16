-- Supprime tous les blocs d'un cours, avant de les réinsérer dans le nouvel ordre (même transaction) ou de réimporter le cours.
DELETE FROM course_steps
WHERE course_id = :course_id;
