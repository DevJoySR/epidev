-- Place une leçon normale ou un QCM du cours à une position du parcours (l'un des deux, jamais les deux).
INSERT INTO course_steps (course_id, position, lesson_id, quiz_id)
VALUES (:course_id, :position, :lesson_id, :quiz_id);
