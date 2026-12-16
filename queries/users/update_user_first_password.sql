-- Remplace le mot de passe temporaire par le premier mot de passe haché choisi et lève l'obligation de le changer ; 0 ligne si l'obligation est déjà levée ou si le mot de passe haché n'est plus celui qui a été lu (:expected_password_hash).
UPDATE users
SET password_hash = :password_hash,
    must_change_password = 0
WHERE id = :id
  AND must_change_password = 1
  AND password_hash = :expected_password_hash;
