-- Démarre une tentative, seulement si l'élève peut commencer ce QCM : bloc ouvert, aucune tentative en cours, repassable ou jamais soumis (0 ligne sinon).
INSERT INTO attempts (user_id, quiz_id)
SELECT :user_id, :quiz_id
WHERE EXISTS (SELECT 1 FROM student_course_steps
              WHERE user_id = :user_id AND quiz_id = :quiz_id AND can_start_attempt = 1);
