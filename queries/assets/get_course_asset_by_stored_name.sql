-- Retourne un fichier de cours à partir de son nom sur le disque, sans contrôle d'accès (admin seulement ; professeur : _and_teacher, élève : _and_user).
SELECT id, course_id, kind, file_name, stored_name, mime_type, size_bytes
FROM course_assets
WHERE stored_name = :stored_name;
