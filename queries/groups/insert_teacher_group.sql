-- Attribue un groupe à un professeur ; n'insère rien si l'utilisateur n'est pas professeur (niveau 1).
INSERT INTO teacher_groups (user_id, group_id)
SELECT id, :group_id
FROM users
WHERE id = :user_id AND level = 1;
