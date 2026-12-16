-- Liste les QCM des cours accessibles d'un élève, dans l'ordre des blocs : ouvert ou verrouillé, statut de note, meilleur score soumis et seuil, jamais is_correct (« Mes cours » ; espace élève).
SELECT st.course_id, st.quiz_id, st.position, st.title, st.is_final_quiz, st.is_open,
       r.status, r.best_score_percent, r.pass_threshold
FROM student_course_steps st
JOIN student_quiz_results r ON r.student_id = st.user_id AND r.quiz_id = st.quiz_id
WHERE st.user_id = :user_id AND st.step_type = 'quiz'
ORDER BY st.course_id, st.position;
