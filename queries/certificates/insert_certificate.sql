-- Délivre le certificat d'un cours à un élève qui l'a terminé : tous les blocs faits (100 %) et un QCM final réussi (décision du 20/10 : un cours se valide par son QCM final) ; le meilleur score au QCM final est figé dans le certificat ; ne fait rien s'il l'a déjà (0 ligne = refus ou déjà délivré).
INSERT INTO certificates (user_id, course_id, final_score_percent)
SELECT p.user_id, p.course_id,
       (SELECT r.best_score_percent
        FROM student_quiz_results r
        WHERE r.student_id = p.user_id AND r.course_id = p.course_id AND r.is_final_quiz = 1)
FROM student_course_progress p
WHERE p.user_id = :user_id AND p.course_id = :course_id AND p.is_completed = 1
  AND EXISTS (SELECT 1
              FROM student_course_steps s
              WHERE s.user_id = p.user_id AND s.course_id = p.course_id AND s.is_final_quiz = 1 AND s.is_done = 1)
ON CONFLICT DO NOTHING;
