-- Marque comme lues toutes les notifications d'un utilisateur.
UPDATE notifications
SET is_read = 1
WHERE user_id = :user_id AND is_read = 0;
