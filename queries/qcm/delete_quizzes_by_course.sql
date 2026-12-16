-- Supprime les QCM d'un cours (réimport, après ses blocs et leurs questions) ; refusé si une tentative existe.
DELETE FROM quizzes
WHERE course_id = :course_id;
