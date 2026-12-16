-- Retourne le nombre de notifications non lues d'un utilisateur.
SELECT COUNT(*) AS unread_count
FROM notifications
WHERE user_id = :user_id AND is_read = 0;
