-- Retourne un groupe et le nombre d'élèves qui lui sont encore affectés (contrôle avant sa suppression).
SELECT g.id,
       g.name,
       (SELECT COUNT(*) FROM users u WHERE u.group_id = g.id) AS student_count
FROM user_groups g
WHERE g.id = :id;
