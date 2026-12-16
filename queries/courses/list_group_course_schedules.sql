-- Liste les dates d'ouverture des cours associés aux groupes, pour l'administration.
SELECT
    gc.group_id,
    g.name AS group_name,
    gc.course_id,
    c.title AS course_title,
    c.is_published,
    gc.available_at
FROM group_courses gc
JOIN user_groups g ON g.id = gc.group_id
JOIN courses c ON c.id = gc.course_id
ORDER BY g.name, c.title;
