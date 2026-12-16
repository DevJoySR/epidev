-- Rend un QCM repassable (1) ou non (0) ; un QCM non repassable ne peut plus être commencé après une tentative soumise.
UPDATE quizzes
SET is_retakable = :is_retakable
WHERE id = :id;
