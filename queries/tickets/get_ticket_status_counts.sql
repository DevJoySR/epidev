-- Retourne le nombre de tickets actifs et résolus (compteurs de l'écran admin).
SELECT COUNT(CASE WHEN status = 'active' THEN 1 END) AS active_count,
       COUNT(CASE WHEN status = 'resolved' THEN 1 END) AS resolved_count
FROM tickets;
