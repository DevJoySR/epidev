-- Modifie le titre, la description et la catégorie d'un cours.
UPDATE courses
SET title = :title,
    description = :description,
    category = :category
WHERE id = :id;
