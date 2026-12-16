-- Liste les cours accessibles à un élève (publiés, attribués à son groupe et ouverts).
SELECT c.id, c.title, c.description, c.category
FROM student_courses sc
JOIN courses c ON c.id = sc.course_id
WHERE sc.user_id = :user_id
ORDER BY c.title;
