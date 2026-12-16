-- Liste les dates des échecs récents (après :since) d'un compte, toutes adresses IP confondues, des plus récents aux plus anciens, au plus :limit.
SELECT failed_at
FROM login_failures
WHERE account_key = :account_key
  AND failed_at > :since
ORDER BY failed_at DESC
LIMIT :limit;
