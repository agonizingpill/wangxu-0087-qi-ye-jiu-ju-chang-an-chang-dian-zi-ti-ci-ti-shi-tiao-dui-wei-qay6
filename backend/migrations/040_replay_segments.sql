CREATE TABLE replay_segment_streams(
    run_code text NOT NULL,
    cue_code text NOT NULL,
    revision integer NOT NULL,
    replay_ref text NOT NULL,
    code text NOT NULL,
    screen_code text NOT NULL REFERENCES role_displays(code),
    window_code text NOT NULL REFERENCES crew_windows(code),
    position_ref text NOT NULL,
    total_segments integer,
    finalized_replay_code text REFERENCES cue_replays(code),
    created_by text NOT NULL REFERENCES users(username),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(run_code, cue_code, revision, replay_ref),
    UNIQUE(code),
    FOREIGN KEY(run_code, cue_code, revision) REFERENCES scene_cues(run_code, cue_code, revision)
);
CREATE TABLE replay_segments(
    run_code text NOT NULL,
    cue_code text NOT NULL,
    revision integer NOT NULL,
    replay_ref text NOT NULL,
    segment_no integer NOT NULL CHECK(segment_no >= 1),
    marks jsonb NOT NULL,
    content_hash text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(run_code, cue_code, revision, replay_ref, segment_no),
    FOREIGN KEY(run_code, cue_code, revision, replay_ref)
        REFERENCES replay_segment_streams(run_code, cue_code, revision, replay_ref)
);
