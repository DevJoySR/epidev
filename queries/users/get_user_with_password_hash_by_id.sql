-- Retourne l'identifiant, le mot de passe haché et l'obligation de le changer d'un utilisateur à partir de son identifiant (premier mot de passe).
SELECT id, password_hash, must_change_password
FROM users
WHERE id = :id;
