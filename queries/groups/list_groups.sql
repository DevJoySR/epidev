-- Liste tous les groupes avec leur nombre d'élèves.
SELECT g.id, g.name, COUNT(u.id) AS student_count
FROM user_groups g
LEFT JOIN users u ON u.group_id = g.id
GROUP BY g.id, g.name
ORDER BY g.name;
