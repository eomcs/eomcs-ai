-- 회의실 예약 실습용 데이터베이스(SQLite). 사람과 예약은 모두 지어낸 값이다.
-- 이 데이터의 '오늘'은 2027-03-02(화)다. 회의실은 9시부터 18시까지 한 시간씩 빌린다.

PRAGMA foreign_keys = ON;

CREATE TABLE members (
    member_id  TEXT PRIMARY KEY,              -- M-01
    name       TEXT NOT NULL
);

CREATE TABLE rooms (
    room_id  TEXT PRIMARY KEY,                -- R-1
    name     TEXT NOT NULL,
    seats    INTEGER NOT NULL CHECK (seats > 0)
);

CREATE TABLE bookings (
    booking_id  INTEGER PRIMARY KEY,
    room_id     TEXT NOT NULL REFERENCES rooms (room_id),
    member_id   TEXT NOT NULL REFERENCES members (member_id),
    day         TEXT NOT NULL CHECK (day IS date(day)),          -- 2027-03-03처럼 YYYY-MM-DD만 받는다
    hour        INTEGER NOT NULL CHECK (typeof(hour) = 'integer' AND hour BETWEEN 9 AND 17),  -- 시작하는 시각. 정각만 받는다. 9는 9시~10시
    UNIQUE (room_id, day, hour)               -- 같은 방, 같은 시각에는 한 건뿐이다
);

INSERT INTO members VALUES ('M-01', '김하늘'), ('M-02', '이바다');

INSERT INTO rooms VALUES ('R-1', '햇살방', 4), ('R-2', '구름방', 8), ('R-3', '바람방', 12);

INSERT INTO bookings (room_id, member_id, day, hour) VALUES
    ('R-1', 'M-02', '2027-03-03', 14),
    ('R-2', 'M-02', '2027-03-03', 14),
    ('R-2', 'M-01', '2027-03-04', 10);
