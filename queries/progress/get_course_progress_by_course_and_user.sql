-- Retourne l'avancement d'un élève dans un cours ; rien si le cours ne lui est pas accessible (vérification d'accès).
SELECT course_id, course_title, category, step_count, done_step_count, lesson_count, completed_lesson_count,
       quiz_count, passed_quiz_count, progress_percent, is_completed
FROM student_course_progress
WHERE user_id = :user_id AND course_id = :course_id;
