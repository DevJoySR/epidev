-- Liste les tickets d'un utilisateur (élève ou professeur), du plus récent au plus ancien.
SELECT id, printf('TK-%03d', id) AS ticket_number,
       subject, category, status, created_at, resolved_at
FROM tickets
WHERE user_id = :user_id
ORDER BY created_at DESC, id DESC;
