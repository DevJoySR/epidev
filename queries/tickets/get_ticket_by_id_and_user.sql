-- Retourne un ticket avec son numéro TK-001, seulement s'il appartient à l'utilisateur (élève ou professeur ; détail d'un ticket).
SELECT t.id, printf('TK-%03d', t.id) AS ticket_number,
       t.user_id, u.public_id AS user_public_id, u.first_name, u.last_name, u.email,
       t.subject, t.category, t.status, t.created_at, t.resolved_at
FROM tickets t
JOIN users u ON u.id = t.user_id
WHERE t.id = :id AND t.user_id = :user_id;
