-- Liste les tickets de l'administration selon leur état de traitement et une recherche facultative : référence (TK-007), sujet ou nom du demandeur. :search est un motif LIKE déjà échappé (ESCAPE '\'), ou NULL pour ne rien chercher.
SELECT
    t.id,
    printf('TK-%03d', t.id) AS ticket_number,
    t.subject,
    t.category,
    t.status,
    t.created_at,
    t.resolved_at,
    t.archived_at,
    u.first_name,
    u.last_name,
    u.level,
    (SELECT COUNT(*)
     FROM ticket_messages tm
     WHERE tm.ticket_id = t.id) AS message_count,
    (SELECT tm.message
     FROM ticket_messages tm
     WHERE tm.ticket_id = t.id
     ORDER BY tm.created_at DESC, tm.id DESC
     LIMIT 1) AS last_message
FROM tickets t
JOIN users u ON u.id = t.user_id
WHERE (:status = 'all'
       OR (:status = 'archived' AND t.archived_at IS NOT NULL)
       OR (t.archived_at IS NULL AND t.status = :status))
  AND (:search IS NULL
       OR printf('TK-%03d', t.id) LIKE :search ESCAPE '\'
       OR t.subject LIKE :search ESCAPE '\'
       OR u.first_name || ' ' || u.last_name LIKE :search ESCAPE '\'
       OR u.last_name || ' ' || u.first_name LIKE :search ESCAPE '\')
ORDER BY
    CASE WHEN t.status = 'active' THEN 0 ELSE 1 END,
    t.created_at DESC,
    t.id DESC;
