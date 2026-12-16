-- Attribue un cours à un groupe, avec sa date d'ouverture pour ce groupe (NULL : tout de suite).
INSERT INTO group_courses (group_id, course_id, available_at)
VALUES (:group_id, :course_id, :available_at);
