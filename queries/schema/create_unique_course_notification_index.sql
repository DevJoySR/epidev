-- Un élève ne reçoit qu'une notification de publication par cours.
CREATE UNIQUE INDEX IF NOT EXISTS idx_notifications_new_course_once
ON notifications(user_id, related_course_id)
WHERE type = 'new_course' AND related_course_id IS NOT NULL;
