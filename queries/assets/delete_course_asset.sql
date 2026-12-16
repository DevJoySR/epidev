-- Supprime un fichier d'un cours (le Python efface aussi le fichier du disque).
DELETE FROM course_assets
WHERE id = :id;
