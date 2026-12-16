-- Enregistre une tentative de connexion comme un échec, avant la vérification du mot de passe (effacée si elle réussit).
INSERT INTO login_failures (source_key, account_key, failed_at)
VALUES (:source_key, :account_key, :failed_at);
