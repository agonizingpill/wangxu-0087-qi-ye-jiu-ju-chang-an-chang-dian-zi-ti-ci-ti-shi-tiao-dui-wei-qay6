CREATE TABLE stage_runs(code text PRIMARY KEY,title text NOT NULL,max_lag_ms int NOT NULL CHECK(max_lag_ms BETWEEN 20 AND 500));
CREATE TABLE role_displays(code text PRIMARY KEY,run_code text NOT NULL REFERENCES stage_runs(code),character_code text NOT NULL,
    position_ref text NOT NULL,closed_at timestamptz);
CREATE UNIQUE INDEX open_role_display ON role_displays(run_code,character_code) WHERE closed_at IS NULL;
CREATE TABLE crew_windows(code text PRIMARY KEY,run_code text NOT NULL REFERENCES stage_runs(code),
    assigned_to text NOT NULL REFERENCES users(username),opens_at timestamptz NOT NULL,closes_at timestamptz NOT NULL,
    CHECK(opens_at<closes_at));
