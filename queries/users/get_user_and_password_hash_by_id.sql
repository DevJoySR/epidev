-- Retourne un utilisateur à partir de son identifiant, avec son mot de passe haché (contrôle de la session : le hash ne quitte jamais le service).
SELECT id, public_id, email, first_name, last_name, level, group_id, must_change_password, password_hash
FROM users
WHERE id = :id;
