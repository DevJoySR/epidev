-- Compte les tentatives QCM soumises par tranche de note pour le graphique admin.
WITH score_bands(position, label, minimum_score, maximum_score) AS (
    VALUES
        (1, '0–19 %', 0, 20),
        (2, '20–39 %', 20, 40),
        (3, '40–59 %', 40, 60),
        (4, '60–69 %', 60, 70),
        (5, '70–79 %', 70, 80),
        (6, '80–89 %', 80, 90),
        (7, '90–100 %', 90, 101)
)
SELECT bands.position, bands.label, COUNT(attempts.id) AS attempt_count
FROM score_bands AS bands
LEFT JOIN attempts
  ON attempts.submitted_at IS NOT NULL
 AND attempts.score_percent >= bands.minimum_score
 AND attempts.score_percent < bands.maximum_score
GROUP BY bands.position, bands.label
ORDER BY bands.position;
