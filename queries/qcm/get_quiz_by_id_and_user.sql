-- Retourne un QCM avec son titre, son seuil de réussite et s'il est repassable, seulement s'il est un bloc ouvert pour l'élève (espace élève).
SELECT q.id, q.course_id, q.title, q.pass_threshold, q.is_retakable
FROM quizzes q
WHERE q.id = :id
  AND EXISTS (SELECT 1 FROM student_course_steps
              WHERE user_id = :user_id AND quiz_id = q.id AND is_open = 1);
