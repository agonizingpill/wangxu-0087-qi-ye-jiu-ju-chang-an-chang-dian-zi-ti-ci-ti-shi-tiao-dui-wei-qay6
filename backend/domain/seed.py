"""Install a fictional stage cycle, not a copy of a production."""
from psycopg.types.json import Jsonb


def seed(conn):
    conn.execute("INSERT INTO stage_runs VALUES ('PINE-DARK','松廊旧剧场第二幕',135) ON CONFLICT DO NOTHING")
    conn.execute(
        "INSERT INTO role_displays(code,run_code,character_code,position_ref) "
        "VALUES ('SCREEN-PINE','PINE-DARK','CHAR-SENTRY','LEFT-WING') ON CONFLICT DO NOTHING"
    )
    marks = [{"ms": index * 135, "intensity": value} for index, value in enumerate([.15, .82, .33, .77, .20, .63])]
    conn.execute("INSERT INTO scene_cues VALUES ('PINE-DARK','CUE-LANTERN',1,'CHAR-SENTRY',%s,'admin') ON CONFLICT DO NOTHING",
                 (Jsonb(marks),))
