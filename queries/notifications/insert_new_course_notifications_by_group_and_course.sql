-- Crée une notification « nouveau cours » pour chaque élève d'un groupe, sans doublon.
INSERT INTO notifications (
    user_id, type, title, message, related_course_id
)
SELECT u.id, 'new_course', :title, :message, c.id
FROM users u
JOIN group_courses gc ON gc.group_id = u.group_id AND gc.course_id = :course_id
JOIN courses c ON c.id = gc.course_id AND c.is_published = 1
WHERE u.group_id = :group_id
  AND u.level = 0
  AND NOT EXISTS (
      SELECT 1
      FROM notifications n
      WHERE n.user_id = u.id
        AND n.type = 'new_course'
        AND n.related_course_id = c.id
  );
