-- Retire un groupe à un professeur.
DELETE FROM teacher_groups
WHERE user_id = :user_id AND group_id = :group_id;
