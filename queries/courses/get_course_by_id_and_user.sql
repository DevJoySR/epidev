-- Retourne un cours seulement s'il est accessible à l'élève : publié, attribué à son groupe et ouvert (parcours, fil d'Ariane ; espace élève).
SELECT c.id, c.title, c.description, c.category
FROM student_courses sc
JOIN courses c ON c.id = sc.course_id
WHERE sc.course_id = :id AND sc.user_id = :user_id;
