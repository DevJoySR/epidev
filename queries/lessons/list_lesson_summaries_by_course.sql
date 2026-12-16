-- Liste les leçons d'un cours sans leur contenu : dans l'ordre des blocs, puis les leçons spéciales (écran admin).
SELECT l.id, cs.position, l.title, l.kind, l.unlock_threshold
FROM lessons l
LEFT JOIN course_steps cs ON cs.lesson_id = l.id
WHERE l.course_id = :course_id
ORDER BY cs.position IS NULL, cs.position, l.kind = 'bonus', l.id;
