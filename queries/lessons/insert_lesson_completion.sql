-- Marque une leçon comme terminée : leçon normale d'un bloc ouvert, ou leçon spéciale débloquée, pour cet élève (0 ligne sinon).
INSERT INTO lesson_completions (user_id, lesson_id)
SELECT :user_id, :lesson_id
WHERE EXISTS (SELECT 1 FROM student_course_steps
              WHERE user_id = :user_id AND lesson_id = :lesson_id AND is_open = 1)
   OR EXISTS (SELECT 1 FROM student_special_lessons
              WHERE user_id = :user_id AND lesson_id = :lesson_id AND is_unlocked = 1)
ON CONFLICT DO NOTHING;
