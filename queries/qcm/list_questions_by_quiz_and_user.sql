-- Liste les questions d'un QCM dans l'ordre, sans leçon liée, seulement si le QCM est un bloc ouvert pour l'élève (passage du QCM, espace élève).
SELECT q.id, q.position, q.text, q.code_snippet, q.is_multiple
FROM questions q
WHERE q.quiz_id = :quiz_id
  AND EXISTS (SELECT 1 FROM student_course_steps
              WHERE user_id = :user_id AND quiz_id = q.quiz_id AND is_open = 1)
ORDER BY q.position;
