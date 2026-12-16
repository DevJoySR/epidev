-- Liste les choix de toutes les questions d'un QCM, avec is_correct (duplication, écran admin ; jamais pour l'élève).
SELECT o.id, o.question_id, o.position, o.text, o.is_correct
FROM options o
JOIN questions q ON q.id = o.question_id
WHERE q.quiz_id = :quiz_id
ORDER BY q.position, o.position;
