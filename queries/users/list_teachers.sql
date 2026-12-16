-- Liste les professeurs avec le nombre de groupes qui leur sont attribués.
SELECT u.id, u.public_id, u.first_name, u.last_name, u.email, COUNT(tg.group_id) AS group_count
FROM users u
LEFT JOIN teacher_groups tg ON tg.user_id = u.id
WHERE u.level = 1
GROUP BY u.id, u.public_id, u.first_name, u.last_name, u.email
ORDER BY u.last_name, u.first_name;
