-- In-app feedback / issue reports. Accessed only by the backend with the service-role key;
-- the API enforces teacher/creator authorization, so no client-facing policies are granted.
CREATE TABLE public.feedback_reports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    user_id uuid,
    source_role text NOT NULL CHECK (source_role IN ('student', 'teacher', 'escalated_student', 'guest', 'unassigned')),
    teacher_id uuid,
    class_id uuid,
    priority text NOT NULL DEFAULT 'important' CHECK (priority IN ('critical', 'important', 'suggestion', 'trivial')),
    status text NOT NULL CHECK (status IN (
        'pending_teacher', 'teacher_resolved', 'new', 'escalated',
        'reviewed', 'in_progress', 'resolved', 'dismissed'
    )),
    message text NOT NULL,
    screenshot text,
    has_screenshot boolean NOT NULL DEFAULT false,
    contact_name text,
    contact_email text,
    topic_id text,
    route text,
    context jsonb NOT NULL DEFAULT '{}'::jsonb,
    static_version text,
    ip_hash text,
    teacher_note text,
    creator_note text,
    escalated_at timestamptz,
    resolved_at timestamptz
);

CREATE INDEX feedback_reports_teacher_status_idx ON public.feedback_reports (teacher_id, status);
CREATE INDEX feedback_reports_status_priority_idx ON public.feedback_reports (status, priority, created_at DESC);
CREATE INDEX feedback_reports_topic_idx ON public.feedback_reports (topic_id);
CREATE INDEX feedback_reports_rate_user_idx ON public.feedback_reports (user_id, created_at DESC);
CREATE INDEX feedback_reports_rate_ip_idx ON public.feedback_reports (ip_hash, created_at DESC);

ALTER TABLE public.feedback_reports ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.feedback_reports FROM PUBLIC, anon, authenticated;
