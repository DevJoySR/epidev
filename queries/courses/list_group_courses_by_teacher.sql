-- Liste chaque cours de chaque groupe d'un professeur, avec sa publication, son ouverture, ses blocs et les élèves du groupe (« Mes groupes »).
SELECT g.id AS group_id, g.name AS group_name, c.id AS course_id, c.title AS course_title,
       c.is_published, gc.available_at,
       (SELECT COUNT(*) FROM course_steps cs WHERE cs.course_id = c.id AND cs.lesson_id IS NOT NULL) AS lesson_count,
       (SELECT COUNT(*) FROM course_steps cs WHERE cs.course_id = c.id AND cs.quiz_id IS NOT NULL) AS quiz_count,
       (SELECT COUNT(*) FROM users u WHERE u.group_id = g.id AND u.level = 0) AS student_count
FROM teacher_groups tg
JOIN user_groups g ON g.id = tg.group_id
JOIN group_courses gc ON gc.group_id = g.id
JOIN courses c ON c.id = gc.course_id
WHERE tg.user_id = :user_id
ORDER BY g.name, c.title;
