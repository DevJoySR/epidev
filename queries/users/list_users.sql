-- Liste les utilisateurs avec le nom de leur groupe, avec une recherche optionnelle (écran de gestion des utilisateurs).
SELECT u.id, u.public_id, u.email, u.first_name, u.last_name, u.level,
       g.name AS group_name, u.must_change_password
FROM users u
LEFT JOIN user_groups g ON g.id = u.group_id
WHERE :search IS NULL
   OR u.first_name LIKE '%' || :search || '%'
   OR u.last_name LIKE '%' || :search || '%'
   OR u.email LIKE '%' || :search || '%'
   OR g.name LIKE '%' || :search || '%'
ORDER BY u.last_name, u.first_name;
