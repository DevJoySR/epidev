-- Liste les blocs d'un cours dans l'ordre avec leur titre, puis ses leçons spéciales avec leur seuil (écran admin).
SELECT position, step_type, lesson_id, quiz_id, title, unlock_threshold
FROM (
    SELECT cs.position, CASE WHEN cs.lesson_id IS NOT NULL THEN 'lesson' ELSE 'quiz' END AS step_type,
           cs.lesson_id, cs.quiz_id, COALESCE(l.title, q.title) AS title, NULL AS unlock_threshold
    FROM course_steps cs
    LEFT JOIN lessons l ON l.id = cs.lesson_id
    LEFT JOIN quizzes q ON q.id = cs.quiz_id
    WHERE cs.course_id = :course_id
    UNION ALL
    SELECT NULL, l.kind, l.id, NULL, l.title, l.unlock_threshold
    FROM lessons l
    WHERE l.course_id = :course_id AND l.kind <> 'normal'
)
ORDER BY position IS NULL, position, step_type = 'bonus';
