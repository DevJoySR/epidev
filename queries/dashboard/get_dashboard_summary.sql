-- Retourne les indicateurs du tableau de bord admin, en total et pour le mois :month ('AAAA-MM', UTC).
SELECT
    (SELECT COUNT(*) FROM users WHERE level = 0) AS student_count,
    (SELECT COUNT(*) FROM users WHERE level = 0 AND strftime('%Y-%m', created_at) = :month) AS new_student_count,
    (SELECT COUNT(*) FROM courses WHERE is_published = 1) AS active_course_count,
    (SELECT COUNT(*) FROM courses WHERE is_published = 1 AND strftime('%Y-%m', created_at) = :month) AS new_course_count,
    (SELECT COUNT(*) FROM attempts WHERE submitted_at IS NOT NULL) AS completed_quiz_count,
    (SELECT COUNT(*) FROM attempts WHERE strftime('%Y-%m', submitted_at) = :month) AS completed_quiz_count_this_month,
    (SELECT COUNT(*) FROM tickets WHERE status = 'active') AS active_ticket_count,
    (SELECT COUNT(*) FROM tickets WHERE strftime('%Y-%m', created_at) = :month) AS new_ticket_count;
