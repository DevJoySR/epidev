-- Liste les QCM d'un cours dans l'ordre de leurs blocs, avec leur seuil de réussite et s'ils sont repassables.
SELECT q.id, cs.position, q.title, q.pass_threshold, q.is_retakable
FROM quizzes q
LEFT JOIN course_steps cs ON cs.quiz_id = q.id
WHERE q.course_id = :course_id
ORDER BY cs.position IS NULL, cs.position, q.id;
