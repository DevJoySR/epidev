-- Crée une notification « QCM ajouté » pour chaque élève qui voit déjà le cours (publié, attribué à son groupe et ouvert).
INSERT INTO notifications (user_id, type, title, message)
SELECT user_id, 'quiz_added', :title, :message
FROM student_courses
WHERE course_id = :course_id;
