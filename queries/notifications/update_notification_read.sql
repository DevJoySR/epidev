-- Marque une notification comme lue, seulement si elle appartient à l'utilisateur.
UPDATE notifications
SET is_read = 1
WHERE id = :id AND user_id = :user_id;
