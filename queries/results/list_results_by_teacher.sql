-- Liste le statut et le meilleur score des élèves des groupes d'un professeur à chaque QCM de leurs cours accessibles.
SELECT r.student_id, r.student_public_id, r.first_name, r.last_name, r.email, r.group_name, r.course_id,
       r.course_title, r.quiz_id, r.quiz_title, r.is_final_quiz, r.pass_threshold, r.status, r.best_score_percent,
       r.submitted_attempt_count
FROM student_quiz_results r
JOIN teacher_groups tg ON tg.group_id = r.group_id AND tg.user_id = :user_id
WHERE (:status IS NULL OR r.status = :status)
  AND (:search IS NULL
       OR r.first_name LIKE '%' || :search || '%'
       OR r.last_name LIKE '%' || :search || '%'
       OR r.email LIKE '%' || :search || '%'
       OR r.course_title LIKE '%' || :search || '%'
       OR r.quiz_title LIKE '%' || :search || '%'
       OR r.group_name LIKE '%' || :search || '%')
ORDER BY r.last_name, r.first_name, r.course_title, r.quiz_position;
