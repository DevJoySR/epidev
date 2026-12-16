-- Liste les derniers comptes étudiants créés (tableau de bord admin).
SELECT first_name, last_name, email, created_at
FROM users
WHERE level = 0
ORDER BY created_at DESC, id DESC
LIMIT :limit;
