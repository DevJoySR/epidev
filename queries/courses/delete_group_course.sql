-- Retire l'accès d'un groupe à un cours.
DELETE FROM group_courses
WHERE group_id = :group_id
  AND course_id = :course_id;
