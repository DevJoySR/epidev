-- Efface les échecs d'un couple source + compte après une connexion réussie depuis cette source.
DELETE FROM login_failures
WHERE source_key = :source_key
  AND account_key = :account_key;
