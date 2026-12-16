-- Change le groupe d'un élève ; ne fait rien pour un professeur, un administrateur ou un groupe NULL.
UPDATE users
SET group_id = :group_id
WHERE id = :id AND level = 0 AND :group_id IS NOT NULL;
