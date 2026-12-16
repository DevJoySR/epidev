-- Liste les notifications pas encore envoyées par le canal externe, avec l'e-mail et le prénom du destinataire, des plus anciennes aux plus récentes (file d'envoi).
SELECT n.id, n.user_id, u.email, u.first_name, n.type, n.title, n.message, n.created_at
FROM notifications n
JOIN users u ON u.id = n.user_id
WHERE n.pushed_at IS NULL
ORDER BY n.created_at, n.id
LIMIT :limit;
