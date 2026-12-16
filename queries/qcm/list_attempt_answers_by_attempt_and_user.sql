-- Liste les choix cochés d'une tentative, jamais is_correct, seulement si elle appartient à l'élève (reprise d'un QCM ; espace élève).
SELECT aa.question_id, aa.option_id
FROM attempt_answers aa
JOIN attempts a ON a.id = aa.attempt_id
JOIN questions q ON q.id = aa.question_id
JOIN options o ON o.id = aa.option_id
WHERE aa.attempt_id = :attempt_id AND a.user_id = :user_id
ORDER BY q.position, o.position;
