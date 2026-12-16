-- Crée la copie d'un cours (titre suivi de « (copie) », description, catégorie), toujours en brouillon ; le contenu se copie ensuite avec les autres requêtes.
INSERT INTO courses (title, description, category)
SELECT substr(title, 1, 192) || ' (copie)', description, category
FROM courses
WHERE id = :id;
