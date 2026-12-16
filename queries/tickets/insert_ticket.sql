-- Ouvre un ticket d'assistance, seulement pour un élève ou un professeur (jamais un administrateur, qui y répond).
INSERT INTO tickets (user_id, subject, category)
SELECT id, :subject, :category
FROM users
WHERE id = :user_id AND level IN (0, 1);
