-- Crée un cours en brouillon (titre, description et catégorie) : invisible pour les élèves tant qu'il n'est pas publié.
INSERT INTO courses (title, description, category)
VALUES (:title, :description, :category);
