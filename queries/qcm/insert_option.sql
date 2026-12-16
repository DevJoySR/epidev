-- Crée un choix de réponse pour une question (import JSON).
INSERT INTO options (question_id, position, text, is_correct)
VALUES (:question_id, :position, :text, :is_correct);
