-- Supprime toutes les leçons d'un cours (réimport, après ses blocs) ; refusé si une leçon a déjà été terminée.
DELETE FROM lessons
WHERE course_id = :course_id;
