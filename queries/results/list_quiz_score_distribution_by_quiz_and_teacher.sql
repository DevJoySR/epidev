-- Histogramme des meilleurs scores soumis à un QCM (10 tranches de 10 %, toujours 10 lignes), limité aux élèves des groupes du professeur.
WITH RECURSIVE buckets(bucket) AS (
    SELECT 0
    UNION ALL
    SELECT bucket + 1 FROM buckets WHERE bucket < 9
),
best_scores AS (
    SELECT best_score_percent
    FROM student_quiz_results
    WHERE quiz_id = :quiz_id AND best_score_percent IS NOT NULL
      AND group_id IN (SELECT group_id FROM teacher_groups WHERE user_id = :user_id)
)
SELECT b.bucket * 10 AS min_percent,
       CASE WHEN b.bucket = 9 THEN 100 ELSE b.bucket * 10 + 9 END AS max_percent,
       COUNT(s.best_score_percent) AS student_count
FROM buckets b
LEFT JOIN best_scores s ON MIN(CAST(s.best_score_percent / 10 AS INTEGER), 9) = b.bucket
GROUP BY b.bucket
ORDER BY b.bucket;
