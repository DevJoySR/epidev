-- Liste chaque groupe attribué à chaque professeur, avec l'identifiant public du professeur, jamais son id (écran admin).
SELECT u.public_id AS teacher_public_id, u.first_name, u.last_name, g.id AS group_id, g.name AS group_name
FROM teacher_groups tg
JOIN users u ON u.id = tg.user_id AND u.level = 1
JOIN user_groups g ON g.id = tg.group_id
ORDER BY u.last_name COLLATE NOCASE, u.first_name COLLATE NOCASE, g.name COLLATE NOCASE;
