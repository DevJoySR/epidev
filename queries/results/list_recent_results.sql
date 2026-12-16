-- Liste les résultats aux QCM les plus récents de tous les élèves (dashboard admin) : dernière tentative soumise d'abord, sans tentative en dernier.
SELECT student_id, student_public_id, first_name, last_name, email, group_name, course_id, course_title,
       quiz_id, quiz_title, is_final_quiz, pass_threshold, status, best_score_percent, submitted_attempt_count
FROM student_quiz_results
ORDER BY last_submitted_at IS NULL, last_submitted_at DESC, last_name, first_name, course_title, quiz_position
LIMIT :limit;
