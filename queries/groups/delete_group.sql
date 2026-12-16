-- Supprime un groupe ; refusé par les clés étrangères tant qu'un élève, un professeur ou un cours y est encore rattaché.
DELETE FROM user_groups
WHERE id = :id;
