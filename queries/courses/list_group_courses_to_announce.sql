-- Liste les couples groupe × cours publiés et ouverts dont l'ouverture n'a pas encore été annoncée aux élèves (tâche planifiée).
SELECT ogc.group_id, g.name AS group_name, ogc.course_id, c.title AS course_title, ogc.available_at
FROM open_group_courses ogc
JOIN user_groups g ON g.id = ogc.group_id
JOIN courses c ON c.id = ogc.course_id
WHERE ogc.opening_notified_at IS NULL
ORDER BY ogc.available_at IS NOT NULL, ogc.available_at, ogc.group_id, ogc.course_id;
