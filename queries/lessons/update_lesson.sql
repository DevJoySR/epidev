-- Modifie le titre et le contenu HTML d'une leçon.
UPDATE lessons
SET title = :title,
    html_content = :html_content
WHERE id = :id;
