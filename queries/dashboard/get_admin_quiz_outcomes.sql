-- Compte les tentatives QCM soumises réussies ou échouées pour le graphique de résultats admin.
SELECT
    COUNT(*) AS submitted_count,
    COALESCE(SUM(passed = 1), 0) AS passed_count,
    COALESCE(SUM(passed = 0), 0) AS failed_count
FROM attempts
WHERE submitted_at IS NOT NULL;
