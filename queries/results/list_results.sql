-- Liste le statut et le meilleur score de chaque élève à chaque QCM de ses cours accessibles (écran admin).
SELECT student_id, student_public_id, first_name, last_name, email, group_name, course_id, course_title,
       quiz_id, quiz_title, is_final_quiz, pass_threshold, status, best_score_percent, submitted_attempt_count
FROM student_quiz_results
WHERE (:status IS NULL OR status = :status)
  AND (:search IS NULL
       OR first_name LIKE '%' || :search || '%'
       OR last_name LIKE '%' || :search || '%'
       OR email LIKE '%' || :search || '%'
       OR course_title LIKE '%' || :search || '%'
       OR quiz_title LIKE '%' || :search || '%'
       OR group_name LIKE '%' || :search || '%')
ORDER BY last_name, first_name, course_title, quiz_position;
