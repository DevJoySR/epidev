-- Liste les cours avec leur publication, leur nombre de leçons, de QCM et de groupes, et `is_started` (1 si un élève a terminé une leçon ou tenté un QCM du cours : import d'un QCM interdit).
SELECT c.id, c.title, c.description, c.category, c.is_published,
       COUNT(DISTINCT l.id) AS lesson_count,
       COUNT(DISTINCT q.id) AS quiz_count,
       COUNT(DISTINCT gc.group_id) AS group_count,
       EXISTS (SELECT 1
               FROM lesson_completions lc
               JOIN lessons started_lesson ON started_lesson.id = lc.lesson_id
               WHERE started_lesson.course_id = c.id)
       OR EXISTS (SELECT 1
                  FROM attempts a
                  JOIN quizzes started_quiz ON started_quiz.id = a.quiz_id
                  WHERE started_quiz.course_id = c.id) AS is_started
FROM courses c
LEFT JOIN lessons l ON l.course_id = c.id
LEFT JOIN quizzes q ON q.course_id = c.id
LEFT JOIN group_courses gc ON gc.course_id = c.id
GROUP BY c.id, c.title, c.description, c.category, c.is_published
ORDER BY c.title;
