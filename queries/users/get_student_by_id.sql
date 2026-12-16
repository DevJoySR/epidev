-- Retourne le prénom d'un compte étudiant identifié.
SELECT first_name
FROM users
WHERE id = :user_id AND level = 0;
