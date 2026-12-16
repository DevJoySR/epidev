-- Retourne le prochain bloc à faire dans le cours où l'élève a terminé une leçon le plus récemment (« Reprendre »).
SELECT p.course_id, p.course_title, st.position, st.step_type, st.lesson_id, st.quiz_id, st.title,
       p.step_count, p.done_step_count, p.progress_percent
FROM student_course_progress p
JOIN student_course_steps st ON st.user_id = p.user_id AND st.course_id = p.course_id
WHERE p.user_id = :user_id
  AND p.last_completed_at IS NOT NULL
  AND st.is_open = 1 AND st.is_done = 0
ORDER BY p.last_completed_at DESC, p.course_id, st.position
LIMIT 1;
