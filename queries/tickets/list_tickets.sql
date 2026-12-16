-- Liste les derniers tickets de tous les élèves, avec un filtre optionnel sur le statut (écran admin et tickets récents).
SELECT t.id, printf('TK-%03d', t.id) AS ticket_number,
       t.user_id, u.public_id AS user_public_id, u.first_name, u.last_name,
       t.subject, t.category, t.status, t.created_at, t.resolved_at
FROM tickets t
JOIN users u ON u.id = t.user_id
WHERE :status IS NULL OR t.status = :status
ORDER BY t.created_at DESC, t.id DESC
LIMIT :limit;
