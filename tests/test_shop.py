"""Интеграционные тесты на отдельной PostgreSQL БД pc_shop_lab4_test."""
import os
import sys
import uuid
from datetime import date
from pathlib import Path
import psycopg
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import create_app
ADMIN='11111111-1111-4111-8111-111111111101'
OP='11111111-1111-4111-8111-111111111102'
USER='11111111-1111-4111-8111-111111111103'
PRODUCT='22222222-2222-4222-8222-222222222201'
ORDER='33333333-3333-4333-8333-333333333301'
INVOICE='44444444-4444-4444-8444-444444444401'
DSN=os.getenv('TEST_DATABASE_URL','dbname=pc_shop_lab4_test')

@pytest.fixture
def client():
    with psycopg.connect(DSN,autocommit=True) as db:
        assert db.info.dbname.endswith('_test'), 'Нужна отдельная БД с суффиксом _test'
        db.execute('DROP SCHEMA public CASCADE; CREATE SCHEMA public')
        db.execute((Path(__file__).resolve().parents[1]/'sql/01_schema_seed.sql').read_text())
    app=create_app({'TESTING':True,'DATABASE_URL':DSN,'RATE_LIMIT':10000})
    c=app.test_client()
    for name in ('admin','operator','buyer'):
        r=c.post('/api/v1/auth/login',json={'email':name+'@shop.example','password':'Study12345!'})
        assert r.status_code==200
    return c

def call(c,method,path,actor=None,data=None,status=200,code=None):
    kwargs={'headers':{'X-User-Id':actor}} if actor else {}
    if data is not None:kwargs['json']=data
    r=c.open('/api/v1'+path,method=method,**kwargs)
    assert r.status_code==status,(method,path,r.status_code,r.json)
    if code:assert r.json['error']['code']==code
    return r.json.get('data',r.json)


def test_registration_reset_logout(client):
    c=client;d={'email':'New.User@shop.example','password':'User12345!','fullName':'Новый Покупатель','phone':'+375291234567'}
    a=call(c,'POST','/auth/register',data=d,status=201)
    call(c,'POST','/auth/register',data=d,status=409,code='EMAIL_ALREADY_EXISTS')
    call(c,'POST','/auth/login',data={'email':a['email'],'password':d['password']},status=403,code='EMAIL_NOT_CONFIRMED')
    call(c,'POST','/auth/confirm-email',data={'email':a['email']})
    call(c,'POST','/auth/confirm-email',data={'email':a['email']},status=409,code='EMAIL_ALREADY_CONFIRMED')
    call(c,'POST','/auth/login',data={'email':a['email'],'password':d['password']})
    profile=call(c,'GET','/account',a['accountId']);assert 'password_hash' not in profile
    call(c,'POST','/auth/logout',a['accountId'])
    call(c,'GET','/account',a['accountId'],status=401,code='UNAUTHORIZED')
    call(c,'POST','/auth/password-reset',data={'email':a['email'],'newPassword':'Next12345!'})
    call(c,'POST','/auth/login',data={'email':a['email'],'password':d['password']},status=401,code='INVALID_CREDENTIALS')
    call(c,'POST','/auth/login',data={'email':a['email'],'password':'Next12345!'})


def test_product_crud_and_validation(client):
    c=client
    call(c,'GET','/products?available=true&minPrice=100.00&maxPrice=500.00')
    call(c,'GET','/products/'+PRODUCT)
    d={'sku':'TEST-1','name':'Тестовый товар','category':'Память','manufacturer':'Test','characteristics':{},'price':'5.50','available':True}
    product=call(c,'POST','/products',OP,d,201)
    call(c,'POST','/products',OP,d,409,'SKU_ALREADY_EXISTS')
    call(c,'PATCH','/products/'+product['id'],OP,{'price':'6.00'})
    call(c,'PATCH','/products/'+product['id'],OP,{'price':'0.00'},400,'VALIDATION_ERROR')
    call(c,'DELETE','/products/'+product['id'],OP,status=403,code='FORBIDDEN')
    call(c,'DELETE','/products/'+product['id'],ADMIN)
    call(c,'GET','/products/'+product['id'],status=404,code='PRODUCT_NOT_FOUND')
    call(c,'DELETE','/products/'+PRODUCT,ADMIN,status=409,code='PRODUCT_IN_USE')


def new_order(c):
    return call(c,'POST','/orders',USER,{'items':[{'productId':PRODUCT,'quantity':1},{'productId':PRODUCT,'quantity':2}], 'recipientName':'Иванов Павел','recipientPhone':'+375291234567'},201)


def test_order_invoice_complete_flow(client):
    c=client;order=new_order(c);oid=order['id'];assert order['total']=='1050.00';assert len(order['items'])==1
    call(c,'GET','/orders',USER);call(c,'GET','/orders/'+oid,USER)
    order=call(c,'PATCH','/orders/'+oid,USER,{'items':[{'productId':PRODUCT,'quantity':2}]});assert order['total']=='700.00'
    call(c,'POST','/invoices',OP,{'orderId':oid,'number':'TEST-INV','date':date.today().isoformat()},409,'INVALID_STATUS')
    for s in ('PROCESSING','READY','COMPLETED'):call(c,'PATCH','/orders/'+oid+'/status',OP,{'status':s})
    inv=call(c,'POST','/invoices',OP,{'orderId':oid,'number':'TEST-INV','date':date.today().isoformat()},201);iid=inv['id'];assert inv['total']=='700.00'
    call(c,'POST','/invoices',OP,{'orderId':oid,'number':'OTHER','date':date.today().isoformat()},409,'INVOICE_ALREADY_EXISTS')
    call(c,'GET','/invoices/'+iid,USER,status=403,code='FORBIDDEN')
    call(c,'GET','/invoices',OP)
    call(c,'PATCH','/invoices/'+iid,OP,{'number':'TEST-INV-2'})
    call(c,'POST','/invoices/'+iid+'/issue',OP)
    call(c,'GET','/invoices/'+iid,USER)
    call(c,'PATCH','/invoices/'+iid,OP,{'number':'ILLEGAL'},409,'INVALID_STATUS')
    call(c,'POST','/invoices/'+iid+'/cancel',OP,{'reason':'Ошибка'},403,'FORBIDDEN')
    call(c,'POST','/invoices/'+iid+'/cancel',ADMIN,{'reason':'Ошибка оформления'})
    call(c,'GET','/invoices/'+iid,USER,status=403,code='FORBIDDEN')
    call(c,'POST','/invoices/'+iid+'/cancel',ADMIN,{'reason':'Повтор'},409,'INVALID_STATUS')
    assert call(c,'GET','/orders/'+oid,USER)['status']=='COMPLETED'


def test_deletion_and_ownership(client):
    c=client;oid=new_order(c)['id']
    with psycopg.connect(DSN) as db:
        db.execute("INSERT INTO accounts(email,password_hash,full_name,phone,role,email_confirmed,is_logged_in) SELECT 'other@shop.example',password_hash,'Другой','12345','USER',true,true FROM accounts WHERE id=%s",(USER,))
        other=str(db.execute("SELECT id FROM accounts WHERE email='other@shop.example'").fetchone()[0])
    call(c,'GET','/orders/'+oid,other,status=403,code='FORBIDDEN')
    call(c,'DELETE','/orders/'+oid,USER)
    call(c,'GET','/orders/'+oid,USER,status=404,code='ORDER_NOT_FOUND')
    oid=new_order(c)['id']
    for s in ('PROCESSING','READY','COMPLETED'):call(c,'PATCH','/orders/'+oid+'/status',OP,{'status':s})
    inv=call(c,'POST','/invoices',OP,{'orderId':oid,'number':'DELETE-DRAFT','date':date.today().isoformat()},201)
    call(c,'DELETE','/invoices/'+inv['id'],ADMIN)
    call(c,'POST','/invoices',OP,{'orderId':oid,'number':'RECREATE','date':date.today().isoformat()},201)


def test_operators_and_blocking(client):
    c=client;call(c,'GET','/operators',ADMIN);call(c,'GET','/operators/'+OP,ADMIN)
    op=call(c,'POST','/operators',ADMIN,{'email':'op2@shop.example','password':'Operator123!','fullName':'Оператор Второй','phone':'12345'},201)
    call(c,'POST','/auth/confirm-email',data={'email':op['email']})
    call(c,'POST','/auth/login',data={'email':op['email'],'password':'Operator123!'})
    call(c,'PATCH','/operators/'+op['id'],ADMIN,{'fullName':'Оператор 2','isBlocked':True})
    call(c,'GET','/account',op['id'],status=403,code='ACCOUNT_BLOCKED')
    call(c,'PATCH','/operators/'+op['id'],ADMIN,{'isBlocked':False})
    call(c,'GET','/account',op['id'],status=401,code='UNAUTHORIZED')
    call(c,'POST','/auth/login',data={'email':op['email'],'password':'Operator123!'})
    call(c,'GET','/operators',USER,status=403,code='FORBIDDEN')


def test_middleware_and_bad_inputs(client):
    c=client
    call(c,'GET','/orders',status=401,code='UNAUTHORIZED')
    call(c,'GET','/products/not-a-uuid',status=400,code='VALIDATION_ERROR')
    call(c,'PATCH','/products/'+PRODUCT,OP,{},400,'VALIDATION_ERROR')
    call(c,'POST','/auth/login',ADMIN,{'email':'x@y.test','password':'12345678'},403,'ALREADY_AUTHENTICATED')
    call(c,'GET','/products?minPrice=500.00&maxPrice=100.00',status=400,code='VALIDATION_ERROR')
    call(c,'POST','/orders',USER,{'items':[{'productId':PRODUCT,'quantity':True}],'recipientName':'Имя','recipientPhone':'12345'},400,'VALIDATION_ERROR')
    call(c,'POST','/orders',USER,{'items':[{'productId':PRODUCT,'quantity':1,'price':'0.01'}],'recipientName':'Имя','recipientPhone':'12345'},400,'VALIDATION_ERROR')
    call(c,'GET','/products?search=%27%20OR%201=1--')
    assert c.post('/api/v1/auth/login',data='x',content_type='text/plain').status_code==415
    assert c.post('/api/v1/auth/login',data='{',content_type='application/json').status_code==400


def test_rate_limit(client):
    app=create_app({'DATABASE_URL':DSN,'RATE_LIMIT':3,'RATE_WINDOW':0.1});c=app.test_client()
    for _ in range(3):assert c.post('/api/v1/time-to-words',json={'time':'12.01.20'}).status_code==200
    r=c.post('/api/v1/time-to-words',json={'time':'12.01.20'});assert r.status_code==429;assert int(r.headers['Retry-After'])>=1
    assert r.json['error']['code']=='TOO_MANY_REQUESTS'
    import time;time.sleep(.12)
    assert c.post('/api/v1/time-to-words',json={'time':'12.01.20'}).status_code==200


def test_lab3_and_docs(client):
    r=client.post('/api/v1/time-to-words',json={'time':'12.01.20'});assert r.json['result']=='двенадцать часов одна минута двадцать секунд'
    for path in ('/','/time','/docs','/openapi.yaml'):assert client.get(path).status_code==200


def test_concurrent_invoice_creation(client):
    from concurrent.futures import ThreadPoolExecutor
    oid=new_order(client)['id']
    for s in ('PROCESSING','READY','COMPLETED'):call(client,'PATCH','/orders/'+oid+'/status',OP,{'status':s})
    app=create_app({'DATABASE_URL':DSN,'RATE_LIMIT':10000})
    def create(n):
        with app.test_client() as c:
            r=c.post('/api/v1/invoices',headers={'X-User-Id':OP},json={'orderId':oid,'number':'CONCURRENT-'+str(n),'date':date.today().isoformat()})
            return r.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(create,[1,2]))
    assert sorted(codes)==[201,409]
    with psycopg.connect(DSN) as db:assert db.execute('SELECT count(*) FROM invoices WHERE order_id=%s',(oid,)).fetchone()[0]==1
