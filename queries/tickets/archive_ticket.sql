-- Archive un ticket résolu sans supprimer le ticket ni son historique.
UPDATE tickets
SET archived_at = CURRENT_TIMESTAMP
WHERE id = :id
  AND status = 'resolved'
  AND archived_at IS NULL;
