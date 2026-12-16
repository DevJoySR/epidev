-- Marque l'ouverture d'un cours comme annoncée à un groupe, une seule fois (0 ligne si elle l'est déjà ou si le cours n'est pas attribué au groupe).
UPDATE group_courses
SET opening_notified_at = CURRENT_TIMESTAMP
WHERE group_id = :group_id AND course_id = :course_id AND opening_notified_at IS NULL;
