-- Enregistre un mot de passe temporaire haché (réinitialisation par l'administrateur) et oblige à le changer.
UPDATE users
SET password_hash = :password_hash,
    must_change_password = 1
WHERE id = :id;
