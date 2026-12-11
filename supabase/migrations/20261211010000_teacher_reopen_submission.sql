-- Allow teachers to reopen a single student's submitted assessment by deleting
-- that student's row in public.assessment_submissions for assessments belonging
-- to the teacher's own classes.

DROP POLICY IF EXISTS assessment_submissions_teacher_delete ON public.assessment_submissions;
CREATE POLICY assessment_submissions_teacher_delete ON public.assessment_submissions
FOR DELETE TO authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
);
