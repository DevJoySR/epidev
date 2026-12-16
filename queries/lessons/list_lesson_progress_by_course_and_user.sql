-- Liste les leçons des blocs d'un cours accessible dans l'ordre, terminées ou non et ouvertes ou non pour l'élève.
SELECT lesson_id AS id, position, title, is_done AS is_completed, is_open
FROM student_course_steps
WHERE course_id = :course_id AND user_id = :user_id AND step_type = 'lesson'
ORDER BY position;
