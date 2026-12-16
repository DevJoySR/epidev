-- Liste les messages d'un ticket dans l'ordre chronologique, avec leur auteur, seulement si le ticket appartient à l'utilisateur (élève ou professeur).
SELECT m.id, m.author_id, u.public_id AS author_public_id,
       u.first_name AS author_first_name, u.last_name AS author_last_name, u.level AS author_level,
       m.message, m.created_at
FROM ticket_messages m
JOIN users u ON u.id = m.author_id
JOIN tickets t ON t.id = m.ticket_id
WHERE m.ticket_id = :ticket_id AND t.user_id = :user_id
ORDER BY m.created_at, m.id;
