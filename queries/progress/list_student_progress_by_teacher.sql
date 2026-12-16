-- Liste les élèves des groupes d'un professeur avec leur avancement dans chaque cours accessible (un élève sans cours : une ligne sans cours), sans e-mail ; :group_id NULL = tous ses groupes (« Mes élèves »).
SELECT u.public_id AS student_public_id, u.first_name, u.last_name, g.id AS group_id, g.name AS group_name,
       p.course_id, p.course_title, p.progress_percent
FROM teacher_groups tg
JOIN user_groups g ON g.id = tg.group_id
JOIN users u ON u.group_id = g.id AND u.level = 0
LEFT JOIN student_course_progress p ON p.user_id = u.id AND p.group_id = g.id
WHERE tg.user_id = :user_id
  AND (:group_id IS NULL OR g.id = :group_id)
ORDER BY u.last_name COLLATE NOCASE, u.first_name COLLATE NOCASE, g.name COLLATE NOCASE, p.course_title COLLATE NOCASE;
