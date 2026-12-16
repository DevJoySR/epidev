-- Liste les groupes attribués à un professeur avec leur nombre d'élèves, même sans cours (« Mes groupes »).
SELECT g.id, g.name,
       (SELECT COUNT(*) FROM users u WHERE u.group_id = g.id AND u.level = 0) AS student_count
FROM user_groups g
JOIN teacher_groups tg ON tg.group_id = g.id
WHERE tg.user_id = :user_id
ORDER BY g.name;
