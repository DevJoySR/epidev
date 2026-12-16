-- Migration : ajoute aux certificats déjà créés le meilleur score au QCM final figé à la délivrance (NULL pour un certificat plus ancien).
ALTER TABLE certificates ADD COLUMN final_score_percent INTEGER CHECK (final_score_percent BETWEEN 0 AND 100);
