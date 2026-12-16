-- Liste les cours attribués à un groupe, avec leur publication et leur date d'ouverture pour ce groupe.
SELECT c.id, c.title, c.description, c.is_published, gc.available_at
FROM courses c
JOIN group_courses gc ON gc.course_id = c.id
WHERE gc.group_id = :group_id
ORDER BY c.title;
