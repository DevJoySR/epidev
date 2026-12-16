-- Crée un QCM (import JSON) si le cours existe, n'a aucun QCM du même titre exact et n'a été commencé par aucun élève (ni leçon terminée ni tentative de QCM) ; 0 ligne sinon. Première écriture de l'import, elle prend le verrou d'écriture avant ces contrôles.
INSERT INTO quizzes (course_id, title, pass_threshold, is_retakable)
SELECT c.id, :title, :pass_threshold, :is_retakable
FROM courses c
WHERE c.id = :course_id
  AND NOT EXISTS (SELECT 1 FROM quizzes q
                  WHERE q.course_id = c.id AND q.title = :title)
  AND NOT EXISTS (SELECT 1
                  FROM lesson_completions lc
                  JOIN lessons l ON l.id = lc.lesson_id
                  WHERE l.course_id = c.id)
  AND NOT EXISTS (SELECT 1
                  FROM attempts a
                  JOIN quizzes started_quiz ON started_quiz.id = a.quiz_id
                  WHERE started_quiz.course_id = c.id);
