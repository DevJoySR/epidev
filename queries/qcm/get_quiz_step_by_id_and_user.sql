-- Retourne le bloc d'un QCM pour un élève, seulement s'il est ouvert : place dans le parcours, fait ou non, droit de commencer une tentative, statut de note et meilleur score soumis (présentation du QCM ; espace élève).
SELECT st.course_id, st.quiz_id, st.position, st.is_final_quiz, st.is_done, st.can_start_attempt,
       r.status, r.best_score_percent, r.submitted_attempt_count
FROM student_course_steps st
JOIN student_quiz_results r ON r.student_id = st.user_id AND r.quiz_id = st.quiz_id
WHERE st.user_id = :user_id AND st.quiz_id = :quiz_id AND st.is_open = 1;
