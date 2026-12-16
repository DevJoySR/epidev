-- Retourne l'attribution d'un groupe à un professeur, si elle existe.
SELECT user_id, group_id
FROM teacher_groups
WHERE user_id = :user_id AND group_id = :group_id;
