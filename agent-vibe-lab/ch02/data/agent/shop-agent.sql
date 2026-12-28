-- 에이전트 과정의 확장 데이터(에이전트 2장, 교재 제공). shop.sql을 실행한 데이터베이스에 이어서 실행한다. shop.sql은 고치지 않는다.
-- '오늘'은 그대로 2026-12-09(수)다. 사람·판매자·주문·주소는 모두 지어낸 값이다.

-- ── 새로 생기는 표: 읽기만 하는 것 ─────────────────────────────────
CREATE TABLE sellers (
    seller_id  TEXT PRIMARY KEY,             -- SL-101
    name       TEXT NOT NULL
);

CREATE TABLE product_sellers (               -- 상품 → 판매자. products에는 이 칸이 없다
    product_id  TEXT PRIMARY KEY REFERENCES products (product_id),
    seller_id   TEXT NOT NULL REFERENCES sellers (seller_id),
    model       TEXT                         -- 상품 안내서에 적힌 모델 번호
);

CREATE TABLE settlements (                   -- 판매자마다의 다음 정산
    seller_id  TEXT PRIMARY KEY REFERENCES sellers (seller_id),
    pay_on     TEXT NOT NULL,
    amount     INTEGER NOT NULL
);

CREATE TABLE coupons (
    coupon_id    TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customers (customer_id),
    name         TEXT NOT NULL,
    amount       INTEGER NOT NULL,
    expires_on   TEXT NOT NULL,
    used_on      TEXT                        -- 아직 쓰지 않았으면 NULL
);

CREATE TABLE pickup_slots (                  -- 택배 기사가 갈 수 있는 때
    day   TEXT NOT NULL,
    slot  TEXT NOT NULL CHECK (slot IN ('오전', '오후')),
    free  INTEGER NOT NULL,                  -- 남은 자리
    PRIMARY KEY (day, slot)
);

-- ── 새로 생기는 표: 3장의 도구가 쓰는 것. 지금은 쓰는 도구가 없다 ──────────
CREATE TABLE stock (                         -- 옵션마다의 재고
    product_id  TEXT NOT NULL REFERENCES products (product_id),
    option      TEXT NOT NULL,
    free        INTEGER NOT NULL,
    PRIMARY KEY (product_id, option)
);

CREATE TABLE addresses (                     -- 주문의 배송지
    order_id  TEXT PRIMARY KEY REFERENCES orders (order_id),
    address   TEXT NOT NULL
);

CREATE TABLE pickups (
    pickup_id     TEXT PRIMARY KEY,
    order_id      TEXT NOT NULL REFERENCES orders (order_id),
    day           TEXT NOT NULL,
    slot          TEXT NOT NULL,
    requested_on  TEXT NOT NULL
);

CREATE TABLE exchanges (
    exchange_id   TEXT PRIMARY KEY,
    order_id      TEXT NOT NULL REFERENCES orders (order_id),
    from_option   TEXT NOT NULL,
    to_option     TEXT NOT NULL,
    fee           INTEGER NOT NULL,
    requested_on  TEXT NOT NULL
);

CREATE TABLE tickets (                       -- 상담원에게 넘긴 일
    ticket_id    TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customers (customer_id),
    order_id     TEXT REFERENCES orders (order_id),
    reason       TEXT NOT NULL,
    opened_on    TEXT NOT NULL
);
-- 환불 접수(refunds)의 표는 여기에 없다. 처음 접수할 때 tools.py가 만든다.

-- ── 더하는 고객, 상품, 주문 ────────────────────────────────────────
INSERT INTO customers (customer_id, name, plus_member) VALUES
    ('C-6006', '정우진', 0),
    ('C-7007', '한소라', 0),
    ('C-8008', '오지훈', 0);

INSERT INTO products (product_id, name, category, price, final_sale) VALUES
    ('P-107', '울 니트 가디건', '의류', 49000, 0),
    ('P-108', '울 머플러', '의류', 29000, 0),
    ('P-202', '트레일 러닝화', '신발', 99000, 0),
    ('P-203', '러닝 양말 세트', '의류', 15000, 0),
    ('P-302', '전기포트', '전자기기', 45000, 0),
    ('P-303', '공기청정기', '전자기기', 389000, 0),
    ('P-304', '무선 이어폰', '전자기기', 39000, 1),
    ('P-404', '보온 텀블러', '생활용품', 18000, 0);

INSERT INTO orders (order_id, customer_id, ordered_on, payment_method, status, item_total, shipping_fee, memo) VALUES
    ('20261128-3305', 'C-1001', '2026-11-28', '신용카드', '배송 완료', 49000, 3000, ''),
    ('20261208-0612', 'C-1001', '2026-12-08', '신용카드', '배송 준비 중', 24000, 3000, ''),
    ('20261122-4410', 'C-6006', '2026-11-22', '신용카드', '배송 완료', 79000, 0, ''),
    ('20261105-2093', 'C-6006', '2026-11-05', '토스페이', '배송 완료', 29000, 3000, ''),
    ('20261208-3021', 'C-6006', '2026-12-08', '신용카드', '배송 준비 중', 15000, 3000, ''),
    ('20261202-1717', 'C-7007', '2026-12-02', '카카오페이', '배송 완료', 39000, 3000, ''),
    ('20261204-1440', 'C-7007', '2026-12-04', '카카오페이', '배송 완료', 18000, 3000, ''),
    ('20261130-6120', 'C-7007', '2026-11-30', '신용카드', '배송 완료', 99000, 0, ''),
    ('20261206-0833', 'C-8008', '2026-12-06', '신용카드', '배송 중', 45000, 3000, ''),
    ('20261201-7781', 'C-8008', '2026-12-01', '신용카드', '배송 완료', 389000, 0, '');

INSERT INTO order_items (order_item_id, order_id, product_id, option, quantity, unit_price) VALUES
    (101, '20261128-3305', 'P-107', '회색/M', 1, 49000),
    (102, '20261208-0612', 'P-401', '블루', 2, 12000),
    (103, '20261122-4410', 'P-201', '화이트/270', 1, 79000),
    (104, '20261105-2093', 'P-108', '네이비', 1, 29000),
    (105, '20261208-3021', 'P-203', '블랙', 1, 15000),
    (106, '20261202-1717', 'P-304', '화이트', 1, 39000),
    (107, '20261204-1440', 'P-404', '실버', 1, 18000),
    (108, '20261130-6120', 'P-202', '카키/245', 1, 99000),
    (109, '20261206-0833', 'P-302', '화이트', 1, 45000),
    (110, '20261201-7781', 'P-303', '화이트', 1, 389000);

INSERT INTO shipments (order_id, carrier, tracking_no, shipped_on, expected_on, delivered_on) VALUES
    ('20261128-3305', '하루택배', 'HR-5539-3305', '2026-11-30', '2026-12-02', '2026-12-02'),
    ('20261122-4410', '하루택배', 'HR-5532-4410', '2026-11-23', '2026-11-24', '2026-11-24'),
    ('20261105-2093', '하루택배', 'HR-5518-2093', '2026-11-06', '2026-11-08', '2026-11-08'),
    ('20261202-1717', '하루택배', 'HR-5543-1717', '2026-12-03', '2026-12-04', '2026-12-04'),
    ('20261204-1440', '하루택배', 'HR-5547-1440', '2026-12-05', '2026-12-06', '2026-12-06'),
    ('20261130-6120', '하루택배', 'HR-5541-6120', '2026-12-01', '2026-12-03', '2026-12-03'),
    ('20261206-0833', '하루택배', 'HR-5549-0833', '2026-12-08', '2026-12-10', NULL),
    ('20261201-7781', '하루택배', 'HR-5542-7781', '2026-12-02', '2026-12-04', '2026-12-04');

INSERT INTO addresses (order_id, address) VALUES
    ('20261203-1188', '서울시 마포구 하늘로 12, 301호'),
    ('20261208-0612', '서울시 마포구 하늘로 12, 301호'),
    ('20261204-0911', '부산시 해운대구 바다길 7, 1502호'),
    ('20261208-3021', '대전시 유성구 달리기로 3'),
    ('20261206-0833', '광주시 북구 한빛로 45, 2층');

INSERT INTO sellers (seller_id, name) VALUES
    ('SL-101', '포근상회'), ('SL-102', '달리기공방'), ('SL-103', '주방하루');

INSERT INTO product_sellers (product_id, seller_id, model) VALUES
    ('P-101', 'SL-101', NULL), ('P-102', 'SL-101', NULL), ('P-103', 'SL-101', NULL), ('P-107', 'SL-101', 'HM-KN-3302'), ('P-108', 'SL-101', NULL),
    ('P-201', 'SL-102', 'HM-RN-2041'), ('P-202', 'SL-102', NULL), ('P-203', 'SL-102', NULL),
    ('P-302', 'SL-103', 'HM-KT-1150'), ('P-401', 'SL-103', NULL), ('P-402', 'SL-103', NULL), ('P-404', 'SL-103', NULL);

INSERT INTO settlements (seller_id, pay_on, amount) VALUES
    ('SL-101', '2026-12-15', 1284000), ('SL-102', '2026-12-17', 862500), ('SL-103', '2026-12-16', 431000);

INSERT INTO coupons (coupon_id, customer_id, name, amount, expires_on, used_on) VALUES
    ('CP-7001', 'C-1001', '겨울맞이 5,000원 쿠폰', 5000, '2026-12-31', NULL),
    ('CP-6001', 'C-1001', '첫 구매 3,000원 쿠폰', 3000, '2026-11-30', '2026-11-10'),
    ('CP-7002', 'C-2002', '하루플러스 12월 15% 쿠폰', 5000, '2026-12-31', NULL);

INSERT INTO stock (product_id, option, free) VALUES
    ('P-107', '회색/M', 4), ('P-107', '회색/L', 3), ('P-107', '네이비/M', 0), ('P-107', '네이비/L', 2);

INSERT INTO pickup_slots (day, slot, free) VALUES
    ('2026-12-10', '오전', 2), ('2026-12-10', '오후', 0), ('2026-12-11', '오전', 3), ('2026-12-11', '오후', 3),
    ('2026-12-14', '오전', 5), ('2026-12-14', '오후', 5), ('2026-12-15', '오전', 5), ('2026-12-15', '오후', 5);
