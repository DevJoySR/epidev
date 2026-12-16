-- Liste la progression moyenne de chaque groupe d'un professeur dans chacun de ses cours publiés (cours non commencé = 0 %, NULL tant qu'il n'est pas ouvert).
SELECT g.id AS group_id, g.name AS group_name, c.id AS course_id, c.title AS course_title,
       COUNT(p.user_id) AS student_count,
       CAST(ROUND(AVG(p.progress_percent)) AS INTEGER) AS average_progress_percent
FROM teacher_groups tg
JOIN user_groups g ON g.id = tg.group_id
JOIN group_courses gc ON gc.group_id = g.id
JOIN courses c ON c.id = gc.course_id AND c.is_published = 1
LEFT JOIN student_course_progress p ON p.course_id = c.id AND p.group_id = g.id
WHERE tg.user_id = :user_id
GROUP BY g.id, g.name, c.id, c.title
ORDER BY g.name, c.title;
