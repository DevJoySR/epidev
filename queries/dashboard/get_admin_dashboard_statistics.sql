-- Compte les utilisateurs par rôle, les cours par état de publication et les groupes pour les indicateurs admin.
SELECT
    (SELECT COUNT(*) FROM users) AS user_count,
    (SELECT COUNT(*) FROM users WHERE level = 0) AS student_count,
    (SELECT COUNT(*) FROM users WHERE level = 1) AS teacher_count,
    (SELECT COUNT(*) FROM users WHERE level = 2) AS admin_count,
    (SELECT COUNT(*) FROM courses) AS course_count,
    (SELECT COUNT(*) FROM courses WHERE is_published = 1) AS published_course_count,
    (SELECT COUNT(*) FROM courses WHERE is_published = 0) AS draft_course_count,
    (SELECT COUNT(*) FROM user_groups) AS group_count
;
