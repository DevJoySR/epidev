-- Ajoute un message à un ticket actif, seulement de la part de son propriétaire (élève ou professeur) ou d'un administrateur.
INSERT INTO ticket_messages (ticket_id, author_id, message)
SELECT t.id, u.id, :message
FROM tickets t
JOIN users u ON u.id = :author_id
WHERE t.id = :ticket_id
  AND t.status = 'active'
  AND (u.id = t.user_id OR u.level = 2);
