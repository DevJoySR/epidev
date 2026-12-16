-- Compte les tickets actifs, résolus non archivés et archivés pour l'administration, parmi ceux que la recherche trouve (:search : motif LIKE échappé comme dans list_admin_tickets, ou NULL pour tous les tickets).
SELECT
    COUNT(*) AS total,
    COALESCE(SUM(CASE WHEN t.status = 'active' THEN 1 ELSE 0 END), 0) AS active,
    COALESCE(SUM(CASE WHEN t.status = 'resolved' AND t.archived_at IS NULL
        THEN 1 ELSE 0 END), 0) AS resolved,
    COALESCE(SUM(CASE WHEN t.archived_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS archived
FROM tickets t
JOIN users u ON u.id = t.user_id
WHERE :search IS NULL
   OR printf('TK-%03d', t.id) LIKE :search ESCAPE '\'
   OR t.subject LIKE :search ESCAPE '\'
   OR u.first_name || ' ' || u.last_name LIKE :search ESCAPE '\'
   OR u.last_name || ' ' || u.first_name LIKE :search ESCAPE '\';
