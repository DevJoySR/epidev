-- Liste les résultats aux QCM les plus récents des élèves des groupes d'un professeur, avec leur progression dans le cours (« Suivi de mes élèves »).
SELECT r.student_id, r.student_public_id, r.first_name, r.last_name, r.email, r.group_name, r.course_id,
       r.course_title, r.quiz_id, r.quiz_title, r.is_final_quiz, r.pass_threshold, r.status, r.best_score_percent,
       r.submitted_attempt_count,
       COALESCE(p.progress_percent, 0) AS progress_percent,
       COALESCE(p.done_step_count, 0) AS done_step_count,
       COALESCE(p.step_count, 0) AS step_count
FROM student_quiz_results r
JOIN teacher_groups tg ON tg.group_id = r.group_id AND tg.user_id = :user_id
LEFT JOIN student_course_progress p ON p.user_id = r.student_id AND p.group_id = r.group_id AND p.course_id = r.course_id
ORDER BY r.last_submitted_at IS NULL, r.last_submitted_at DESC, r.last_name, r.first_name, r.course_title, r.quiz_position
LIMIT :limit;
