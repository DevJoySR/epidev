-- Crée une notification « changement d'horaire » pour chaque élève d'un groupe, seulement si ce cours est publié et attribué à ce groupe.
INSERT INTO notifications (user_id, type, title, message)
SELECT u.id, 'schedule_change', :title, :message
FROM users u
JOIN group_courses gc ON gc.group_id = u.group_id AND gc.course_id = :course_id
JOIN courses c ON c.id = gc.course_id AND c.is_published = 1
WHERE u.group_id = :group_id AND u.level = 0;
