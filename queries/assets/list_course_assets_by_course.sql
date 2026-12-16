-- Liste les fichiers d'un cours, par type puis par nom d'origine (écran admin, duplication).
SELECT id, kind, file_name, stored_name, mime_type, size_bytes, created_at
FROM course_assets
WHERE course_id = :course_id
ORDER BY kind, file_name;
