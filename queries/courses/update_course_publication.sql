-- Publie (1) ou repasse en brouillon (0) un cours.
UPDATE courses
SET is_published = :is_published
WHERE id = :id;
