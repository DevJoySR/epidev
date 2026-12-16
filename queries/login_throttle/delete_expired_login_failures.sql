-- Supprime les échecs de connexion sortis de la fenêtre glissante (jusqu'à :cutoff) ou datés après :latest (horloge reculée de plus d'une fenêtre).
DELETE FROM login_failures
WHERE failed_at <= :cutoff
   OR failed_at > :latest;
