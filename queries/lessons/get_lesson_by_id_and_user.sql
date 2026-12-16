-- Retourne une leçon avec son contenu HTML seulement si elle est un bloc ouvert pour l'élève ou une leçon spéciale débloquée (lecture d'une leçon, espace élève).
SELECT l.id, l.course_id, l.title, l.html_content, l.kind, l.unlock_threshold
FROM lessons l
WHERE l.id = :id
  AND (EXISTS (SELECT 1 FROM student_course_steps
               WHERE user_id = :user_id AND lesson_id = l.id AND is_open = 1)
       OR EXISTS (SELECT 1 FROM student_special_lessons
                  WHERE user_id = :user_id AND lesson_id = l.id AND is_unlocked = 1));
