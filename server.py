"""ЛР3 + ЛР4: учебный REST API магазина, Flask и PostgreSQL."""
import argparse
import json
import logging
import math
import os
import re
import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from flask import Flask, g, request, jsonify, send_file
from werkzeug.exceptions import HTTPException
from time_words import InputError, time_to_words

ROOT = Path(__file__).parent
ALL = ('USER', 'OPERATOR', 'ADMIN')
STAFF = ('OPERATOR', 'ADMIN')
FIELDS = {'full_name':'fullName','email_confirmed':'emailConfirmed','is_blocked':'isBlocked',
 'created_at':'createdAt','updated_at':'updatedAt','buyer_id':'buyerId',
 'recipient_name':'recipientName','recipient_phone':'recipientPhone',
 'order_id':'orderId','invoice_date':'date','cancel_reason':'cancelReason'}

class ApiError(Exception):
    def __init__(self, status, code, message, field=None):
        self.status, self.code, self.message = status, code, message
        self.details = [{'field':field,'message':message}] if field else []

def fail(status, code, message, field=None):
    raise ApiError(status, code, message, field)

def valid(message, field=None):
    fail(400, 'VALIDATION_ERROR', message, field)

def uid(value, field='id'):
    try: return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError): valid('Ожидается UUID', field)

def text(value, field, limit=200, minimum=1):
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= limit:
        valid(f'Строка от {minimum} до {limit} символов',field)
    return value.strip()

def phone(value, field='phone'):
    value=text(value,field,32,5)
    if not re.fullmatch(r'[+0-9 ()-]+',value): valid('Некорректный телефон',field)
    return value

def email(value):
    value=text(value,'email',320).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value): valid('Некорректный email','email')
    return value

def password(value, field='password'):
    if not isinstance(value,str) or not 8<=len(value)<=128 or not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        valid('Пароль: 8–128 символов, минимум буква и цифра',field)
    return value

def money(value, field='price'):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{1,10}\.[0-9]{2}',value): valid('Цена — строка с двумя знаками после точки',field)
    result=Decimal(value)
    if not 0<result<=Decimal('9999999999.99'): valid('Сумма вне диапазона numeric(12,2)',field)
    return result

def day(value,field='date',future=False):
    try:
        if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): raise ValueError()
        result=date.fromisoformat(value)
    except ValueError: valid('Ожидается действительная дата YYYY-MM-DD',field)
    if future and result>date.today(): valid('Дата не может быть будущей',field)
    return result

def boolean(value,field):
    if type(value) is not bool: valid('Ожидается boolean',field)
    return value

def body(allowed, required=()):
    if request.mimetype!='application/json': fail(415,'UNSUPPORTED_MEDIA_TYPE','Ожидается application/json')
    data=request.get_json(silent=True)
    if not isinstance(data,dict): valid('Ожидается JSON object')
    if set(data)-set(allowed): valid('Неизвестные поля: '+', '.join(sorted(set(data)-set(allowed))))
    for key in required:
        if key not in data: valid('Обязательное поле',key)
    if not data: valid('Пустое тело запроса')
    return data

def resource(row):
    if row is None:return None
    result={}
    for key,value in row.items():
        if key in ('password_hash','is_logged_in'):continue
        if isinstance(value,Decimal):value=f'{value:.2f}'
        elif isinstance(value,(date,datetime)):value=value.isoformat()
        elif isinstance(value,UUID):value=str(value)
        result[FIELDS.get(key,key)]=value
    return result

def one(query,params=()):return g.db.execute(query,params).fetchone()
def many(query,params=()):return g.db.execute(query,params).fetchall()
def get(table,id,code,lock=False):
    # table is always a hard-coded identifier selected by the application.
    row=one(f'SELECT * FROM {table} WHERE id=%s'+(' FOR UPDATE' if lock else ''),(uid(id),))
    if not row: fail(404,code,'Запись не найдена')
    return row

def shared_lock():g.db.execute('SELECT pg_advisory_xact_lock(2520)')
def own(order):
    if g.user['role']=='USER' and order['buyer_id']!=g.user['id']:fail(403,'FORBIDDEN','Нет доступа к чужому заказу')
def status(row,allowed):
    if row['status'] not in allowed:fail(409,'INVALID_STATUS','Операция запрещена текущим статусом')
def ok(value,status=200):return jsonify(data=value),status

def update(table,id,changes):
    keys=list(changes)
    values=[Jsonb(v) if k in ('items','characteristics') else v for k,v in changes.items()]
    return one(f"UPDATE {table} SET "+', '.join(k+'=%s' for k in keys)+' WHERE id=%s RETURNING *',(*values,id))

def order_items(values):
    if not isinstance(values,list) or not 1<=len(values)<=100:valid('Нужен массив из 1–100 товаров','items')
    quantities={}
    for item in values:
        if not isinstance(item,dict) or set(item)!={'productId','quantity'}:valid('Строка: productId и quantity','items')
        id=uid(item['productId'],'productId');n=item['quantity']
        if type(n) is not int or not 1<=n<=10000:valid('Количество: целое 1–10000','quantity')
        quantities[id]=quantities.get(id,0)+n
        if quantities[id]>10000:valid('Суммарное количество больше 10000','quantity')
    result=[];total=Decimal('0')
    for id,n in quantities.items():
        product=get('products',id,'PRODUCT_NOT_FOUND')
        if not product['available']:fail(409,'PRODUCT_UNAVAILABLE','Товар недоступен')
        result.append({'productId':id,'name':product['name'],'quantity':n,'price':f"{product['price']:.2f}"})
        total+=product['price']*n
    if total>Decimal('9999999999.99'):valid('Итоговая сумма слишком велика','items')
    return result,total

class RateLimitMiddleware:
    """Скользящее окно по IP; счётчик защищён от параллельных запросов."""
    def __init__(self,limit,window):self.limit,self.window=limit,window;self.hits={};self.lock=threading.Lock()
    def __call__(self):
        if not request.path.startswith('/api/'):return
        now=time.monotonic();key=request.remote_addr or 'local'
        with self.lock:
            # Удаляем устаревшие ключи, чтобы таблица не росла бесконечно.
            self.hits={k:q for k,q in self.hits.items() if q and now-q[-1]<self.window}
            q=self.hits.setdefault(key,deque())
            while q and now-q[0]>=self.window:q.popleft()
            if len(q)>=self.limit:
                response=jsonify(error={'code':'TOO_MANY_REQUESTS','message':'Слишком много запросов','details':[]})
                response.status_code=429;response.headers['Retry-After']=str(max(1,math.ceil(self.window-(now-q[0]))))
                return response
            q.append(now)

class AccessMiddleware:
    """Проверка роли до вызова контроллера; ошибки 401 и 403."""
    def __init__(self,app):self.app=app
    def __call__(self):
        view=self.app.view_functions.get(request.endpoint)
        roles=getattr(view,'roles',None)
        if roles is None:return
        g.db=psycopg.connect(self.app.config['DATABASE_URL'],row_factory=dict_row)
        g.user=None
        header=request.headers.get('X-User-Id')
        if header:
            try:id=str(UUID(header))
            except ValueError:fail(401,'UNAUTHORIZED','Некорректный X-User-Id')
            user=one('SELECT * FROM accounts WHERE id=%s',(id,))
            if user and user['is_blocked']:fail(403,'ACCOUNT_BLOCKED','Учётная запись заблокирована')
            if user and user['is_logged_in']:g.user=user
        if roles=='PUBLIC':return
        if roles=='GUEST':
            if g.user:fail(403,'ALREADY_AUTHENTICATED','Сначала выйдите из системы')
            return
        if not g.user:fail(401,'UNAUTHORIZED','Требуется вход')
        if g.user['role'] not in roles:fail(403,'FORBIDDEN','Недостаточно прав')

def create_app(config=None):
    app=Flask(__name__);app.json.ensure_ascii=False
    app.config.update(DATABASE_URL=os.getenv('DATABASE_URL','dbname=pc_shop_lab4'),MAX_CONTENT_LENGTH=65536,
                      RATE_LIMIT=int(os.getenv('RATE_LIMIT','60')),RATE_WINDOW=60)
    if config:app.config.update(config)
    app.before_request(RateLimitMiddleware(app.config['RATE_LIMIT'],app.config['RATE_WINDOW']))
    app.before_request(AccessMiddleware(app))
    @app.after_request
    def finish(response):
        db=getattr(g,'db',None)
        if db:
            if response.status_code<400:db.commit()
            else:db.rollback()
        return response
    @app.teardown_request
    def close(exc):
        db=getattr(g,'db',None)
        if db:db.close()
    @app.errorhandler(ApiError)
    def api_error(exc):return jsonify(error={'code':exc.code,'message':exc.message,'details':exc.details}),exc.status
    @app.errorhandler(psycopg.errors.UniqueViolation)
    def duplicate(exc):
        constraints={'accounts_email_key':'EMAIL_ALREADY_EXISTS','products_sku_key':'SKU_ALREADY_EXISTS',
          'invoices_order_id_key':'INVOICE_ALREADY_EXISTS','invoices_number_key':'INVOICE_NUMBER_EXISTS'}
        return api_error(ApiError(409,constraints.get(exc.diag.constraint_name,'CONFLICT'),'Данные уже существуют'))
    @app.errorhandler(Exception)
    def error(exc):
        if isinstance(exc,HTTPException):
            codes={404:'ROUTE_NOT_FOUND',405:'METHOD_NOT_ALLOWED',413:'BODY_TOO_LARGE',400:'VALIDATION_ERROR'}
            return api_error(ApiError(exc.code,codes.get(exc.code,'HTTP_ERROR'),exc.description))
        app.logger.exception('Ошибка API')
        return api_error(ApiError(500,'INTERNAL_ERROR','Внутренняя ошибка сервера'))
    def route(path,method,roles):
        def wrap(fn):
            fn.roles=roles;app.add_url_rule('/api/v1'+path,fn.__name__,fn,methods=[method]);return fn
        return wrap

    @route('/auth/register','POST','GUEST')
    def register():
        d=body(('email','password','fullName','phone'),('email','password','fullName','phone'))
        row=one("INSERT INTO accounts(email,password_hash,full_name,phone,role) VALUES (%s,crypt(encode(digest(%s,'sha256'),'hex'),gen_salt('bf')),%s,%s,'USER') RETURNING id,email",
         (email(d['email']),password(d['password']),text(d['fullName'],'fullName'),phone(d['phone'])))
        return ok({'accountId':str(row['id']),'email':row['email']},201)
    @route('/auth/confirm-email','POST','GUEST')
    def confirm():
        d=body(('email',),('email',));row=one('SELECT * FROM accounts WHERE email=%s FOR UPDATE',(email(d['email']),))
        if not row:fail(404,'ACCOUNT_NOT_FOUND','Учётная запись не найдена')
        if row['email_confirmed']:fail(409,'EMAIL_ALREADY_CONFIRMED','Email уже подтверждён')
        update('accounts',row['id'],{'email_confirmed':True});return ok({'emailConfirmed':True})
    @route('/auth/login','POST','GUEST')
    def login():
        d=body(('email','password'),('email','password'))
        row=one("SELECT * FROM accounts WHERE email=%s AND password_hash=crypt(encode(digest(%s,'sha256'),'hex'),password_hash) FOR UPDATE",(email(d['email']),text(d['password'],'password',128)))
        if not row:fail(401,'INVALID_CREDENTIALS','Неверный email или пароль')
        if row['is_blocked']:fail(403,'ACCOUNT_BLOCKED','Учётная запись заблокирована')
        if not row['email_confirmed']:fail(403,'EMAIL_NOT_CONFIRMED','Подтвердите email')
        update('accounts',row['id'],{'is_logged_in':True})
        return ok({FIELDS.get(k,k):str(row[k]) for k in ('id','email','full_name','phone','role')})
    @route('/auth/password-reset','POST','GUEST')
    def reset_password():
        d=body(('email','newPassword'),('email','newPassword'));e=email(d['email']);pw=password(d['newPassword'],'newPassword')
        row=one('SELECT * FROM accounts WHERE email=%s FOR UPDATE',(e,))
        if not row:fail(404,'ACCOUNT_NOT_FOUND','Учётная запись не найдена')
        if not row['email_confirmed']:fail(403,'EMAIL_NOT_CONFIRMED','Подтвердите email')
        g.db.execute("UPDATE accounts SET password_hash=crypt(encode(digest(%s,'sha256'),'hex'),gen_salt('bf')),is_logged_in=false WHERE id=%s",(pw,row['id']))
        return ok({'passwordChanged':True})
    @route('/account','GET',ALL)
    def profile():return ok(resource(g.user))
    @route('/auth/logout','POST',ALL)
    def logout():update('accounts',g.user['id'],{'is_logged_in':False});return ok({'loggedOut':True})

    def product_values(d):
        out={}
        for k,v in d.items():
            if k in ('sku','name','category','manufacturer'):out[k]=text(v,k,{'sku':50,'name':200,'category':100,'manufacturer':100}[k])
            elif k=='price':out[k]=money(v)
            elif k=='available':out[k]=boolean(v,k)
            elif k=='characteristics':
                if not isinstance(v,dict):valid('Ожидается объект',k)
                out[k]=v
        return out
    @route('/products','GET','PUBLIC')
    def products():
        allowed={'search','category','manufacturer','minPrice','maxPrice','available'}
        if set(request.args)-allowed:valid('Неизвестный фильтр')
        clauses=[];params=[]
        for k,v in request.args.items():
            if k=='search':clauses.append('strpos(lower(name),lower(%s))>0');params.append(v)
            elif k in ('category','manufacturer'):clauses.append(k+'=%s');params.append(v)
            elif k in ('minPrice','maxPrice'):clauses.append('price'+('>=' if k=='minPrice' else '<=')+'%s');params.append(money(v,k))
            else:
                if v not in ('true','false'):valid('available: true или false',k)
                clauses.append('available=%s');params.append(v=='true')
        if 'minPrice' in request.args and 'maxPrice' in request.args and Decimal(request.args['minPrice'])>Decimal(request.args['maxPrice']):valid('minPrice больше maxPrice')
        rows=many('SELECT * FROM products'+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY created_at,id',params)
        return ok([resource(r) for r in rows])
    @route('/products/<id>','GET','PUBLIC')
    def product(id):return ok(resource(get('products',id,'PRODUCT_NOT_FOUND')))
    @route('/products','POST',STAFF)
    def create_product():
        keys=('sku','name','category','manufacturer','characteristics','price','available');d=product_values(body(keys,keys))
        row=one('INSERT INTO products('+','.join(d)+') VALUES ('+','.join(['%s']*len(d))+') RETURNING *',tuple(Jsonb(v) if k=='characteristics' else v for k,v in d.items()))
        return ok(resource(row),201)
    @route('/products/<id>','PATCH',STAFF)
    def edit_product(id):
        shared_lock();r=get('products',id,'PRODUCT_NOT_FOUND',True)
        return ok(resource(update('products',r['id'],product_values(body(('sku','name','category','manufacturer','characteristics','price','available'))))))
    @route('/products/<id>','DELETE',('ADMIN',))
    def delete_product(id):
        shared_lock();r=get('products',id,'PRODUCT_NOT_FOUND',True)
        for table in ('orders','invoices'):
            if one(f"SELECT 1 FROM {table} WHERE items @> %s LIMIT 1",(Jsonb([{'productId':str(r['id'])}]),)):fail(409,'PRODUCT_IN_USE','Товар используется')
        g.db.execute('DELETE FROM products WHERE id=%s',(r['id'],));return ok({'deleted':True})

    def list_documents(table):
        is_invoice=table=='invoices';allowed={'status','dateFrom','dateTo'}|({'number','orderId'} if is_invoice else set())
        if set(request.args)-allowed:valid('Неизвестный фильтр')
        clauses=[];params=[]
        if g.user['role']=='USER':
            clauses.append(('order_id IN (SELECT id FROM orders WHERE buyer_id=%s) AND status=\'ISSUED\'' if is_invoice else 'buyer_id=%s'));params.append(g.user['id'])
        if 'status' in request.args:
            v=request.args['status'];states=('DRAFT','ISSUED','CANCELLED') if is_invoice else ('NEW','PROCESSING','READY','COMPLETED','CANCELLED')
            if v not in states:valid('Неизвестный статус','status')
            clauses.append('status=%s');params.append(v)
        for k in ('number','orderId'):
            if k in request.args:clauses.append(('number' if k=='number' else 'order_id')+'=%s');params.append(text(request.args[k],k,50) if k=='number' else uid(request.args[k],k))
        for k in ('dateFrom','dateTo'):
            if k in request.args:
                clauses.append(('invoice_date' if is_invoice else "(created_at AT TIME ZONE 'Europe/Minsk')::date")+('>=' if k=='dateFrom' else '<=')+'%s');params.append(day(request.args[k],k))
        if all(k in request.args for k in ('dateFrom','dateTo')) and request.args['dateFrom']>request.args['dateTo']:valid('Неверный диапазон дат')
        return ok([resource(r) for r in many('SELECT * FROM '+table+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY created_at,id',params)])
    @route('/orders','GET',ALL)
    def orders():return list_documents('orders')
    @route('/orders/<id>','GET',ALL)
    def order(id):
        r=get('orders',id,'ORDER_NOT_FOUND');own(r);return ok(resource(r))
    @route('/orders','POST',('USER',))
    def create_order():
        shared_lock();d=body(('items','recipientName','recipientPhone'),('items','recipientName','recipientPhone'))
        items,total=order_items(d['items'])
        r=one('INSERT INTO orders(buyer_id,recipient_name,recipient_phone,items,total) VALUES (%s,%s,%s,%s,%s) RETURNING *',(g.user['id'],text(d['recipientName'],'recipientName'),phone(d['recipientPhone'],'recipientPhone'),Jsonb(items),total))
        return ok(resource(r),201)
    @route('/orders/<id>','PATCH',ALL)
    def edit_order(id):
        shared_lock();r=get('orders',id,'ORDER_NOT_FOUND',True);own(r)
        status(r,('NEW',) if g.user['role']=='USER' else ('NEW','PROCESSING','READY'))
        d=body(('items','recipientName','recipientPhone') if g.user['role']=='USER' else ('recipientName','recipientPhone'));out={}
        if 'items' in d:out['items'],out['total']=order_items(d['items'])
        if 'recipientName' in d:out['recipient_name']=text(d['recipientName'],'recipientName')
        if 'recipientPhone' in d:out['recipient_phone']=phone(d['recipientPhone'],'recipientPhone')
        return ok(resource(update('orders',r['id'],out)))
    @route('/orders/<id>','DELETE',('USER','ADMIN'))
    def delete_order(id):
        shared_lock();r=get('orders',id,'ORDER_NOT_FOUND',True);own(r);status(r,('NEW',))
        g.db.execute('DELETE FROM orders WHERE id=%s',(r['id'],));return ok({'deleted':True})
    @route('/orders/<id>/status','PATCH',ALL)
    def change_order_status(id):
        shared_lock();r=get('orders',id,'ORDER_NOT_FOUND',True);own(r);d=body(('status',),('status',))
        transitions={'NEW':('PROCESSING','CANCELLED'),'PROCESSING':('READY','CANCELLED'),'READY':('COMPLETED','CANCELLED')}
        allowed=('CANCELLED',) if g.user['role']=='USER' and r['status']=='NEW' else () if g.user['role']=='USER' else transitions.get(r['status'],())
        if d['status'] not in allowed:fail(409,'INVALID_STATUS','Переход статуса запрещён')
        return ok(resource(update('orders',r['id'],{'status':d['status']})))

    def invoice_access(row):
        if g.user['role']=='USER':
            if row['status']!='ISSUED':fail(403,'FORBIDDEN','Накладная ещё не оформлена или отменена')
            own(get('orders',row['order_id'],'ORDER_NOT_FOUND'))
    @route('/invoices','GET',ALL)
    def invoices():return list_documents('invoices')
    @route('/invoices/<id>','GET',ALL)
    def invoice(id):
        r=get('invoices',id,'INVOICE_NOT_FOUND');invoice_access(r);return ok(resource(r))
    @route('/invoices','POST',STAFF)
    def create_invoice():
        shared_lock();d=body(('orderId','number','date'),('orderId','number','date'));r=get('orders',d['orderId'],'ORDER_NOT_FOUND',True);status(r,('COMPLETED',))
        row=one('INSERT INTO invoices(order_id,number,invoice_date,recipient_name,recipient_phone,items,total) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *',(r['id'],text(d['number'],'number',50),day(d['date'],future=True),r['recipient_name'],r['recipient_phone'],Jsonb(r['items']),r['total']))
        return ok(resource(row),201)
    @route('/invoices/<id>','PATCH',STAFF)
    def edit_invoice(id):
        shared_lock();r=get('invoices',id,'INVOICE_NOT_FOUND',True);status(r,('DRAFT',));d=body(('number','date'));out={}
        if 'number' in d:out['number']=text(d['number'],'number',50)
        if 'date' in d:out['invoice_date']=day(d['date'],future=True)
        return ok(resource(update('invoices',r['id'],out)))
    @route('/invoices/<id>','DELETE',('ADMIN',))
    def delete_invoice(id):
        shared_lock();r=get('invoices',id,'INVOICE_NOT_FOUND',True);status(r,('DRAFT',));g.db.execute('DELETE FROM invoices WHERE id=%s',(r['id'],));return ok({'deleted':True})
    @route('/invoices/<id>/issue','POST',STAFF)
    def issue_invoice(id):
        shared_lock();r=get('invoices',id,'INVOICE_NOT_FOUND',True);status(r,('DRAFT',));order=get('orders',r['order_id'],'ORDER_NOT_FOUND',True);status(order,('COMPLETED',))
        if any(r[k]!=order[k] for k in ('items','total','recipient_name','recipient_phone')):fail(409,'INVALID_STATUS','Накладная не соответствует заказу')
        return ok(resource(update('invoices',r['id'],{'status':'ISSUED'})))
    @route('/invoices/<id>/cancel','POST',('ADMIN',))
    def cancel_invoice(id):
        shared_lock();r=get('invoices',id,'INVOICE_NOT_FOUND',True);status(r,('ISSUED',));d=body(('reason',),('reason',))
        return ok(resource(update('invoices',r['id'],{'status':'CANCELLED','cancel_reason':text(d['reason'],'reason',500)})))

    @route('/operators','GET',('ADMIN',))
    def operators():return ok([resource(r) for r in many("SELECT * FROM accounts WHERE role='OPERATOR' ORDER BY created_at,id")])
    def operator_row(id):
        r=get('accounts',id,'OPERATOR_NOT_FOUND',True)
        if r['role']!='OPERATOR':fail(404,'OPERATOR_NOT_FOUND','Оператор не найден')
        return r
    @route('/operators/<id>','GET',('ADMIN',))
    def operator(id):return ok(resource(operator_row(id)))
    @route('/operators','POST',('ADMIN',))
    def create_operator():
        d=body(('email','password','fullName','phone'),('email','password','fullName','phone'))
        r=one("INSERT INTO accounts(email,password_hash,full_name,phone,role) VALUES (%s,crypt(encode(digest(%s,'sha256'),'hex'),gen_salt('bf')),%s,%s,'OPERATOR') RETURNING *",(email(d['email']),password(d['password']),text(d['fullName'],'fullName'),phone(d['phone'])))
        return ok(resource(r),201)
    @route('/operators/<id>','PATCH',('ADMIN',))
    def edit_operator(id):
        r=operator_row(id);d=body(('fullName','phone','isBlocked'));out={}
        if 'fullName' in d:out['full_name']=text(d['fullName'],'fullName')
        if 'phone' in d:out['phone']=phone(d['phone'])
        if 'isBlocked' in d:
            out['is_blocked']=boolean(d['isBlocked'],'isBlocked')
            if out['is_blocked']:out['is_logged_in']=False
        return ok(resource(update('accounts',r['id'],out)))

    @app.get('/')
    def home():return send_file(ROOT/'dashboard.html')
    @app.get('/time')
    def time_page():return send_file(ROOT/'index.html')
    @app.post('/api/v1/time-to-words')
    def time_endpoint():
        d=body(('time',),('time',))
        try:result=time_to_words(d['time'])
        except InputError as exc:fail(400,exc.code,str(exc),'time')
        print(f"{d['time']} -> {result}",flush=True)
        # Сохранён исходный формат ответа ЛР3.
        return jsonify(time=d['time'],result=result)
    @app.get('/openapi.yaml')
    def spec():return send_file(ROOT/'openapi.yaml',mimetype='application/yaml')
    @app.get('/docs')
    def docs():return send_file(ROOT/'docs.html')
    return app

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8000);args=parser.parse_args()
    create_app().run(host='127.0.0.1',port=args.port,debug=False)
