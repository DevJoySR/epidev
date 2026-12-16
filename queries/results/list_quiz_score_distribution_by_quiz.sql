-- Nombre d'élèves par tranche de 10 % de leur meilleur score soumis à un QCM (0-9, …, 90-100 ; 100 % dans la dernière), toujours 10 lignes (histogramme).
WITH RECURSIVE buckets(bucket) AS (
    SELECT 0
    UNION ALL
    SELECT bucket + 1 FROM buckets WHERE bucket < 9
),
best_scores AS (
    SELECT best_score_percent
    FROM student_quiz_results
    WHERE quiz_id = :quiz_id AND best_score_percent IS NOT NULL
)
SELECT b.bucket * 10 AS min_percent,
       CASE WHEN b.bucket = 9 THEN 100 ELSE b.bucket * 10 + 9 END AS max_percent,
       COUNT(s.best_score_percent) AS student_count
FROM buckets b
LEFT JOIN best_scores s ON MIN(CAST(s.best_score_percent / 10 AS INTEGER), 9) = b.bucket
GROUP BY b.bucket
ORDER BY b.bucket;
