-- Retourne un groupe à partir de son identifiant.
SELECT id, name
FROM user_groups
WHERE id = :id;
