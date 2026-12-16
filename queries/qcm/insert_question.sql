-- Crée une question dans un QCM (import JSON) : à choix unique ou multiples, reliée ou non à une leçon du même cours.
INSERT INTO questions (quiz_id, position, text, code_snippet, is_multiple, lesson_id)
VALUES (:quiz_id, :position, :text, :code_snippet, :is_multiple, :lesson_id);
