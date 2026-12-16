-- Liste les choix de toutes les questions d'un QCM, jamais is_correct, seulement si le QCM est un bloc ouvert pour l'élève (passage du QCM, espace élève).
SELECT o.id, o.question_id, o.position, o.text
FROM options o
JOIN questions q ON q.id = o.question_id
WHERE q.quiz_id = :quiz_id
  AND EXISTS (SELECT 1 FROM student_course_steps
              WHERE user_id = :user_id AND quiz_id = q.quiz_id AND is_open = 1)
ORDER BY q.position, o.position;
