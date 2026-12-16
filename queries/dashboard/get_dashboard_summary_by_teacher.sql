-- Retourne les indicateurs du tableau de bord d'un professeur, limités à ses groupes, pour le mois :month ('AAAA-MM', UTC).
SELECT
    (SELECT COUNT(*)
     FROM users u
     JOIN teacher_groups tg ON tg.group_id = u.group_id
     WHERE tg.user_id = :user_id AND u.level = 0) AS student_count,
    (SELECT COUNT(*) FROM teacher_groups WHERE user_id = :user_id) AS group_count,
    (SELECT COUNT(*)
     FROM attempts a
     JOIN users u ON u.id = a.user_id
     JOIN teacher_groups tg ON tg.group_id = u.group_id
     WHERE tg.user_id = :user_id AND a.submitted_at IS NOT NULL) AS submitted_quiz_count,
    (SELECT COUNT(*)
     FROM attempts a
     JOIN users u ON u.id = a.user_id
     JOIN teacher_groups tg ON tg.group_id = u.group_id
     WHERE tg.user_id = :user_id AND strftime('%Y-%m', a.submitted_at) = :month) AS submitted_quiz_count_this_month,
    (SELECT CAST(ROUND(AVG(p.progress_percent)) AS INTEGER)
     FROM student_course_progress p
     JOIN teacher_groups tg ON tg.group_id = p.group_id
     WHERE tg.user_id = :user_id) AS average_progress_percent;
