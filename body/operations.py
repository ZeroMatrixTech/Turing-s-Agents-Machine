# SPDX-License-Identifier: AGPL-3.0-only
"""Typed actions on a local tape and a simulated outbox. No external I/O."""
import json
import re

def enc(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))


def put(t,text,source):
    x='R'+str(t.db.execute("select count(*) from object WHERE id GLOB 'R[0-9]*'").fetchone()[0]+1)
    t.create(x,'条目','self',text,source,'claim')
    return x


def read(t,x):
    if not t.db.execute("SELECT 1 FROM object WHERE id=? AND scope='self'",(x,)).fetchone():return None
    return ''.join(t.read_page(x,1,j)['text'] for j in range(t.read_page(x,1,0)['pages']))


def apply(t,s):
    op,_,arg=s.partition(' ')
    arg=arg.strip()
    if s in ('…','...','沉默'):return ['idle']
    if s in ('休息','@休息','@休息 停止'):return ['rest']
    if not arg:return ['invalid']
    if op=='@读':return ['read',arg,read(t,arg)]
    if op=='@寻':
        ids=t.db.execute("SELECT id FROM object WHERE scope='self' ORDER BY rowid DESC")
        return ['find',arg,[x for x, in ids if arg in read(t,x)][:6]]
    if op=='@存':return ['save',put(t,arg,'model'),arg]
    if op=='@说':
        t.db.execute('INSERT INTO mailbox VALUES(?)',(arg,))
        return ['send',arg]
    return ['invalid']


def links(t,actions,inputs=()):
    # Only new self-authored text, never an address, result, or protocol line.
    ids=[x for x, in t.db.execute("SELECT id FROM object WHERE scope='self' AND id GLOB 'R[0-9]*' ORDER BY rowid")]
    exclude={a[1] for a in actions if a[0] in ('save','read')}
    terms={}
    cues=[a[-1] if a[0]=="save" else a[1] for a in actions if a[0] in ("save","send","find")]
    for cue in [*inputs,*cues]:
        for word in re.findall(r'(?=([一-鿿]{2}))',cue):
            if word not in terms:
                terms[word]=[x for x in ids if x not in exclude and word in read(t,x)]
    hits={}
    for word,xs in terms.items():
        for x in xs:
            hits.setdefault(x,word)
    return list(hits.items())[:4]


OPS={'observe memory read':('address','@读'),'observe memory search':('query','@寻'),
     'act memory append':('text','@存'),'act mail send':('text','@说'),'act rest rest':(None,'@休息')}


def unique(pairs):
    if len(dict(pairs))!=len(pairs):raise ValueError
    return dict(pairs)


def parse(text,arm):
    obj=json.loads(text,object_pairs_hook=unique)
    fields={'operations'} | ({'register'} if arm=='C' else set())
    if not isinstance(obj,dict) or set(obj)-fields or not isinstance(obj.get('operations'),list):raise ValueError
    reg=obj.get('register','')
    if not isinstance(reg,str):raise ValueError
    commands=[]
    for op in obj['operations']:
        names=('op','device','action')
        if not isinstance(op,dict) or not all(isinstance(op.get(k),str) and op[k].isalpha() for k in names):raise ValueError
        field,cmd=OPS[' '.join(op[k] for k in names)]
        if cmd=='@休息' and op.get('params')=={}:
            op={k:v for k,v in op.items() if k!='params'}
        if set(op)!=set(names)|({field} if field else set()):raise ValueError
        if field:
            v=op[field]
            if not isinstance(v,str) or not v.strip():raise ValueError
            if field=='address' and not re.fullmatch('R[1-9][0-9]*|G0',v):raise ValueError
            cmd+=' '+v
        commands.append(cmd)
    return reg,commands


TOOLS=[]
for name,desc,devices,actions,params in [
    ('observe','memory.read 用 address，memory.search 用 query。',['memory'],['read','search'],['address','query']),
    ('act','memory.append 和 mail.send 用 text，rest.rest 无其他参数。',['memory','mail','rest'],['append','send','rest'],['text'])]:
    props=dict(device=dict(type='string',enum=devices),action=dict(type='string',enum=actions))
    props.update({k:dict(type='string') for k in params})
    TOOLS.append(dict(type='function',function=dict(name=name,description=desc,
        parameters=dict(type='object',properties=props,required=['device','action'],additionalProperties=False))))


def execute(t,calls,seen,*,allow_rest=True,nop=False,timed=False):
    ids=[c['id'] for c in calls]
    if not all(isinstance(x,str) and x for x in ids) or len(set(ids))!=len(ids) or seen.intersection(ids):
        raise ValueError('ambiguous calls')
    seen.update(ids)
    results=[]
    for c in calls:
        if results and results[-1][0] in ('rest','skipped'):
            results.append(['skipped']);continue
        try:
            fn=c['function']
            args=json.loads(fn['arguments'],object_pairs_hook=unique)
            if c['type']!='function' or not isinstance(args,dict) or 'op' in args:raise ValueError
            if nop and fn['name']=='act' and args==dict(device='body',action='nop'):
                results.append(['nop']);continue
            if args.get('device')=='rest':
                if timed:
                    seconds=args.get('after_seconds')
                    if (fn['name']!='act' or type(seconds)!=int or seconds<=0 or seconds>86400 or
                        args!=dict(device='rest',action='rest',after_seconds=seconds)):raise ValueError
                    results.append(['rest',seconds]);continue
                if not allow_rest:raise ValueError
            _,commands=parse(enc(dict(operations=[dict(args,op=fn['name'])])),'B')
        except (ValueError,TypeError,KeyError):
            results.append(['invalid']);continue
        results.append(apply(t,commands[0]))
    return results


def receipt(cid,a):
    op,*args=a
    r=dict(id=cid,source='operation',action=op,status='ok')
    if op=='find':
        q,ids=args
        r.update(query=q,scope='self',match='exact substring',limit=6,addresses=ids,status='hit' if ids else 'empty')
    elif op=='read':
        x,s=args
        r.update(address=x,version=1,original=s,status='read' if s is not None else 'unavailable')
    elif op=='save':r.update(address=args[0],version=1,text=args[1])
    elif op=='send':r.update(destination='simulation',text=args[0])
    elif op=='rest' and args:r.update(after_seconds=args[0])
    elif op in ('invalid','skipped'):r['status']=op
    return r


def tools_for(h):
    if h.get('allow_rest',True):return TOOLS
    masked=json.loads(enc(TOOLS))
    act=masked[1]['function']
    act['description']='memory.append 和 mail.send 用 text。'
    for key in ('device','action'):
        act['parameters']['properties'][key]['enum'].remove('rest')
    if h.get('nop'):
        props=act['parameters']['properties']
        props['device']['enum'].append('body')
        props['action']['enum'].append('nop')
        act['description']+='body.nop 空操作，不改变苏醒状态，无其他参数。'
        if h.get('timed'):
            for key in ('device','action'):props[key]['enum'].append('rest')
            props['after_seconds']=dict(type='integer',minimum=1,maximum=86400)
            act['description']+='rest.rest 休息须带 after_seconds（1 到 86400 的整数秒），模拟闹钟到期再醒。'
    return masked
