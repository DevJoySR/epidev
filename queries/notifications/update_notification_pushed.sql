-- Marque une notification comme envoyée par le canal externe, une seule fois (0 ligne si elle l'est déjà : pas de double envoi).
UPDATE notifications
SET pushed_at = CURRENT_TIMESTAMP
WHERE id = :id AND pushed_at IS NULL;
