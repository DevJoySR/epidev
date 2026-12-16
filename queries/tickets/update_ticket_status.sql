-- Résout ou rouvre un ticket : resolved_at prend la date du jour à la résolution et repasse à NULL à la réouverture.
UPDATE tickets
SET status = :status,
    resolved_at = CASE WHEN :status = 'resolved' THEN CURRENT_TIMESTAMP ELSE NULL END
WHERE id = :id AND status <> :status;
