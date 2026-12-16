-- Retourne un certificat avec son numéro, le cours et le meilleur score au QCM final figé à la délivrance (à défaut, le meilleur score actuel), seulement s'il appartient à l'élève (PDF ; espace élève).
SELECT ce.id, printf('CERT-%03d', ce.id) AS certificate_number,
       ce.user_id, u.public_id AS user_public_id, ce.course_id, ce.issued_at,
       u.first_name, u.last_name, c.title AS course_title,
       COALESCE(ce.final_score_percent,
                (SELECT r.best_score_percent
                 FROM student_quiz_results r
                 WHERE r.student_id = ce.user_id AND r.course_id = ce.course_id AND r.is_final_quiz = 1)) AS best_score_percent
FROM certificates ce
JOIN users u ON u.id = ce.user_id
JOIN courses c ON c.id = ce.course_id
WHERE ce.id = :id AND ce.user_id = :user_id;
