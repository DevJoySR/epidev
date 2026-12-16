-- Retire à un groupe tous ses cours attribués (suppression du groupe).
DELETE FROM group_courses
WHERE group_id = :group_id;
