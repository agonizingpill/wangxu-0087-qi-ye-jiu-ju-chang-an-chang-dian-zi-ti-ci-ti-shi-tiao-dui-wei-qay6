CREATE TABLE scene_cues(run_code text REFERENCES stage_runs(code),cue_code text NOT NULL,revision integer CHECK(revision>0),
    character_code text NOT NULL,reference_marks jsonb NOT NULL,edited_by text NOT NULL REFERENCES users(username),
    PRIMARY KEY(run_code,cue_code,revision));
CREATE TABLE cue_replays(code text PRIMARY KEY,run_code text NOT NULL,cue_code text NOT NULL,revision integer NOT NULL,
    screen_code text NOT NULL REFERENCES role_displays(code),window_code text NOT NULL REFERENCES crew_windows(code),
    replay_ref text NOT NULL UNIQUE,observed_marks jsonb NOT NULL,captured_by text NOT NULL REFERENCES users(username),
    captured_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(run_code,cue_code,revision) REFERENCES scene_cues(run_code,cue_code,revision));
