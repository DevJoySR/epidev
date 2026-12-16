-- Retourne un utilisateur à partir de son identifiant, sans son mot de passe haché.
SELECT id, public_id, email, first_name, last_name, level, group_id, must_change_password
FROM users
WHERE id = :id;
