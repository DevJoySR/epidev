-- Crée une leçon (import HTML) : normale (seuil NULL), rattrapage ou bonus (seuil obligatoire).
INSERT INTO lessons (course_id, title, html_content, kind, unlock_threshold)
VALUES (:course_id, :title, :html_content, :kind, :unlock_threshold);
