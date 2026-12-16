-- Liste les dernières notifications d'un utilisateur, de la plus récente à la plus ancienne.
SELECT id, type, title, message, is_read, created_at
FROM notifications
WHERE user_id = :user_id
ORDER BY created_at DESC, id DESC
LIMIT :limit;
