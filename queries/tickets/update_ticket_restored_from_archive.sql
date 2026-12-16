-- Restaure un ticket archivé : il redevient un ticket résolu (archived_at vidé), sans changer son statut, ses dates ni ses messages ; 0 ligne si le ticket n'est pas archivé.
UPDATE tickets
SET archived_at = NULL
WHERE id = :id
  AND status = 'resolved'
  AND archived_at IS NOT NULL;
