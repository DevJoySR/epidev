-- Retourne un fichier de cours à partir de son nom sur le disque, seulement si le cours est attribué à un groupe de ce professeur (brouillon compris).
SELECT a.id, a.course_id, a.kind, a.file_name, a.stored_name, a.mime_type, a.size_bytes
FROM course_assets a
WHERE a.stored_name = :stored_name
  AND EXISTS (SELECT 1
              FROM group_courses gc
              JOIN teacher_groups tg ON tg.group_id = gc.group_id
              WHERE gc.course_id = a.course_id AND tg.user_id = :user_id);
