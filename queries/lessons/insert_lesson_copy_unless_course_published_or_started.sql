-- Copie une leçon normale dans son cours seulement si ce cours est un brouillon qu'aucun élève n'a commencé (ni leçon terminée ni tentative de QCM) ; première écriture de la transaction, elle prend le verrou d'écriture avant ce contrôle.
INSERT INTO lessons (course_id, title, html_content, kind, unlock_threshold)
SELECT c.id, :title, :html_content, 'normal', NULL
FROM courses c
WHERE c.id = :course_id
  AND c.is_published = 0
  AND NOT EXISTS (
      SELECT 1
      FROM lesson_completions lc
      JOIN lessons l ON l.id = lc.lesson_id
      WHERE l.course_id = c.id
  )
  AND NOT EXISTS (
      SELECT 1
      FROM attempts a
      JOIN quizzes q ON q.id = a.quiz_id
      WHERE q.course_id = c.id
  );
