-- Retourne un fichier de cours à partir de son nom sur le disque, seulement si le cours est accessible à cet élève.
SELECT a.id, a.course_id, a.kind, a.file_name, a.stored_name, a.mime_type, a.size_bytes
FROM course_assets a
JOIN student_courses sc ON sc.course_id = a.course_id AND sc.user_id = :user_id
WHERE a.stored_name = :stored_name;
