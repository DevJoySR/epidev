-- Liste les groupes attribués à un professeur.
SELECT g.id, g.name
FROM user_groups g
JOIN teacher_groups tg ON tg.group_id = g.id
WHERE tg.user_id = :user_id
ORDER BY g.name;
