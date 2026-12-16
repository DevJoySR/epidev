-- Crée un utilisateur (import CSV) ; le mot de passe fourni doit déjà être haché.
INSERT INTO users (email, first_name, last_name, password_hash, level, group_id)
VALUES (:email, :first_name, :last_name, :password_hash, :level, :group_id);
