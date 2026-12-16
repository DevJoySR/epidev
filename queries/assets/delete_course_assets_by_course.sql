-- Supprime tous les fichiers d'un cours (réimport, dans la même transaction que le contenu).
DELETE FROM course_assets
WHERE course_id = :course_id;
