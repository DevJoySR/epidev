-- Retourne un cours avec son état de publication et `is_started` (1 si un élève a terminé une de ses leçons ou tenté un de ses QCM), sans contrôle d'accès (import d'un QCM par l'admin).
SELECT c.id, c.title, c.description, c.category, c.is_published, c.created_at,
       EXISTS (SELECT 1
               FROM lesson_completions lc
               JOIN lessons l ON l.id = lc.lesson_id
               WHERE l.course_id = c.id)
       OR EXISTS (SELECT 1
                  FROM attempts a
                  JOIN quizzes q ON q.id = a.quiz_id
                  WHERE q.course_id = c.id) AS is_started
FROM courses c
WHERE c.id = :id;
