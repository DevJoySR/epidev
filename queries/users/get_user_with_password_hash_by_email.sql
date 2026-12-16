-- Retourne un utilisateur à partir de son adresse e-mail, avec son mot de passe haché (connexion).
SELECT id, email, first_name, last_name, password_hash, level, group_id, must_change_password
FROM users
WHERE email = :email;
