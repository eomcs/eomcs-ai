-- 하루마켓 실습용 데이터베이스(SQLite). 사람·주문·송장 번호는 모두 지어낸 값이다.
-- 이 데이터의 '오늘'은 2026-12-09(수)다. 그 뒤에 일어난 일은 들어 있지 않다.

PRAGMA foreign_keys = ON;

CREATE TABLE customers (
    customer_id  TEXT PRIMARY KEY,            -- C-1001
    name         TEXT NOT NULL,
    plus_member  INTEGER NOT NULL DEFAULT 0   -- 하루플러스 회원이면 1
                 CHECK (plus_member IN (0, 1))
);

CREATE TABLE products (
    product_id  TEXT PRIMARY KEY,             -- P-101
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,                -- 의류, 신발, 전자기기, 생활용품, 화장품, 식품
    price       INTEGER NOT NULL CHECK (price >= 0),
    final_sale  INTEGER NOT NULL DEFAULT 0    -- [반품 불가 특가] 상품이면 1
                CHECK (final_sale IN (0, 1))
);

CREATE TABLE orders (
    order_id        TEXT PRIMARY KEY,         -- 20261203-1188
    customer_id     TEXT NOT NULL REFERENCES customers (customer_id),
    ordered_on      TEXT NOT NULL,            -- 날짜는 모두 YYYY-MM-DD
    payment_method  TEXT NOT NULL,
    status          TEXT NOT NULL
                    CHECK (status IN ('결제 대기', '배송 준비 중', '배송 중', '배송 완료', '주문 취소')),
    item_total      INTEGER NOT NULL,         -- 상품 합계
    shipping_fee    INTEGER NOT NULL,         -- 고객이 낸 배송비(무료배송이면 0)
    memo            TEXT NOT NULL DEFAULT ''  -- 고객이 남긴 배송 메모
);

CREATE TABLE order_items (
    order_item_id  INTEGER PRIMARY KEY,       -- 주문 안의 상품 한 줄을 가리키는 번호
    order_id       TEXT NOT NULL REFERENCES orders (order_id),
    product_id     TEXT NOT NULL REFERENCES products (product_id),
    option         TEXT NOT NULL DEFAULT '',  -- 색상/사이즈
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    unit_price     INTEGER NOT NULL           -- 주문할 때의 가격
);

CREATE TABLE shipments (
    order_id      TEXT PRIMARY KEY REFERENCES orders (order_id),
    carrier       TEXT NOT NULL,
    tracking_no   TEXT NOT NULL,
    shipped_on    TEXT NOT NULL,
    expected_on   TEXT NOT NULL,              -- 도착 예정일
    delivered_on  TEXT                        -- 아직 도착하지 않았으면 NULL
);

INSERT INTO customers (customer_id, name, plus_member) VALUES
    ('C-1001', '김하늘', 0),
    ('C-2002', '이바다', 1),
    ('C-3003', '박가람', 0),
    ('C-4004', '최누리', 1),
    ('C-5005', '정다온', 0);

INSERT INTO products (product_id, name, category, price, final_sale) VALUES
    ('P-101', '겨울 패딩 점퍼', '의류', 89000, 0),
    ('P-102', '경량 패딩 조끼', '의류', 59000, 0),
    ('P-103', '롱패딩 코트', '의류', 129000, 0),
    ('P-104', '옥스퍼드 셔츠', '의류', 35000, 0),
    ('P-105', '슬랙스', '의류', 42000, 0),
    ('P-106', '린넨 원피스', '의류', 29900, 1),
    ('P-201', '러닝화', '신발', 79000, 0),
    ('P-301', '블루투스 스피커', '전자기기', 45000, 0),
    ('P-401', '세라믹 머그컵', '생활용품', 12000, 0),
    ('P-402', '티스푼 세트', '생활용품', 8500, 0),
    ('P-403', '극세사 이불', '생활용품', 50000, 0),
    ('P-501', '립스틱', '화장품', 18000, 0),
    ('P-502', '핸드크림', '화장품', 9000, 0),
    ('P-601', '견과 선물 세트', '식품', 17500, 0);

INSERT INTO orders (order_id, customer_id, ordered_on, payment_method, status, item_total, shipping_fee, memo) VALUES
    ('20261110-0756', 'C-1001', '2026-11-10', '신용카드', '배송 완료', 79000, 0, ''),
    ('20261125-0317', 'C-1001', '2026-11-25', '카카오페이', '배송 완료', 32500, 3000, '깨지기 쉬운 물건이니 조심해 주세요.'),
    ('20261203-1188', 'C-1001', '2026-12-03', '신용카드', '배송 준비 중', 89000, 0, '부재 시 문 앞에 놓아 주세요.'),
    ('20261118-0623', 'C-2002', '2026-11-18', '신용카드', '배송 완료', 36000, 0, ''),
    ('20261201-0042', 'C-2002', '2026-12-01', '토스페이', '배송 완료', 59000, 0, '경비실에 맡겨 주세요.'),
    ('20261204-0911', 'C-2002', '2026-12-04', '신용카드', '배송 중', 129000, 0, '도착 전에 전화 주세요.'),
    ('20261120-0534', 'C-3003', '2026-11-20', '신용카드', '배송 완료', 77000, 0, ''),
    ('20261127-0208', 'C-3003', '2026-11-27', '토스페이', '배송 완료', 29900, 3000, ''),
    ('20261205-0450', 'C-3003', '2026-12-05', '휴대폰 결제', '배송 중', 45000, 3000, '부재 시 문 앞에 놓아 주세요.'),
    ('20261130-0777', 'C-4004', '2026-11-30', '무통장 입금', '주문 취소', 50000, 0, ''),
    ('20261208-0015', 'C-4004', '2026-12-08', '무통장 입금', '결제 대기', 35000, 0, '');

INSERT INTO order_items (order_item_id, order_id, product_id, option, quantity, unit_price) VALUES
    (1, '20261110-0756', 'P-201', '블랙/260', 1, 79000),
    (2, '20261125-0317', 'P-401', '화이트', 2, 12000),
    (3, '20261125-0317', 'P-402', '', 1, 8500),
    (4, '20261203-1188', 'P-101', '블랙/L', 1, 89000),
    (5, '20261118-0623', 'P-501', '로즈', 1, 18000),
    (6, '20261118-0623', 'P-502', '', 2, 9000),
    (7, '20261201-0042', 'P-102', '네이비/M', 1, 59000),
    (8, '20261204-0911', 'P-103', '그레이/M', 1, 129000),
    (9, '20261120-0534', 'P-104', '화이트/100', 1, 35000),
    (10, '20261120-0534', 'P-105', '블랙/30', 1, 42000),
    (11, '20261127-0208', 'P-106', '베이지/FREE', 1, 29900),
    (12, '20261205-0450', 'P-301', '블랙', 1, 45000),
    (13, '20261130-0777', 'P-403', '아이보리/Q', 1, 50000),
    (14, '20261208-0015', 'P-601', '', 2, 17500);

INSERT INTO shipments (order_id, carrier, tracking_no, shipped_on, expected_on, delivered_on) VALUES
    ('20261110-0756', '하루택배', 'HR-5521-0756', '2026-11-12', '2026-11-13', '2026-11-13'),
    ('20261125-0317', '하루택배', 'HR-5534-0317', '2026-11-26', '2026-11-28', '2026-11-28'),
    ('20261118-0623', '하루택배', 'HR-5528-0623', '2026-11-19', '2026-11-21', '2026-11-21'),
    ('20261201-0042', '하루택배', 'HR-5540-0042', '2026-12-02', '2026-12-04', '2026-12-04'),
    ('20261204-0911', '하루택배', 'HR-5546-0911', '2026-12-08', '2026-12-10', NULL),
    ('20261120-0534', '하루택배', 'HR-5530-0534', '2026-11-24', '2026-11-26', '2026-11-26'),
    ('20261127-0208', '하루택배', 'HR-5537-0208', '2026-11-30', '2026-12-01', '2026-12-01'),
    ('20261205-0450', '하루택배', 'HR-5548-0450', '2026-12-08', '2026-12-10', NULL);
