-- Change la date d'ouverture d'un cours pour un groupe (NULL : tout de suite) ; une date future annule l'annonce déjà faite ; 0 ligne si le cours n'est pas attribué au groupe.
UPDATE group_courses
SET available_at = :available_at,
    opening_notified_at = CASE WHEN :available_at > CURRENT_TIMESTAMP THEN NULL ELSE opening_notified_at END
WHERE group_id = :group_id AND course_id = :course_id;
