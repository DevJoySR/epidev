-- Retourne un groupe à partir de son nom (import CSV).
SELECT id, name
FROM user_groups
WHERE name = :name;
