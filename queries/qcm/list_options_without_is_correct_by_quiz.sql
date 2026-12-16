-- Liste les choix de toutes les questions d'un QCM, sans is_correct ni contrôle d'accès (aperçu d'un cours ; admin seulement).
SELECT o.id, o.question_id, o.position, o.text
FROM options o
JOIN questions q ON q.id = o.question_id
WHERE q.quiz_id = :quiz_id
ORDER BY q.position, o.position;
