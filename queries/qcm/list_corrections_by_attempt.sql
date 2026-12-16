-- Correction d'une tentative soumise, sans contrôle du propriétaire : chaque choix de chaque question, bonne réponse ou non, coché ou non, et la question réussie ou non (admin seulement).
SELECT q.id AS question_id, q.position AS question_position, q.text AS question_text, q.is_multiple,
       o.id AS option_id, o.position AS option_position, o.text AS option_text, o.is_correct,
       EXISTS (SELECT 1 FROM attempt_answers aa
               WHERE aa.attempt_id = r.attempt_id AND aa.question_id = q.id AND aa.option_id = o.id) AS is_chosen,
       r.is_question_correct
FROM attempt_question_results r
JOIN questions q ON q.id = r.question_id
JOIN options o ON o.question_id = q.id
WHERE r.attempt_id = :attempt_id AND r.submitted_at IS NOT NULL
ORDER BY q.position, o.position;
