-- ЛР2. Магазин компьютерных комплектующих. Занько А. С., 2520.
-- PostgreSQL. Выполнять в отдельной пустой учебной БД: psql -d pc_shop -f FILE.sql
-- Требуется разрешение на CREATE EXTENSION pgcrypto.
BEGIN;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE FUNCTION touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at=now(); RETURN NEW; END; $$;
CREATE TABLE accounts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 email varchar(320) NOT NULL UNIQUE CHECK(email=lower(email) AND position('@' in email)>1),
 password_hash text NOT NULL,
 full_name varchar(200) NOT NULL CHECK(btrim(full_name)<>''),
 phone varchar(32) NOT NULL CHECK(length(phone) BETWEEN 5 AND 32),
 role varchar(16) NOT NULL CHECK(role IN ('USER','OPERATOR','ADMIN')),
 email_confirmed boolean NOT NULL DEFAULT false,
 is_logged_in boolean NOT NULL DEFAULT false,
 is_blocked boolean NOT NULL DEFAULT false,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 CHECK(NOT is_logged_in OR (email_confirmed AND NOT is_blocked))
);
CREATE TABLE products (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 sku varchar(50) NOT NULL UNIQUE CHECK(btrim(sku)<>''),
 name varchar(200) NOT NULL CHECK(btrim(name)<>''),
 category varchar(100) NOT NULL CHECK(btrim(category)<>''),
 manufacturer varchar(100) NOT NULL CHECK(btrim(manufacturer)<>''),
 characteristics jsonb NOT NULL CHECK(jsonb_typeof(characteristics)='object'),
 price numeric(12,2) NOT NULL CHECK(price>0), available boolean NOT NULL DEFAULT true,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE orders (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 buyer_id uuid NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
 recipient_name varchar(200) NOT NULL CHECK(btrim(recipient_name)<>''),
 recipient_phone varchar(32) NOT NULL CHECK(length(recipient_phone) BETWEEN 5 AND 32),
 items jsonb NOT NULL CHECK(jsonb_typeof(items)='array') CHECK(jsonb_array_length(items)>0),
 total numeric(12,2) NOT NULL CHECK(total>0),
 status varchar(16) NOT NULL DEFAULT 'NEW' CHECK(status IN ('NEW','PROCESSING','READY','COMPLETED','CANCELLED')),
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE invoices (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 order_id uuid NOT NULL UNIQUE REFERENCES orders(id) ON DELETE RESTRICT,
 number varchar(50) NOT NULL UNIQUE CHECK(btrim(number)<>''), invoice_date date NOT NULL,
 recipient_name varchar(200) NOT NULL CHECK(btrim(recipient_name)<>''),
 recipient_phone varchar(32) NOT NULL CHECK(length(recipient_phone) BETWEEN 5 AND 32),
 items jsonb NOT NULL CHECK(jsonb_typeof(items)='array') CHECK(jsonb_array_length(items)>0),
 total numeric(12,2) NOT NULL CHECK(total>0),
 status varchar(16) NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','ISSUED','CANCELLED')),
 cancel_reason varchar(500),
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 CHECK ((status='CANCELLED' AND cancel_reason IS NOT NULL AND btrim(cancel_reason)<>'')
     OR (status<>'CANCELLED' AND cancel_reason IS NULL))
);
CREATE INDEX orders_buyer_idx ON orders(buyer_id);
CREATE INDEX orders_status_date_idx ON orders(status,created_at);
CREATE INDEX invoices_status_date_idx ON invoices(status,invoice_date);
CREATE TRIGGER accounts_touch BEFORE UPDATE ON accounts FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER products_touch BEFORE UPDATE ON products FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER orders_touch BEFORE UPDATE ON orders FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE TRIGGER invoices_touch BEFORE UPDATE ON invoices FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
INSERT INTO accounts(id,email,password_hash,full_name,phone,role,email_confirmed,is_logged_in) VALUES ('11111111-1111-4111-8111-111111111101','admin@shop.example',crypt(encode(digest('Study12345!','sha256'),'hex'),gen_salt('bf')),'Занько Арсений Сергеевич','+375291234567','ADMIN',true,false);
INSERT INTO accounts(id,email,password_hash,full_name,phone,role,email_confirmed,is_logged_in) VALUES ('11111111-1111-4111-8111-111111111102','operator@shop.example',crypt(encode(digest('Study12345!','sha256'),'hex'),gen_salt('bf')),'Петров Иван Сергеевич','+375291234567','OPERATOR',true,false);
INSERT INTO accounts(id,email,password_hash,full_name,phone,role,email_confirmed,is_logged_in) VALUES ('11111111-1111-4111-8111-111111111103','buyer@shop.example',crypt(encode(digest('Study12345!','sha256'),'hex'),gen_salt('bf')),'Иванов Павел Андреевич','+375291234567','USER',true,false);
INSERT INTO products(id,sku,name,category,manufacturer,price,characteristics) VALUES ('22222222-2222-4222-8222-222222222201','CPU-5600','Процессор Ryzen 5 5600','Процессоры','AMD',350.00,'{"socket": "AM4", "cores": 6}');
INSERT INTO products(id,sku,name,category,manufacturer,price,characteristics) VALUES ('22222222-2222-4222-8222-222222222202','RAM-16','Оперативная память 16 ГБ','Оперативная память','Kingston',120.00,'{"capacityGb": 16, "type": "DDR4"}');
INSERT INTO orders(id,buyer_id,recipient_name,recipient_phone,items,total,status) VALUES ('33333333-3333-4333-8333-333333333301','11111111-1111-4111-8111-111111111103','Иванов Павел Андреевич','+375291234567','[{"productId": "22222222-2222-4222-8222-222222222201", "name": "Процессор Ryzen 5 5600", "quantity": 1, "price": "350.00"}, {"productId": "22222222-2222-4222-8222-222222222202", "name": "Оперативная память 16 ГБ", "quantity": 2, "price": "120.00"}]',590.00,'COMPLETED');
INSERT INTO orders(id,buyer_id,recipient_name,recipient_phone,items,total,status) VALUES ('33333333-3333-4333-8333-333333333302','11111111-1111-4111-8111-111111111103','Иванов Павел Андреевич','+375291234567','[{"productId": "22222222-2222-4222-8222-222222222201", "name": "Процессор Ryzen 5 5600", "quantity": 1, "price": "350.00"}, {"productId": "22222222-2222-4222-8222-222222222202", "name": "Оперативная память 16 ГБ", "quantity": 2, "price": "120.00"}]',590.00,'NEW');
INSERT INTO invoices(id,order_id,number,invoice_date,recipient_name,recipient_phone,items,total,status) SELECT '44444444-4444-4444-8444-444444444401',id,'НК-2026-001','2026-12-11',recipient_name,recipient_phone,items,total,'ISSUED' FROM orders WHERE id='33333333-3333-4333-8333-333333333301';
COMMIT;
-- Проверка наполнения: 3 accounts, 2 products, 2 orders, 1 invoices.
SELECT 'accounts' AS table_name,count(*) FROM accounts UNION ALL SELECT 'products',count(*) FROM products UNION ALL SELECT 'orders',count(*) FROM orders UNION ALL SELECT 'invoices',count(*) FROM invoices;
