-- Retourne l'attribution d'un cours à un groupe, si elle existe (évite une attribution en double).
SELECT group_id, course_id, available_at
FROM group_courses
WHERE group_id = :group_id AND course_id = :course_id;
