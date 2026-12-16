-- Liste les certificats d'un élève, du plus récent au plus ancien, avec le meilleur score au QCM final figé à la délivrance (NULL pour un certificat plus ancien).
SELECT ce.id, printf('CERT-%03d', ce.id) AS certificate_number,
       ce.course_id, c.title AS course_title, c.category, ce.issued_at, ce.final_score_percent
FROM certificates ce
JOIN courses c ON c.id = ce.course_id
WHERE ce.user_id = :user_id
ORDER BY ce.issued_at DESC, ce.id DESC;
