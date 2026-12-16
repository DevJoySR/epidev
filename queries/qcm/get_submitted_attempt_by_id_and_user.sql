-- Retourne une tentative soumise de cet élève avec les titres de son QCM et de son cours, si le QCM est repassable et s'il est le QCM final du cours (dernier bloc) : score, réussite et seuil figés à la soumission (résultat ; espace élève).
SELECT a.id, a.quiz_id, a.started_at, a.submitted_at, a.score_percent, a.passed, a.pass_threshold_at_submission,
       q.title AS quiz_title, q.course_id, q.is_retakable, c.title AS course_title,
       EXISTS (SELECT 1
               FROM course_steps cs
               WHERE cs.course_id = q.course_id AND cs.quiz_id = q.id
                 AND cs.position = (SELECT MAX(last_step.position) FROM course_steps last_step
                                    WHERE last_step.course_id = q.course_id)) AS is_final_quiz
FROM attempts a
JOIN quizzes q ON q.id = a.quiz_id
JOIN courses c ON c.id = q.course_id
WHERE a.id = :id AND a.user_id = :user_id AND a.submitted_at IS NOT NULL;
