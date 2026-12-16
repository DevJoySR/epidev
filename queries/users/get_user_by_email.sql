-- Retourne l'identifiant d'un utilisateur à partir de son adresse e-mail, sans distinction de casse (doublons de l'import CSV).
SELECT id
FROM users
WHERE email = :email;
