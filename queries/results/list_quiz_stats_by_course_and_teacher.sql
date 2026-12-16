-- Statistiques de chaque QCM d'un cours, dans l'ordre des blocs, limitées aux élèves des groupes du professeur.
SELECT q.id AS quiz_id, cs.position, q.title, q.pass_threshold,
       COUNT(r.student_id) AS student_count,
       COUNT(r.best_score_percent) AS submitted_student_count,
       COALESCE(SUM(r.submitted_attempt_count), 0) AS submitted_attempt_count,
       ROUND(AVG(r.best_score_percent), 1) AS average_best_score_percent,
       MIN(r.best_score_percent) AS min_best_score_percent,
       MAX(r.best_score_percent) AS max_best_score_percent,
       CASE WHEN COUNT(r.best_score_percent) = 0 THEN NULL
            ELSE CAST(ROUND(100.0 * SUM(r.status = 'passed') / COUNT(r.best_score_percent)) AS INTEGER) END AS success_rate_percent
FROM course_steps cs
JOIN quizzes q ON q.id = cs.quiz_id
LEFT JOIN student_quiz_results r
       ON r.quiz_id = q.id
      AND r.group_id IN (SELECT group_id FROM teacher_groups WHERE user_id = :user_id)
WHERE cs.course_id = :course_id
GROUP BY q.id, cs.position, q.title, q.pass_threshold
ORDER BY cs.position;
