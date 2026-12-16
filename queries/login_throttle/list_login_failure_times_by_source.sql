-- Liste les dates des échecs récents (après :since) d'une source (réseau), tous comptes confondus, des plus récents aux plus anciens, au plus :limit.
SELECT failed_at
FROM login_failures
WHERE source_key = :source_key
  AND failed_at > :since
ORDER BY failed_at DESC
LIMIT :limit;
