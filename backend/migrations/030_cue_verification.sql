CREATE TABLE alignment_results(replay_code text PRIMARY KEY REFERENCES cue_replays(code),result jsonb NOT NULL,
    cue_digest text NOT NULL CHECK(length(cue_digest)=64));
CREATE TABLE accepted_cues(run_code text NOT NULL,cue_code text NOT NULL,revision integer NOT NULL,
    replay_code text NOT NULL UNIQUE REFERENCES alignment_results(replay_code),certificate_ref text NOT NULL UNIQUE,
    confirmed_by text NOT NULL REFERENCES users(username),confirmed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_code,cue_code,revision),FOREIGN KEY(run_code,cue_code,revision) REFERENCES scene_cues(run_code,cue_code,revision));
