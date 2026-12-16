-- Liste les tickets ouverts récemment avec le nom de leur auteur (tableau de bord admin).
SELECT
    t.id,
    t.subject,
    t.status,
    t.created_at,
    u.first_name,
    u.last_name
FROM tickets t
JOIN users u ON u.id = t.user_id
ORDER BY t.created_at DESC, t.id DESC
LIMIT :limit;
