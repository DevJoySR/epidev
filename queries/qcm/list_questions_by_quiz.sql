-- Liste les questions d'un QCM dans l'ordre, avec leur type et la leçon dont elles viennent, sans contrôle d'accès (aperçu d'un cours ; admin seulement).
SELECT q.id, q.position, q.text, q.code_snippet, q.is_multiple, q.lesson_id, l.title AS lesson_title
FROM questions q
LEFT JOIN lessons l ON l.id = q.lesson_id
WHERE q.quiz_id = :quiz_id
ORDER BY q.position;
