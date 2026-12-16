-- Enregistre le nouveau mot de passe haché d'un utilisateur et lève l'obligation de le changer.
UPDATE users
SET password_hash = :password_hash,
    must_change_password = 0
WHERE id = :id;
