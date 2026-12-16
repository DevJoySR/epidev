-- Crée un QCM dans un cours (import JSON), repassable ou non.
INSERT INTO quizzes (course_id, title, pass_threshold, is_retakable)
VALUES (:course_id, :title, :pass_threshold, :is_retakable);
