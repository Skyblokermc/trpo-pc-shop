"""Генерация openapi.yaml и локального справочника из каталога операций."""
from pathlib import Path
import re,json,yaml
from operations import E
ROOT=Path(__file__).parent

def prop(type='string',description='',**kw):return dict(type=type,description=description,**kw)
def obj(properties,required=None):return {'type':'object','properties':properties,'required':list(properties) if required is None else required,'additionalProperties':False}
def ref(s):return {'$ref':'#/components/schemas/'+s}
def arr(s):return {'type':'array','items':s}
def envelope(s):return obj({'data':s})
UUID=prop(description='Уникальный идентификатор UUID',format='uuid')
PRICE=prop(description='Стоимость в BYN, два знака после точки; >0',pattern=r'^[0-9]{1,10}\.[0-9]{2}$',example='350.00')
EMAIL=prop(description='Email в нижнем регистре',format='email',maxLength=320)
PW=prop(description='8–128 символов, минимум буква и цифра',minLength=8,maxLength=128,writeOnly=True)
NAME=prop(description='ФИО получателя или пользователя',minLength=1,maxLength=200)
PHONE=prop(description='Телефон: цифры, +, пробелы, скобки и дефис',minLength=5,maxLength=32)
DATE=prop(description='Дата YYYY-MM-DD, не позже текущей даты для накладной',format='date')
BOOL=lambda s:prop('boolean',s)
ITEMIN=obj({'productId':UUID,'quantity':prop('integer','Количество единиц',minimum=1,maximum=10000)})
ITEM=obj({**ITEMIN['properties'],'name':prop(description='Сохранённое название товара'),'price':PRICE})
COMMON={'id':UUID,'createdAt':prop(description='Дата создания',format='date-time'),'updatedAt':prop(description='Дата обновления',format='date-time')}
ACCOUNT=obj({**COMMON,'email':EMAIL,'fullName':NAME,'phone':PHONE,'role':prop(description='Роль',enum=['USER','OPERATOR','ADMIN']),'emailConfirmed':BOOL('Email подтверждён'),'isBlocked':BOOL('Доступ заблокирован')})
PRODUCTIN={'sku':prop(description='Уникальный артикул',minLength=1,maxLength=50),'name':prop(description='Название товара',minLength=1,maxLength=200),'category':prop(description='Категория',minLength=1,maxLength=100),'manufacturer':prop(description='Производитель',minLength=1,maxLength=100),'characteristics':{'type':'object','description':'Технические характеристики','additionalProperties':True},'price':PRICE,'available':BOOL('Доступен для заказа')}
ORDERIN={'items':{'type':'array','description':'Товары; одинаковые productId объединяются','items':ITEMIN,'minItems':1,'maxItems':100},'recipientName':NAME,'recipientPhone':PHONE}
ORDER=obj({**COMMON,'buyerId':UUID,'recipientName':NAME,'recipientPhone':PHONE,'items':arr(ITEM),'total':PRICE,'status':prop(description='Состояние заказа',enum=['NEW','PROCESSING','READY','COMPLETED','CANCELLED'])})
INV=obj({**COMMON,'orderId':UUID,'number':prop(description='Уникальный номер накладной',minLength=1,maxLength=50),'date':DATE,'recipientName':NAME,'recipientPhone':PHONE,'items':arr(ITEM),'total':PRICE,'status':prop(description='Состояние накладной',enum=['DRAFT','ISSUED','CANCELLED']),'cancelReason':prop(description='Причина отмены; иначе null',nullable=True,maxLength=500)})
SCHEMAS={'Account':ACCOUNT,'Product':obj({**COMMON,**PRODUCTIN}),'Order':ORDER,'Invoice':INV,
 'Error':obj({'error':obj({'code':prop(description='Машинный код ошибки'),'message':prop(description='Сообщение на русском'),'details':arr(obj({'field':prop(description='Поле с ошибкой'),'message':prop(description='Описание ошибки')}))})})}
register={'email':EMAIL,'password':PW,'fullName':NAME,'phone':PHONE}
REQ={1:obj({'email':EMAIL,'password':PW}),2:obj(register),3:obj({'email':EMAIL}),4:obj({'email':EMAIL,'newPassword':PW}),9:obj(PRODUCTIN),10:obj(PRODUCTIN,[]),14:obj(ORDERIN),15:obj(ORDERIN,[]),17:obj({'status':ORDER['properties']['status']}),20:obj({'orderId':UUID,'number':INV['properties']['number'],'date':DATE}),21:obj({'number':INV['properties']['number'],'date':DATE},[]),24:obj({'reason':prop(description='Причина отмены',minLength=1,maxLength=500)}),27:obj(register),28:obj({'fullName':NAME,'phone':PHONE,'isBlocked':BOOL('Блокировка или разблокировка')},[])}
RESP={1:obj({'id':UUID,'email':EMAIL,'fullName':NAME,'phone':PHONE,'role':ACCOUNT['properties']['role']}),2:obj({'accountId':UUID,'email':EMAIL}),3:obj({'emailConfirmed':BOOL('true')}),4:obj({'passwordChanged':BOOL('true')}),5:ref('Account'),6:obj({'loggedOut':BOOL('true')})}
for i in [7]:RESP[i]=arr(ref('Product'))
for i in [8,9,10]:RESP[i]=ref('Product')
for i in [11,16,22]:RESP[i]=obj({'deleted':BOOL('true')})
for i in [12]:RESP[i]=arr(ref('Order'))
for i in [13,14,15,17]:RESP[i]=ref('Order')
RESP[18]=arr(ref('Invoice'))
for i in [19,20,21,23,24]:RESP[i]=ref('Invoice')
RESP[25]=arr(ref('Account'))
for i in [26,27,28]:RESP[i]=ref('Account')
spec={'openapi':'3.0.3','info':{'title':'Магазин комплектующих — ЛР3 и ЛР4','version':'1.0.0','description':'Учебный контракт X-User-Id: UUID вошедшей учётки; подтверждение email без письма. ЛР3 сохраняет исходный формат ответа.'},'servers':[{'url':'/api/v1'}],'paths':{},'components':{'schemas':SCHEMAS,'securitySchemes':{'UserId':{'type':'apiKey','in':'header','name':'X-User-Id','description':'UUID учётки с is_logged_in=true; учебная модель'}}}}
for i,e in enumerate(E,1):
 name,methodpath,role,req,res,success,errors,rule=e;method,path=methodpath.split()
 op={'summary':name,'operationId':'operation'+str(i),'description':f'Доступ: {role}. {rule}','parameters':[],'responses':{},'tags':['Auth' if i<=6 else 'Products' if i<=11 else 'Orders' if i<=17 else 'Invoices' if i<=24 else 'Operators']}
 if '{id}' in path:op['parameters'].append({'name':'id','in':'path','required':True,'description':'UUID записи','schema':UUID})
 queries={7:{'search':prop(description='Подстрока названия'),'category':prop(description='Категория'),'manufacturer':prop(description='Производитель'),'minPrice':PRICE,'maxPrice':PRICE,'available':BOOL('Доступность')},12:{'status':ORDER['properties']['status'],'dateFrom':DATE,'dateTo':DATE},18:{'status':INV['properties']['status'],'dateFrom':DATE,'dateTo':DATE,'number':INV['properties']['number'],'orderId':UUID}}
 for k,v in queries.get(i,{}).items():op['parameters'].append({'name':k,'in':'query','required':False,'description':v.get('description','Фильтр'),'schema':v})
 if i in REQ:
  op['requestBody']={'required':True,'content':{'application/json':{'schema':REQ[i]}}}
  if method=='PATCH':REQ[i]['minProperties']=1
 if role not in ('Гость','Все'):op['security']=[{'UserId':[]}]
 else:op['security']=[]
 op['responses'][success]={'description':'Успешное выполнение','content':{'application/json':{'schema':envelope(RESP[i])}}}
 codes={'400':'VALIDATION_ERROR','403':'FORBIDDEN / ACCOUNT_BLOCKED / ALREADY_AUTHENTICATED','404':'Запись или маршрут не найдены','429':'TOO_MANY_REQUESTS','500':'INTERNAL_ERROR'}
 if role not in ('Гость','Все'):codes['401']='UNAUTHORIZED'
 if i in REQ:codes['415']='UNSUPPORTED_MEDIA_TYPE';codes['413']='BODY_TOO_LARGE'
 for status in re.findall(r'\b(4\d\d)\b',errors):codes[status]=errors
 for status,desc in codes.items():
  op['responses'][status]={'description':desc,'content':{'application/json':{'schema':ref('Error')}}}
  if status=='429':op['responses'][status]['headers']={'Retry-After':{'description':'Секунд до освобождения окна','schema':{'type':'integer','minimum':1}}}
 spec['paths'].setdefault(path,{})[method.lower()]=op
spec['paths']['/time-to-words']={'post':{'summary':'ЛР3 Время прописью','operationId':'timeToWords','requestBody':{'required':True,'content':{'application/json':{'schema':obj({'time':prop(description='Время ЧЧ.ММ.СС',pattern=r'^[0-9]{2}\.[0-9]{2}\.[0-9]{2}$',example='12.01.20')})}}},'responses':{'200':{'description':'Время прописью','content':{'application/json':{'schema':obj({'time':prop(description='Исходное время'),'result':prop(description='Русский текст')})}}},'400':{'description':'INVALID_TYPE / INVALID_FORMAT / OUT_OF_RANGE','content':{'application/json':{'schema':ref('Error')}}},'429':{'description':'TOO_MANY_REQUESTS','content':{'application/json':{'schema':ref('Error')}}}}}}
def clean(value):
 if isinstance(value,dict):
  if value.get('required')==[]:value.pop('required')
  for v in value.values():clean(v)
 elif isinstance(value,list):
  for v in value:clean(v)
clean(spec)
(ROOT/'openapi.yaml').write_text(yaml.safe_dump(spec,allow_unicode=True,sort_keys=False),encoding='utf-8')
rows=''.join(f'<section><h2>{i}. {e[0]}</h2><code>{e[1].replace(" /"," /api/v1/")}</code><p>Доступ: {e[2]}. {e[7]}</p><p>Запрос: {e[3]}</p><p>Ответ {e[5]}: {e[4]}</p><p>Ошибки: {e[6]}; общие: 400, 401, 403, 429, 500.</p></section>' for i,e in enumerate(E,1))
(ROOT/'docs.html').write_text('<!doctype html><meta charset="utf-8"><title>API магазина</title><style>body{font:16px/1.6 system-ui;max-width:1000px;margin:40px auto;padding:20px;color:#172033}section{border-bottom:1px solid #ddd;padding:12px 0}code{background:#edf3ff;padding:8px}a{color:#215cbb}</style><h1>Документация API магазина</h1><p><a href="/">Панель запросов</a> · <a href="/openapi.yaml">Полный OpenAPI YAML</a></p><p>JSON UTF-8. Защищённые операции: X-User-Id. Лимит: 60 запросов в минуту с одного IP. Ответы: {data: …} или {error: {code, message, details}}.</p>'+rows)
print('Generated 29 OpenAPI operations')
