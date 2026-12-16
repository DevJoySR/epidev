-- Liste le parcours d'un élève dans un cours : blocs dans l'ordre (faits, ouverts ; seuil, meilleur score et droit de commencer pour un QCM), puis leçons spéciales débloquées.
SELECT position, step_type, lesson_id, quiz_id, title, is_final_quiz, is_done, is_open,
       pass_threshold, is_retakable, best_score_percent, is_above_threshold, can_start_attempt
FROM (
    SELECT st.position, st.step_type, st.lesson_id, st.quiz_id, st.title, st.is_final_quiz, st.is_done, st.is_open,
           q.pass_threshold, q.is_retakable, r.best_score_percent,
           CASE WHEN r.best_score_percent IS NULL THEN NULL
                ELSE r.best_score_percent >= q.pass_threshold END AS is_above_threshold,
           st.can_start_attempt
    FROM student_course_steps st
    LEFT JOIN quizzes q ON q.id = st.quiz_id
    LEFT JOIN student_quiz_results r ON r.student_id = st.user_id AND r.quiz_id = st.quiz_id
    WHERE st.course_id = :course_id AND st.user_id = :user_id
    UNION ALL
    SELECT NULL, kind, lesson_id, NULL, title, 0, is_done, 1, NULL, NULL, NULL, NULL, NULL
    FROM student_special_lessons
    WHERE course_id = :course_id AND user_id = :user_id AND is_unlocked = 1
)
ORDER BY position IS NULL, position, step_type = 'bonus';
