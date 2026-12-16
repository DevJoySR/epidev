-- Liste l'avancement d'un élève dans chaque cours accessible, avec une recherche optionnelle (« Mes cours », page Progression).
SELECT p.course_id, p.course_title AS title, c.description, p.category, p.step_count, p.done_step_count,
       p.lesson_count, p.completed_lesson_count, p.quiz_count, p.passed_quiz_count, p.progress_percent, p.is_completed
FROM student_course_progress p
JOIN courses c ON c.id = p.course_id
WHERE p.user_id = :user_id
  AND (:search IS NULL
       OR p.course_title LIKE '%' || :search || '%'
       OR c.description LIKE '%' || :search || '%'
       OR p.category LIKE '%' || :search || '%')
ORDER BY p.course_title;
