-- Liste les élèves d'un groupe.
SELECT id, public_id, email, first_name, last_name, must_change_password
FROM users
WHERE group_id = :group_id
ORDER BY last_name, first_name;
