-- Liste les cours accessibles à un étudiant et leur progression.
SELECT
    p.course_id,
    p.course_title,
    p.category,
    c.description,
    p.done_step_count,
    p.step_count,
    p.is_completed,
    p.progress_percent
FROM student_course_progress AS p
JOIN courses AS c ON c.id = p.course_id
WHERE p.user_id = :user_id
ORDER BY c.title;
