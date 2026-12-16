-- Retourne un utilisateur à partir de son identifiant public (URL, HTML), sans son mot de passe haché.
SELECT id, public_id, email, first_name, last_name, level, group_id, must_change_password
FROM users
WHERE public_id = :public_id;
